"""Trasteos (sección 6.19).

El residente (propietario residente o arrendatario) los solicita dentro de los días y horarios
del conjunto; si el conjunto lo exige, la administración los aprueba. El arrendatario aún no
tiene acceso antes de que empiece su arriendo: el trasteo de ENTRADA lo agenda a su nombre la
administración o un propietario de la unidad, desde ``DIAS_TRASTEO_ANTES_DEL_ARRIENDO`` días
antes del inicio y sin pasar del fin del arriendo; luego él lo ve en su lista. La mora nunca
bloquea un trasteo: aquí no se consulta la cartera. La portería ve los del día, verifica el
personal, marca inicio y fin y anota novedades o daños.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones
from app.application.registros import normalizar_placa
from app.application.visitas import normalizar_documento
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Membresia, MiembroConjunto
from app.domain.enums import EstadoTrasteo, Rol, TipoResidente, TipoTrasteo
from app.domain.porteria import DatosTrasteo, PersonaTrasteo, Trasteo
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo

# Cuántos días antes de que empiece el arriendo puede ser el trasteo de entrada.
DIAS_TRASTEO_ANTES_DEL_ARRIENDO = 7
_MAX_PERSONAL = 30
_MAX_TEXTO = 2000
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_TIPO = {TipoTrasteo.ENTRADA: "de entrada", TipoTrasteo.SALIDA: "de salida"}


def _puede_solicitar(membresia: Membresia) -> bool:
    return membresia.tipo_residente == TipoResidente.ARRENDATARIO or (
        membresia.tipo_residente == TipoResidente.PROPIETARIO and membresia.reside_en_unidad
    )


def _texto(valor: str | None) -> str | None:
    if valor is None or not valor.strip():
        return None
    limpio = valor.strip()
    if len(limpio) > _MAX_TEXTO:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"El texto admite máximo {_MAX_TEXTO} caracteres")
    return limpio


def _limpiar(datos: DatosTrasteo) -> DatosTrasteo:
    if not datos.personal:
        raise DatosInvalidos("PERSONAL_REQUERIDO", "Registra al personal del trasteo")
    if len(datos.personal) > _MAX_PERSONAL:
        raise DatosInvalidos("PERSONAL_EXCEDIDO", f"Máximo {_MAX_PERSONAL} personas")
    personal = tuple(
        PersonaTrasteo(
            nombre=" ".join(p.nombre.split()), documento=normalizar_documento(p.documento)
        )
        for p in datos.personal
    )
    if any(not p.nombre for p in personal):
        raise DatosInvalidos("PERSONAL_INVALIDO", "Escribe el nombre de cada persona")
    if datos.hora_fin <= datos.hora_inicio:
        raise DatosInvalidos("FRANJA_INVALIDA", "La hora final debe ser posterior a la inicial")
    if datos.placa_vehiculo is None or not datos.placa_vehiculo.strip():
        raise DatosInvalidos("PLACA_REQUERIDA", "Escribe la placa del vehículo del trasteo")
    return replace(
        datos,
        placa_vehiculo=normalizar_placa(datos.placa_vehiculo),
        empresa=_texto(datos.empresa),
        personal=personal,
    )


def _exigir_franja_futura(datos: DatosTrasteo, hoy: date, hora_local: time) -> None:
    if datos.fecha < hoy or (datos.fecha == hoy and datos.hora_fin <= hora_local):
        raise DatosInvalidos("FECHA_PASADA", "La fecha del trasteo ya pasó")


async def _exigir_sin_cruce(
    uow: UnidadDeTrabajo, conjunto_id: UUID, datos: DatosTrasteo, excluir_id: UUID | None = None
) -> None:
    """Bloquea el día del conjunto y rechaza la franja si se cruza con otro trasteo."""
    await uow.trasteos.bloquear_dia(conjunto_id, datos.fecha)
    if await uow.trasteos.cruzado(
        conjunto_id, datos.fecha, datos.hora_inicio, datos.hora_fin, excluir_id
    ):
        raise Conflicto(
            "TRASTEO_CRUZADO",
            f"Ya hay otro trasteo el {datos.fecha:%d/%m/%Y} en una franja que se cruza con "
            f"{datos.hora_inicio:%H:%M}–{datos.hora_fin:%H:%M}; elige otra hora",
        )


async def _validar_horario(
    uow: UnidadDeTrabajo, conjunto_id: UUID, datos: DatosTrasteo, hoy: date, hora_local: time
) -> bool:
    """Valida contra la configuración del conjunto. Devuelve si requiere aprobación."""
    configuracion = await uow.configuracion_porteria.obtener(conjunto_id)
    inicio, fin = configuracion.trasteo_hora_inicio, configuracion.trasteo_hora_fin
    if inicio is None or fin is None or not configuracion.trasteo_dias:
        raise Conflicto(
            "TRASTEOS_SIN_HORARIO",
            "El conjunto aún no ha definido los días y horarios para trasteos",
        )
    _exigir_franja_futura(datos, hoy, hora_local)
    if datos.fecha.isoweekday() not in configuracion.trasteo_dias:
        permitidos = ", ".join(_DIAS[d - 1] for d in configuracion.trasteo_dias)
        raise DatosInvalidos("DIA_NO_PERMITIDO", f"Los trasteos solo se permiten: {permitidos}")
    if datos.hora_inicio < inicio or datos.hora_fin > fin:
        raise DatosInvalidos(
            "HORARIO_NO_PERMITIDO",
            f"Los trasteos se permiten entre {inicio:%H:%M} y {fin:%H:%M}",
        )
    return configuracion.trasteo_requiere_aprobacion


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    rol: Rol,
    aviso: AvisoInmediato,
    unidad_id: UUID | None = None,
) -> None:
    miembros = await uow.membresias.buscar(conjunto_id, rol=rol, unidad_id=unidad_id)
    await notificaciones.notificar(uow, conjunto_id, [m.usuario for m in miembros], aviso)


async def solicitar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    datos: DatosTrasteo,
    hoy: date,
    hora_local: time,
) -> Trasteo:
    solicitante_id = contexto.usuario.id
    if not any(_puede_solicitar(m) for m in contexto.residencias(unidad_id)):
        arrendatario = await _arrendatario_por_llegar(uow, contexto, unidad_id, datos, hoy)
        if arrendatario is None:
            raise AccesoDenegado(
                "SOLO_RESIDENTES",
                "Solo el propietario que reside o el arrendatario pueden solicitar trasteos",
            )
        solicitante_id = arrendatario.usuario.id
    limpio = _limpiar(datos)
    requiere_aprobacion = await _validar_horario(uow, contexto.conjunto_id, limpio, hoy, hora_local)
    await _exigir_sin_cruce(uow, contexto.conjunto_id, limpio)
    trasteo = await uow.trasteos.crear(
        contexto.conjunto_id,
        unidad_id,
        solicitante_id,
        limpio,
        EstadoTrasteo.SOLICITADO if requiere_aprobacion else EstadoTrasteo.APROBADO,
        None,
    )
    if solicitante_id != contexto.usuario.id:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="TRASTEO_A_NOMBRE_DEL_ARRENDATARIO",
                entidad="trasteo",
                entidad_id=str(trasteo.id),
                usuario_id=contexto.usuario.id,
                conjunto_id=contexto.conjunto_id,
                datos={"arrendatario": str(solicitante_id), "fecha": limpio.fecha.isoformat()},
            )
        )
    if requiere_aprobacion:
        await _avisar(
            uow,
            notificaciones,
            contexto.conjunto_id,
            Rol.ADMIN,
            AvisoInmediato(
                tipo="TRASTEO_POR_APROBAR",
                titulo=f"Trasteo por aprobar: {trasteo.unidad_etiqueta}",
                cuerpo=f"Trasteo {_TIPO[limpio.tipo]} el {limpio.fecha:%d/%m/%Y} de "
                f"{limpio.hora_inicio:%H:%M} a {limpio.hora_fin:%H:%M}.",
                ruta="/trasteos",
                etiqueta=f"trasteo-{trasteo.id}",
            ),
        )
    return trasteo


async def _arrendatario_por_llegar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    datos: DatosTrasteo,
    hoy: date,
) -> MiembroConjunto | None:
    """El arrendatario cuyo arriendo de la unidad aún no empieza, si quien agenda es la
    administración o un propietario de la unidad y el trasteo es de entrada."""
    es_propietario = any(
        m.tipo_residente == TipoResidente.PROPIETARIO for m in contexto.residencias(unidad_id)
    )
    if datos.tipo != TipoTrasteo.ENTRADA or not (contexto.tiene_rol(Rol.ADMIN) or es_propietario):
        return None
    arriendo = next(
        (
            a
            for a in await uow.membresias.buscar(
                contexto.conjunto_id,
                unidad_id=unidad_id,
                tipo_residente=TipoResidente.ARRENDATARIO,
                incluir_fuera_de_vigencia=True,
            )
            if a.membresia.fecha_inicio > hoy
        ),
        None,
    )
    if arriendo is None:
        return None
    m = arriendo.membresia
    desde = m.fecha_inicio - timedelta(days=DIAS_TRASTEO_ANTES_DEL_ARRIENDO)
    if datos.fecha < desde or (m.fecha_fin is not None and datos.fecha > m.fecha_fin):
        raise DatosInvalidos(
            "FECHA_FUERA_DEL_ARRIENDO",
            f"El arriendo empieza el {m.fecha_inicio:%d/%m/%Y}: el trasteo de entrada puede ser "
            f"desde el {desde:%d/%m/%Y}"
            + (f" y hasta el {m.fecha_fin:%d/%m/%Y}" if m.fecha_fin is not None else ""),
        )
    return arriendo


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    fecha: date | None,
    estado: EstadoTrasteo | None,
) -> Sequence[Trasteo]:
    estados = frozenset({estado}) if estado else None
    if contexto.tiene_rol(Rol.ADMIN, Rol.GUARD):
        return await uow.trasteos.listar(contexto.conjunto_id, None, fecha, estados)
    if not contexto.unidad_ids:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    # Los trasteos son de quien vive en la unidad, no del propietario no residente.
    habitadas = contexto.unidades_habitadas
    if not habitadas:
        raise AccesoDenegado("NO_RESIDE_EN_UNIDAD", "Solo quien vive en la unidad ve sus trasteos")
    # Desde que ve el historial de la unidad: el arrendatario nuevo no ve el personal (con
    # documentos) de las mudanzas del ocupante anterior (Ley 1581).
    # Sí ve el trasteo de entrada que se agendó a su nombre antes de empezar su arriendo.
    return await uow.trasteos.listar(
        contexto.conjunto_id,
        habitadas,
        fecha,
        estados,
        contexto.historial_de(habitadas),
        contexto.usuario.id,
    )


async def del_dia(uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date) -> Sequence[Trasteo]:
    """Lista de portería: los trasteos aprobados o en curso de hoy."""
    if not contexto.tiene_rol(Rol.GUARD, Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.trasteos.listar(
        contexto.conjunto_id,
        None,
        hoy,
        frozenset({EstadoTrasteo.APROBADO, EstadoTrasteo.EN_CURSO, EstadoTrasteo.TERMINADO}),
    )


async def _trasteo(uow: UnidadDeTrabajo, contexto: ContextoConjunto, trasteo_id: UUID) -> Trasteo:
    trasteo = await uow.trasteos.por_id(contexto.conjunto_id, trasteo_id, bloquear=True)
    visible = trasteo is not None and (
        contexto.tiene_rol(Rol.ADMIN, Rol.GUARD)
        or (
            contexto.habita(trasteo.unidad_id)
            and (
                contexto.ve_historial(trasteo.unidad_id, trasteo.creado_en)
                # El de entrada que se agendó a su nombre antes de empezar su arriendo.
                or trasteo.solicitado_por_id == contexto.usuario.id
            )
        )
    )
    if trasteo is None or not visible:
        raise NoEncontrado("TRASTEO_NO_ENCONTRADO", "El trasteo no existe")
    return trasteo


async def obtener(uow: UnidadDeTrabajo, contexto: ContextoConjunto, trasteo_id: UUID) -> Trasteo:
    return await _trasteo(uow, contexto, trasteo_id)


async def resolver(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    trasteo_id: UUID,
    aprobar: bool,
    motivo: str | None,
    hoy: date,
    hora_local: time,
) -> Trasteo:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")
    trasteo = await _trasteo(uow, contexto, trasteo_id)
    if trasteo.estado != EstadoTrasteo.SOLICITADO:
        raise Conflicto("TRASTEO_YA_RESUELTO", "El trasteo ya fue resuelto")
    detalle = _texto(motivo)
    if not aprobar and detalle is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del rechazo")
    if aprobar:
        _exigir_franja_futura(trasteo.datos, hoy, hora_local)
        await _exigir_sin_cruce(uow, contexto.conjunto_id, trasteo.datos, trasteo.id)
    await uow.trasteos.resolver(
        contexto.conjunto_id,
        trasteo.id,
        EstadoTrasteo.APROBADO if aprobar else EstadoTrasteo.RECHAZADO,
        contexto.usuario.id if aprobar else None,
        None if aprobar else detalle,
    )
    solicitante = await uow.usuarios.por_id(trasteo.solicitado_por_id)
    if solicitante is not None:
        await notificaciones.notificar(
            uow,
            contexto.conjunto_id,
            [solicitante],
            AvisoInmediato(
                tipo="TRASTEO_RESUELTO",
                titulo=f"Tu trasteo del {trasteo.datos.fecha:%d/%m/%Y} fue "
                + ("aprobado" if aprobar else "rechazado"),
                cuerpo="Preséntate en portería con el personal registrado."
                if aprobar
                else f"Motivo: {detalle}",
                ruta="/trasteos",
                etiqueta=f"trasteo-{trasteo.id}",
            ),
        )
    return await obtener(uow, contexto, trasteo.id)


async def cancelar(uow: UnidadDeTrabajo, contexto: ContextoConjunto, trasteo_id: UUID) -> None:
    trasteo = await _trasteo(uow, contexto, trasteo_id)
    if trasteo.unidad_id not in contexto.unidad_ids:
        raise NoEncontrado("TRASTEO_NO_ENCONTRADO", "El trasteo no existe")
    if trasteo.estado not in {EstadoTrasteo.SOLICITADO, EstadoTrasteo.APROBADO}:
        raise Conflicto("TRASTEO_NO_CANCELABLE", "El trasteo ya no se puede cancelar")
    await uow.trasteos.resolver(
        contexto.conjunto_id, trasteo.id, EstadoTrasteo.CANCELADO, trasteo.aprobado_por_id, None
    )


def _exigir_guarda(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.GUARD):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la portería")


async def iniciar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    trasteo_id: UUID,
    personal_verificado: bool,
    observaciones: str | None,
    ahora: datetime,
    hoy: date,
    hora_local: time,
) -> Trasteo:
    _exigir_guarda(contexto)
    trasteo = await _trasteo(uow, contexto, trasteo_id)
    if trasteo.estado != EstadoTrasteo.APROBADO:
        raise Conflicto("TRASTEO_NO_APROBADO", "El trasteo no está aprobado")
    if trasteo.datos.fecha != hoy:
        raise Conflicto("TRASTEO_OTRO_DIA", "El trasteo no está programado para hoy")
    if not trasteo.datos.hora_inicio <= hora_local <= trasteo.datos.hora_fin:
        raise Conflicto(
            "TRASTEO_FUERA_DE_FRANJA",
            f"El trasteo está programado de {trasteo.datos.hora_inicio:%H:%M} a "
            f"{trasteo.datos.hora_fin:%H:%M}",
        )
    if not personal_verificado:
        raise DatosInvalidos(
            "PERSONAL_NO_VERIFICADO",
            "Verifica el documento de cada persona del trasteo antes de iniciarlo",
        )
    await uow.trasteos.iniciar(
        contexto.conjunto_id, trasteo.id, contexto.usuario.id, _texto(observaciones), ahora
    )
    return await obtener(uow, contexto, trasteo.id)


async def terminar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    trasteo_id: UUID,
    observaciones: str | None,
    novedades_danos: str | None,
    foto: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> Trasteo:
    _exigir_guarda(contexto)
    trasteo = await _trasteo(uow, contexto, trasteo_id)
    if trasteo.estado != EstadoTrasteo.EN_CURSO:
        raise Conflicto("TRASTEO_NO_INICIADO", "El trasteo no está en curso")
    archivo_id = None
    if foto is not None:
        nombre, contenido = foto
        archivo = await guardar_archivo(
            uow,
            almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "trasteos",
            nombre,
            contenido,
            PDF_O_IMAGEN,
            max_bytes,
            limpiador=limpiador,
        )
        archivo_id = archivo.id
    novedades = _texto(novedades_danos)
    await uow.trasteos.terminar(
        contexto.conjunto_id,
        trasteo.id,
        contexto.usuario.id,
        _texto(observaciones),
        novedades,
        archivo_id,
        ahora,
    )
    await _avisar_salida_de_arrendatario(uow, notificaciones, contexto.conjunto_id, trasteo)
    if novedades:
        await _avisar(
            uow,
            notificaciones,
            contexto.conjunto_id,
            Rol.ADMIN,
            AvisoInmediato(
                tipo="TRASTEO_NOVEDADES",
                titulo=f"Novedades en el trasteo de {trasteo.unidad_etiqueta}",
                cuerpo=novedades,
                ruta="/trasteos",
                etiqueta=f"trasteo-{trasteo.id}",
            ),
        )
    return await obtener(uow, contexto, trasteo.id)


async def _avisar_salida_de_arrendatario(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    trasteo: Trasteo,
) -> None:
    """La salida de un arrendatario avisa al propietario y al ADMIN para cerrar el arriendo."""
    if trasteo.datos.tipo != TipoTrasteo.SALIDA:
        return
    arrendatarios = await uow.membresias.buscar(
        conjunto_id,
        rol=Rol.RESIDENT,
        unidad_id=trasteo.unidad_id,
        tipo_residente=TipoResidente.ARRENDATARIO,
    )
    if not any(m.usuario.id == trasteo.solicitado_por_id for m in arrendatarios):
        return
    propietarios = await uow.membresias.buscar(
        conjunto_id,
        rol=Rol.RESIDENT,
        unidad_id=trasteo.unidad_id,
        tipo_residente=TipoResidente.PROPIETARIO,
    )
    administradores = await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    await notificaciones.notificar(
        uow,
        conjunto_id,
        [m.usuario for m in (*propietarios, *administradores)],
        AvisoInmediato(
            tipo="SALIDA_ARRENDATARIO",
            titulo=f"Salida del arrendatario de {trasteo.unidad_etiqueta}",
            cuerpo=f"{trasteo.solicitado_por_nombre} terminó su trasteo de salida. "
            "Si el arriendo terminó, ciérralo en tuCasa para retirar sus accesos.",
            ruta=f"/unidades/{trasteo.unidad_id}",
            etiqueta=f"trasteo-{trasteo.id}",
        ),
    )


async def foto_novedad(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, trasteo_id: UUID
) -> str:
    trasteo = await obtener(uow, contexto, trasteo_id)
    return await url_de(almacen, trasteo.foto_novedad)
