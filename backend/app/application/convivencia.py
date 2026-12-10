"""Procesos de convivencia y sanciones (sección 6.8, Art. 59 y 60 Ley 675 de 2001).

Debido proceso:
    ABIERTO → CITADO_A_DESCARGOS (citación en PDF y plazo en días hábiles) → EN_DECISION
    (con los descargos o vencido el plazo) → SANCIONADO o ARCHIVADO → EN_RECURSO (si la unidad
    recurre dentro del plazo) → EN_FIRME o ARCHIVADO. Si no hay recurso, al vencer el plazo
    la sanción queda EN_FIRME (tarea programada).

Decide el órgano que define el reglamento para la conducta: el consejo vota (mayoría de los
consejeros activos al abrir la ronda, sin los que residen en la unidad del proceso, que quedan
impedidos y así consta en el expediente) o la administración registra la decisión de la
asamblea con el acta.

Los descargos y el recurso siempre se reciben. Si al abrir la votación del consejo ningún
consejero puede votar, el proceso queda PENDIENTE_INSTANCIA (consta en el expediente y se avisa a
la administración) y no corre ningún plazo en contra de la unidad: el plazo del recurso solo
empieza con la decisión y la firmeza solo toma procesos SANCIONADOS. La administración, con
motivo, reabre la votación cuando haya consejeros habilitados, remite el proceso a la asamblea
y registra lo que ella decidió (con el acta y la fecha; la multa y los días no superan los de la
conducta copiados al abrir) o lo archiva.

La multa no supera dos veces la cuota ordinaria mensual de la unidad (Art. 59); si la conducta
tiene un valor mayor, se ajusta al tope y la decisión lo deja escrito.
Una multa en firme se cobra en la siguiente cuenta de cobro de la unidad.

La multa y los días de restricción son los de la conducta al abrir el proceso (se copian en
él): editar la conducta después no cambia los procesos ya abiertos.

Si la conducta acarrea restricción (Art. 59 num. 3), la decisión copia los días al proceso y la
restricción corre desde el día en que la sanción queda en firme: mientras dure, la unidad no
reserva zonas comunes no esenciales. Las reservas que ya tenía en ese periodo no se cancelan
solas: se avisa a la administración para que decida.

El propietario ve todos los procesos de su unidad; el arrendatario y el familiar, los abiertos
desde el inicio de su membresía.

Los plazos cuentan días hábiles de lunes a viernes; los festivos no se descuentan.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import AvisosDiferidos, Notificador, ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import lineas_por_concepto
from app.domain.comunidad import (
    Actuacion,
    CambioProceso,
    Conducta,
    NuevaActuacion,
    NuevoProceso,
    ProcesoSancion,
    VotoSancion,
    periodo_restriccion,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    CategoriaDocumento,
    EstadoReserva,
    EstadoSancion,
    OrganoDecisor,
    OrigenSancion,
    Rol,
    RondaSancion,
    TipoActuacion,
    TipoConcepto,
    TipoDocumentoGenerado,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo
from app.domain.texto_enriquecido import texto_enriquecido

_log = logging.getLogger(__name__)
_MAX_TEXTO = 5000
_SABADO = 5
_TOPE_CUOTAS = 2
_ABIERTOS = frozenset(
    {
        EstadoSancion.ABIERTO,
        EstadoSancion.CITADO_A_DESCARGOS,
        EstadoSancion.EN_DECISION,
        EstadoSancion.EN_RECURSO,
        EstadoSancion.PENDIENTE_INSTANCIA,
    }
)


@dataclass(frozen=True, slots=True)
class Expediente:
    proceso: ProcesoSancion
    actuaciones: Sequence[Actuacion]
    # Votos de la ronda en curso o de la última (solo para la administración y el consejo).
    votos: Sequence[VotoSancion] | None
    # Si quien consulta puede votar ahora: consejero convocado a la ronda en curso que no ha votado.
    puedo_votar: bool


def sumar_dias_habiles(desde: date, dias: int) -> date:
    """Fecha que resulta de contar ``dias`` hábiles (lunes a viernes) después de ``desde``."""
    fecha = desde
    contados = 0
    while contados < dias:
        fecha += timedelta(days=1)
        if fecha.weekday() < _SABADO:
            contados += 1
    return fecha


def _texto_con_formato(valor: str) -> str:
    """Hechos, citación, descargos, pruebas, decisión y recurso: HTML limpio del editor."""
    return texto_enriquecido(valor, "TEXTO_INVALIDO", "El texto", _MAX_TEXTO)


def _texto(valor: str | None, obligatorio: bool = True) -> str:
    limpio = (valor or "").strip()
    if (obligatorio and not limpio) or len(limpio) > _MAX_TEXTO:
        raise DatosInvalidos(
            "TEXTO_INVALIDO", f"El texto debe tener de 1 a {_MAX_TEXTO} caracteres"
        )
    return limpio


def _cambio(proceso: ProcesoSancion, **campos: object) -> CambioProceso:
    base = CambioProceso(
        estado=proceso.estado,
        plazo_descargos=proceso.plazo_descargos,
        plazo_recurso=proceso.plazo_recurso,
        ronda=proceso.ronda,
        consejeros_requeridos=proceso.consejeros_requeridos,
        valor_multa=proceso.valor_multa,
        en_firme_en=proceso.en_firme_en,
        dias_restriccion=proceso.dias_restriccion,
        restriccion_desde=proceso.restriccion_desde,
        restriccion_hasta=proceso.restriccion_hasta,
    )
    return replace(base, **campos)  # type: ignore[arg-type]


def _en_firme(
    proceso: ProcesoSancion, hoy: date, ahora: datetime, **campos: object
) -> CambioProceso:
    """La sanción queda en firme; si acarrea restricción, esta corre desde hoy."""
    periodo = periodo_restriccion(hoy, proceso.dias_restriccion)
    return _cambio(
        proceso,
        estado=EstadoSancion.EN_FIRME,
        en_firme_en=ahora,
        restriccion_desde=periodo[0] if periodo else None,
        restriccion_hasta=periodo[1] if periodo else None,
        **campos,
    )


def _texto_firmeza(cambio: CambioProceso, valor_multa: int | None) -> str:
    partes = []
    if valor_multa:
        partes.append("La multa se cobrará en la próxima cuenta de cobro de la unidad.")
    if cambio.restriccion_desde and cambio.restriccion_hasta:
        partes.append(
            "La unidad no puede reservar zonas comunes no esenciales del "
            f"{cambio.restriccion_desde:%d/%m/%Y} al {cambio.restriccion_hasta:%d/%m/%Y}."
        )
    return " ".join(partes)


async def _avisar_reservas_en_restriccion(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    proceso: ProcesoSancion,
    cambio: CambioProceso,
) -> None:
    """Las reservas que la unidad ya tenía en el periodo no se cancelan solas: la
    administración decide (pueden estar pagadas o tener invitados avisados)."""
    if cambio.restriccion_desde is None or cambio.restriccion_hasta is None:
        return
    reservas = await uow.reservas.listar(
        proceso.conjunto_id,
        cambio.restriccion_desde,
        cambio.restriccion_hasta,
        unidad_ids=frozenset({proceso.unidad_id}),
        estados=frozenset(
            {EstadoReserva.PENDIENTE_PAGO, EstadoReserva.APROBADA, EstadoReserva.CONFIRMADA}
        ),
    )
    zonas = {z.id: z for z in await uow.zonas.listar(proceso.conjunto_id, False)}
    afectadas = [
        r for r in reservas if (z := zonas.get(r.zona_id)) is not None and not z.datos.esencial
    ]
    if not afectadas:
        return
    await _avisar(
        uow,
        notificaciones,
        proceso,
        await _usuarios(uow, proceso.conjunto_id, Rol.ADMIN),
        f"Reservas durante una restricción: {proceso.radicado}",
        f"{proceso.unidad_etiqueta} tiene {len(afectadas)} reserva(s) de zonas no esenciales "
        "dentro del periodo de restricción. Decide si las cancelas.",
    )


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


async def _usuarios(
    uow: UnidadDeTrabajo, conjunto_id: UUID, rol: Rol, unidad_id: UUID | None = None
) -> list[Usuario]:
    return [
        m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=rol, unidad_id=unidad_id)
    ]


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    proceso: ProcesoSancion,
    usuarios: list[Usuario],
    titulo: str,
    cuerpo: str,
) -> None:
    await notificaciones.notificar(
        uow,
        proceso.conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="CONVIVENCIA",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=f"/convivencia/{proceso.id}",
            etiqueta=f"convivencia-{proceso.id}",
        ),
    )


async def _auditar(
    uow: UnidadDeTrabajo, proceso: ProcesoSancion, accion: str, usuario_id: UUID | None
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="proceso_sancion",
            entidad_id=str(proceso.id),
            usuario_id=usuario_id,
            conjunto_id=proceso.conjunto_id,
            datos={"radicado": proceso.radicado},
        )
    )


async def _actuar(
    uow: UnidadDeTrabajo,
    proceso: ProcesoSancion,
    tipo: TipoActuacion,
    autor_id: UUID | None,
    texto: str,
    ahora: datetime,
    adjunto_archivo_id: UUID | None = None,
    acta_documento_id: UUID | None = None,
) -> Actuacion:
    return await uow.convivencia.agregar_actuacion(
        NuevaActuacion(
            conjunto_id=proceso.conjunto_id,
            proceso_id=proceso.id,
            tipo=tipo,
            autor_id=autor_id,
            texto=texto,
            adjunto_archivo_id=adjunto_archivo_id,
            acta_documento_id=acta_documento_id,
            fecha=ahora,
        )
    )


async def _adjunto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
) -> UUID | None:
    if adjunto is None:
        return None
    nombre, contenido = adjunto
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "convivencia",
        nombre,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        limpiador=limpiador,
    )
    return archivo.id


async def _proceso(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, proceso_id: UUID, *, bloquear: bool = False
) -> ProcesoSancion:
    proceso = await uow.convivencia.proceso(contexto.conjunto_id, proceso_id, bloquear=bloquear)
    visible = proceso is not None and (
        contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO)
        or (
            proceso.unidad_id in contexto.unidad_ids
            and contexto.ve_historial(proceso.unidad_id, proceso.abierto_en)
        )
    )
    if proceso is None or not visible:
        raise NoEncontrado("PROCESO_NO_ENCONTRADO", "El proceso no existe")
    return proceso


async def cuota_ordinaria_mensual(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> int:
    """Cuota ordinaria mensual de la unidad con los conceptos vigentes (sin el fondo)."""
    conceptos = [
        c
        for c in await uow.configuracion_cartera.conceptos(conjunto_id, solo_activos=True)
        if c.datos.tipo == TipoConcepto.ORDINARIA and not c.es_fondo
    ]
    unidades = {u.id: u.coeficiente for u in await uow.unidades.listar(conjunto_id) if u.activa}
    if unidad_id not in unidades:
        return 0
    lineas = lineas_por_concepto(conceptos, unidades, Decimal(0))
    return sum(linea.valor for linea in lineas[unidad_id])


# -- apertura y citación ---------------------------------------------------------------------


async def abrir(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    conducta_id: UUID,
    hechos: str,
    origen: OrigenSancion,
    pqrs_id: UUID | None,
    ahora: datetime,
) -> ProcesoSancion:
    _exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
    if unidad is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    conducta = await uow.convivencia.conducta(conjunto_id, conducta_id)
    if conducta is None or not conducta.datos.activa:
        raise DatosInvalidos("CONDUCTA_INVALIDA", "La conducta no existe o no está activa")
    if (origen == OrigenSancion.PQRS) != (pqrs_id is not None):
        raise DatosInvalidos("ORIGEN_INVALIDO", "Indica la PQRS solo si el proceso nace de una")
    if pqrs_id is not None and await uow.pqrs.por_id(conjunto_id, pqrs_id) is None:
        raise DatosInvalidos("PQRS_INVALIDA", "La PQRS no existe")
    texto = _texto_con_formato(hechos)
    proceso = await uow.convivencia.crear_proceso(
        NuevoProceso(
            conjunto_id=conjunto_id,
            unidad_id=unidad_id,
            conducta=conducta,
            hechos=texto,
            origen=origen,
            pqrs_id=pqrs_id,
            abierto_por_id=contexto.usuario.id,
            abierto_en=ahora,
        )
    )
    await _actuar(uow, proceso, TipoActuacion.APERTURA, contexto.usuario.id, texto, ahora)
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_ABIERTO", contexto.usuario.id)
    return proceso


async def citar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    texto: str,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    """Cita a la unidad a presentar descargos y genera la citación en PDF (se envía por correo
    a los residentes de la unidad)."""
    _exigir_admin(contexto)
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.estado != EstadoSancion.ABIERTO:
        raise Conflicto("ESTADO_INVALIDO", "El proceso ya tiene citación")
    configuracion = await uow.convivencia.configuracion(contexto.conjunto_id)
    plazo = sumar_dias_habiles(hoy, configuracion.dias_descargos)
    await uow.convivencia.actualizar_proceso(
        contexto.conjunto_id,
        proceso.id,
        _cambio(proceso, estado=EstadoSancion.CITADO_A_DESCARGOS, plazo_descargos=plazo),
        ahora,
    )
    await _actuar(
        uow, proceso, TipoActuacion.CITACION, contexto.usuario.id, _texto_con_formato(texto), ahora
    )
    await uow.documentos_generados.encolar_trabajo(
        contexto.conjunto_id, TipoDocumentoGenerado.CITACION_DESCARGOS, proceso.id, True, ahora
    )
    await _avisar(
        uow,
        notificaciones,
        proceso,
        await _usuarios(uow, contexto.conjunto_id, Rol.RESIDENT, proceso.unidad_id),
        f"Citación a descargos {proceso.radicado}",
        f"Presenta tus descargos hasta el {plazo:%d/%m/%Y}.",
    )
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_CITADO", contexto.usuario.id)
    return await expediente(uow, contexto, proceso.id)


# -- rondas de decisión ----------------------------------------------------------------------


async def _consejeros_habilitados(
    uow: UnidadDeTrabajo, proceso: ProcesoSancion
) -> tuple[list[Usuario], list[str]]:
    """Consejeros activos que pueden votar y nombres de los impedidos: quien reside en la unidad
    del proceso tiene interés en la decisión y no vota."""
    residentes = {
        u.id for u in await _usuarios(uow, proceso.conjunto_id, Rol.RESIDENT, proceso.unidad_id)
    }
    todos = await _usuarios(uow, proceso.conjunto_id, Rol.CONSEJO)
    habilitados = [c for c in todos if c.id not in residentes]
    impedidos = sorted({c.nombre_completo for c in todos if c.id in residentes})
    return habilitados, impedidos


def _sin_consejo(impedidos: Sequence[str]) -> Conflicto:
    return Conflicto(
        "SIN_CONSEJO",
        "El conjunto no tiene consejeros activos que puedan decidir"
        + (" (los demás residen en la unidad del proceso)" if impedidos else "")
        + "; la votación sigue sin abrirse",
    )


async def _quedar_pendiente_de_instancia(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    proceso: ProcesoSancion,
    ronda: RondaSancion,
    impedidos: Sequence[str],
    ahora: datetime,
) -> None:
    """Nadie puede votar: el proceso espera a que la administración decida cómo seguir."""
    await uow.convivencia.actualizar_proceso(
        proceso.conjunto_id,
        proceso.id,
        _cambio(
            proceso,
            estado=EstadoSancion.PENDIENTE_INSTANCIA,
            ronda=ronda,
            consejeros_requeridos=(),
        ),
        ahora,
    )
    causa = (
        f"todos residen en {proceso.unidad_etiqueta} ({', '.join(impedidos)})"
        if impedidos
        else "el conjunto no tiene consejeros activos"
    )
    que = "la decisión" if ronda == RondaSancion.DECISION else "el recurso"
    await _actuar(
        uow,
        proceso,
        TipoActuacion.SIN_INSTANCIA,
        None,
        f"Ningún consejero puede votar {que}: {causa}. El proceso queda pendiente de "
        "instancia: la administración puede reabrir la votación cuando haya consejeros "
        "habilitados, remitirlo a la asamblea o archivarlo. Mientras tanto no corre ningún "
        "plazo en contra de la unidad.",
        ahora,
    )
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_PENDIENTE_INSTANCIA", None)
    await _avisar(
        uow,
        notificaciones,
        proceso,
        await _usuarios(uow, proceso.conjunto_id, Rol.ADMIN),
        f"Proceso sin consejo que decida: {proceso.radicado}",
        f"Ningún consejero puede votar {que} del proceso de {proceso.unidad_etiqueta}. Reabre "
        "la votación, remítelo a la asamblea o archívalo.",
    )


async def _abrir_ronda(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    proceso: ProcesoSancion,
    ronda: RondaSancion,
    ahora: datetime,
    *,
    exigir_consejo: bool = False,
) -> None:
    """Abre la votación del consejo (o la espera de la asamblea). Si el consejo debe votar y
    nadie puede, el proceso queda pendiente de instancia; con ``exigir_consejo`` (reabrir la
    votación) responde ``409 SIN_CONSEJO`` sin cambiar nada."""
    estado = (
        EstadoSancion.EN_DECISION if ronda == RondaSancion.DECISION else EstadoSancion.EN_RECURSO
    )
    consejeros: list[Usuario] = []
    if proceso.organo_decisor == OrganoDecisor.CONSEJO:
        consejeros, impedidos = await _consejeros_habilitados(uow, proceso)
        if not consejeros:
            if exigir_consejo:
                raise _sin_consejo(impedidos)
            await _quedar_pendiente_de_instancia(
                uow, notificaciones, proceso, ronda, impedidos, ahora
            )
            return
        if impedidos:
            await _actuar(
                uow,
                proceso,
                TipoActuacion.IMPEDIMENTO,
                None,
                f"No votan en esta ronda por residir en {proceso.unidad_etiqueta}: "
                f"{', '.join(impedidos)}.",
                ahora,
            )
    await uow.convivencia.actualizar_proceso(
        proceso.conjunto_id,
        proceso.id,
        _cambio(
            proceso,
            estado=estado,
            ronda=ronda,
            consejeros_requeridos=tuple(sorted({c.id for c in consejeros})),
        ),
        ahora,
    )
    que = "decidir" if ronda == RondaSancion.DECISION else "resolver el recurso de"
    if consejeros:
        await _avisar(
            uow,
            notificaciones,
            proceso,
            consejeros,
            f"Votación pendiente {proceso.radicado}",
            f"El consejo debe {que} el proceso de {proceso.unidad_etiqueta}.",
        )
    else:
        await _avisar(
            uow,
            notificaciones,
            proceso,
            await _usuarios(uow, proceso.conjunto_id, Rol.ADMIN),
            f"Decisión de asamblea pendiente {proceso.radicado}",
            f"Registra el acta de la asamblea para {que} el proceso.",
        )


async def presentar_descargos(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    texto: str,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if not contexto.residencias(proceso.unidad_id):
        raise AccesoDenegado(
            "SOLO_LA_UNIDAD", "Solo los residentes de la unidad presentan descargos"
        )
    if proceso.estado != EstadoSancion.CITADO_A_DESCARGOS:
        raise Conflicto("ESTADO_INVALIDO", "El proceso no está en etapa de descargos")
    if proceso.plazo_descargos is not None and hoy > proceso.plazo_descargos:
        raise Conflicto("PLAZO_VENCIDO", "El plazo para presentar descargos ya venció")
    archivo_id = await _adjunto(uow, almacen, limpiador, contexto, adjunto, max_bytes)
    await _actuar(
        uow,
        proceso,
        TipoActuacion.DESCARGOS,
        contexto.usuario.id,
        _texto_con_formato(texto),
        ahora,
        archivo_id,
    )
    await _abrir_ronda(uow, notificaciones, proceso, RondaSancion.DECISION, ahora)
    await _auditar(uow, proceso, "DESCARGOS_PRESENTADOS", contexto.usuario.id)
    return await expediente(uow, contexto, proceso.id)


async def pasar_a_decision(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    """Vencido el plazo sin descargos, la administración pasa el proceso a decisión."""
    _exigir_admin(contexto)
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.estado != EstadoSancion.CITADO_A_DESCARGOS:
        raise Conflicto("ESTADO_INVALIDO", "El proceso no está en etapa de descargos")
    if proceso.plazo_descargos is not None and hoy <= proceso.plazo_descargos:
        raise Conflicto(
            "PLAZO_VIGENTE",
            f"La unidad puede presentar descargos hasta el {proceso.plazo_descargos:%d/%m/%Y}",
        )
    await _abrir_ronda(uow, notificaciones, proceso, RondaSancion.DECISION, ahora)
    return await expediente(uow, contexto, proceso.id)


async def agregar_prueba(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    texto: str,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    ahora: datetime,
) -> Expediente:
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.estado not in _ABIERTOS:
        raise Conflicto("PROCESO_CERRADO", "El proceso ya no admite pruebas")
    archivo_id = await _adjunto(uow, almacen, limpiador, contexto, adjunto, max_bytes)
    await _actuar(
        uow,
        proceso,
        TipoActuacion.PRUEBA,
        contexto.usuario.id,
        _texto_con_formato(texto),
        ahora,
        archivo_id,
    )
    return await expediente(uow, contexto, proceso.id)


async def votar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    sancionar: bool,
    comentario: str | None,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    """Voto de un consejero. En la ronda de recurso, votar a favor confirma la sanción.
    La ronda se decide cuando una opción alcanza la mayoría de los consejeros requeridos."""
    if not contexto.tiene_rol(Rol.CONSEJO):
        raise AccesoDenegado("SOLO_CONSEJO", "Solo los consejeros votan")
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.organo_decisor != OrganoDecisor.CONSEJO or proceso.ronda is None:
        raise Conflicto("SIN_VOTACION", "El proceso no tiene una votación del consejo abierta")
    if proceso.estado not in {EstadoSancion.EN_DECISION, EstadoSancion.EN_RECURSO}:
        raise Conflicto("SIN_VOTACION", "El proceso no tiene una votación del consejo abierta")
    if contexto.usuario.id not in proceso.consejeros_requeridos:
        raise AccesoDenegado("NO_CONVOCADO", "No estabas en el consejo al abrir esta votación")
    detalle = _texto(comentario, obligatorio=False) or None
    if not await uow.convivencia.votar(
        proceso.conjunto_id,
        proceso.id,
        proceso.ronda,
        contexto.usuario.id,
        sancionar,
        detalle,
        ahora,
    ):
        raise Conflicto("VOTO_REPETIDO", "Ya votaste en esta ronda")
    await _evaluar_ronda(uow, notificaciones, proceso, hoy, ahora)
    return await expediente(uow, contexto, proceso.id)


async def _evaluar_ronda(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    proceso: ProcesoSancion,
    hoy: date,
    ahora: datetime,
) -> bool:
    """Decide la ronda del consejo si una opción ya tiene mayoría o la otra ya no la alcanza.

    Votan los consejeros convocados al abrir la ronda que siguen en el consejo; los votos ya
    emitidos cuentan aunque quien votó haya salido. Así la ronda no queda bloqueada cuando un
    convocado deja el consejo sin votar. Devuelve si la ronda quedó decidida.
    """
    if proceso.ronda is None or proceso.organo_decisor != OrganoDecisor.CONSEJO:
        return False
    votos = await uow.convivencia.votos(proceso.conjunto_id, proceso.id, proceso.ronda)
    activos = {u.id for u in await _usuarios(uow, proceso.conjunto_id, Rol.CONSEJO)}
    votaron = {v.consejero_id for v in votos}
    habilitados = votaron | (set(proceso.consejeros_requeridos) & activos)
    if not habilitados:
        return False
    mayoria = len(habilitados) // 2 + 1
    a_favor = sum(1 for v in votos if v.a_favor)
    en_contra = len(votos) - a_favor
    pendientes = len(habilitados) - len(votos)
    if a_favor < mayoria and a_favor + pendientes >= mayoria:
        return False
    sanciona = a_favor >= mayoria
    texto = (
        f"Decisión del consejo de administración: {a_favor} votos por "
        f"{'sancionar' if proceso.ronda == RondaSancion.DECISION else 'confirmar la sanción'}"
        f" y {en_contra} en contra, de {len(habilitados)} consejeros habilitados para votar."
    )
    await _resolver(uow, notificaciones, proceso, sanciona, texto, None, None, hoy, ahora)
    return True


async def revisar_rondas(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Tarea diaria: decide las rondas del consejo que quedaron definidas porque un consejero
    convocado salió del consejo sin votar. Devuelve cuántas decidió."""
    decididas = 0
    for pendiente in await uow.convivencia.rondas_del_consejo_abiertas():
        proceso = await uow.convivencia.proceso(pendiente.conjunto_id, pendiente.id, bloquear=True)
        if proceso is not None and await _evaluar_ronda(uow, notificaciones, proceso, hoy, ahora):
            decididas += 1
    return decididas


async def registrar_decision_asamblea(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    sancionar: bool,
    texto: str,
    acta_documento_id: UUID,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    _exigir_admin(contexto)
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.organo_decisor != OrganoDecisor.ASAMBLEA:
        raise Conflicto("DECIDE_EL_CONSEJO", "Este proceso lo decide el consejo con su votación")
    if proceso.estado not in {EstadoSancion.EN_DECISION, EstadoSancion.EN_RECURSO}:
        raise Conflicto("ESTADO_INVALIDO", "El proceso no está pendiente de decisión")
    acta = await uow.documentos.por_id(contexto.conjunto_id, acta_documento_id)
    if acta is None or acta.categoria != CategoriaDocumento.ACTA_ASAMBLEA:
        raise DatosInvalidos("ACTA_INVALIDA", "El acta debe estar en el repositorio documental")
    await _resolver(
        uow,
        notificaciones,
        proceso,
        sancionar,
        _texto_con_formato(texto),
        contexto.usuario.id,
        acta_documento_id,
        hoy,
        ahora,
    )
    return await expediente(uow, contexto, proceso.id)


async def _resolver(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    proceso: ProcesoSancion,
    sancionar: bool,
    texto: str,
    autor_id: UUID | None,
    acta_documento_id: UUID | None,
    hoy: date,
    ahora: datetime,
    *,
    multa: int | None = None,
    dias_restriccion: int | None = None,
    adjunto_archivo_id: UUID | None = None,
) -> None:
    """Registra la decisión de la ronda. ``multa`` y ``dias_restriccion`` (la decisión de una
    asamblea a la que se remitió el proceso) reemplazan los de la conducta copiados al abrir,
    sin superarlos; la multa se ajusta igual al tope legal."""
    conjunto_id = proceso.conjunto_id
    es_recurso = proceso.ronda == RondaSancion.RECURSO
    tipo = TipoActuacion.DECISION_RECURSO if es_recurso else TipoActuacion.DECISION
    if not sancionar:
        cambio = _cambio(proceso, estado=EstadoSancion.ARCHIVADO, ronda=None)
        titulo = "Proceso archivado" if not es_recurso else "Sanción revocada"
    elif es_recurso:
        cambio = _en_firme(proceso, hoy, ahora, ronda=None)
        titulo = "Sanción confirmada y en firme"
    else:
        # La copia de la conducta al abrir el proceso, no su valor actual.
        valor = proceso.multa_conducta if multa is None else multa
        dias = proceso.dias_restriccion_conducta if dias_restriccion is None else dias_restriccion
        if dias:
            texto = (
                f"{texto} Además, la unidad no podrá reservar zonas comunes no esenciales "
                f"durante {dias} días desde que la sanción quede en firme (Art. 59 num. 3)."
            )
        tope = _TOPE_CUOTAS * await cuota_ordinaria_mensual(uow, conjunto_id, proceso.unidad_id)
        if valor > tope:
            # Sin cuota ordinaria configurada el tope es cero: no se puede imponer multa.
            texto = (
                f"{texto} Multa ajustada al tope legal de dos cuotas ordinarias (Art. 59)."
                if tope
                else f"{texto} No se impone multa: la unidad no tiene cuota ordinaria "
                "configurada para calcular el tope legal (Art. 59)."
            )
            valor = tope
        configuracion = await uow.convivencia.configuracion(conjunto_id)
        cambio = _cambio(
            proceso,
            estado=EstadoSancion.SANCIONADO,
            ronda=None,
            valor_multa=valor,
            dias_restriccion=dias or None,
            plazo_recurso=sumar_dias_habiles(hoy, configuracion.dias_recurso),
        )
        titulo = "Sanción impuesta"
    await uow.convivencia.actualizar_proceso(conjunto_id, proceso.id, cambio, ahora)
    await _actuar(
        uow,
        proceso,
        tipo,
        autor_id,
        texto[:_MAX_TEXTO],
        ahora,
        adjunto_archivo_id,
        acta_documento_id,
    )
    await uow.documentos_generados.encolar_trabajo(
        conjunto_id, TipoDocumentoGenerado.DECISION_SANCION, proceso.id, True, ahora
    )
    await _auditar(uow, proceso, f"PROCESO_CONVIVENCIA_{cambio.estado.value}", autor_id)
    if cambio.estado == EstadoSancion.SANCIONADO and cambio.plazo_recurso:
        cuerpo = f"Puedes interponer recurso hasta el {cambio.plazo_recurso:%d/%m/%Y}."
    elif cambio.estado == EstadoSancion.EN_FIRME:
        cuerpo = _texto_firmeza(cambio, proceso.valor_multa) or (
            "Consulta la decisión en el expediente."
        )
        await _avisar_reservas_en_restriccion(uow, notificaciones, proceso, cambio)
    else:
        cuerpo = "Consulta la decisión en el expediente."

    await _avisar(
        uow,
        notificaciones,
        proceso,
        await _usuarios(uow, conjunto_id, Rol.RESIDENT, proceso.unidad_id),
        f"{titulo}: {proceso.radicado}",
        cuerpo,
    )


@dataclass(frozen=True, slots=True)
class DecisionRemitida:
    """Lo que decidió la asamblea a la que la administración remitió un proceso pendiente de
    instancia. En la ronda de recurso, ``sancionar`` confirma la sanción ya impuesta (sin
    multa ni días nuevos)."""

    sancionar: bool
    fecha_asamblea: date
    motivo: str
    texto: str
    valor_multa: int | None = None
    dias_restriccion: int | None = None


async def _pendiente_de_instancia(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, proceso_id: UUID
) -> ProcesoSancion:
    _exigir_admin(contexto)
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.estado != EstadoSancion.PENDIENTE_INSTANCIA or proceso.ronda is None:
        raise Conflicto("ESTADO_INVALIDO", "El proceso no está pendiente de instancia")
    return proceso


async def reabrir_votacion(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    motivo: str,
    ahora: datetime,
) -> Expediente:
    """La administración reabre la votación del consejo cuando ya hay consejeros habilitados
    (``409 SIN_CONSEJO`` si sigue sin haberlos)."""
    proceso = await _pendiente_de_instancia(uow, contexto, proceso_id)
    texto = _texto(motivo)
    ronda = proceso.ronda or RondaSancion.DECISION
    consejeros, impedidos = await _consejeros_habilitados(uow, proceso)
    if not consejeros:
        raise _sin_consejo(impedidos)
    await _actuar(
        uow,
        proceso,
        TipoActuacion.REAPERTURA,
        contexto.usuario.id,
        f"Se reabre la votación del consejo. Motivo: {texto}"[:_MAX_TEXTO],
        ahora,
    )
    await _abrir_ronda(uow, notificaciones, proceso, ronda, ahora, exigir_consejo=True)
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_VOTACION_REABIERTA", contexto.usuario.id)
    return await expediente(uow, contexto, proceso.id)


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _validar_remision(
    proceso: ProcesoSancion, decision: DecisionRemitida, ahora_local: datetime
) -> None:
    if decision.fecha_asamblea > ahora_local.date():
        raise DatosInvalidos("FECHA_FUTURA", "La fecha de la asamblea no puede ser futura")
    if decision.fecha_asamblea < proceso.abierto_en.astimezone(ahora_local.tzinfo).date():
        raise DatosInvalidos(
            "FECHA_INVALIDA", "La fecha de la asamblea no puede ser anterior a la apertura"
        )
    con_valores = decision.valor_multa is not None or decision.dias_restriccion is not None
    if proceso.ronda == RondaSancion.RECURSO or not decision.sancionar:
        if con_valores:
            raise DatosInvalidos(
                "SIN_MULTA_NI_DIAS",
                "Solo una sanción en la decisión (no en el recurso) lleva multa y días",
            )
        return
    if decision.valor_multa is None or decision.dias_restriccion is None:
        raise DatosInvalidos("MULTA_REQUERIDA", "Indica la multa y los días que fijó la asamblea")
    if not 0 <= decision.valor_multa <= proceso.multa_conducta:
        raise DatosInvalidos(
            "MULTA_EXCEDE_CONDUCTA",
            f"La multa va de $0 a {_pesos(proceso.multa_conducta)} (la de la conducta)",
        )
    if not 0 <= decision.dias_restriccion <= proceso.dias_restriccion_conducta:
        raise DatosInvalidos(
            "DIAS_EXCEDEN_CONDUCTA",
            f"Los días de restricción van de 0 a {proceso.dias_restriccion_conducta} "
            "(los de la conducta)",
        )


async def remitir_a_asamblea(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    decision: DecisionRemitida,
    acta: tuple[str, bytes],
    max_bytes: int,
    ahora_local: datetime,
) -> Expediente:
    """La administración remite el proceso a la asamblea y registra lo que ella decidió, con el
    acta como soporte. Luego sigue el flujo normal: la sanción se notifica y corre el plazo del
    recurso desde hoy; la decisión del recurso queda en firme o revoca la sanción.
    ``ahora_local`` va en la zona horaria del conjunto (fechas del acta y de la apertura)."""
    proceso = await _pendiente_de_instancia(uow, contexto, proceso_id)
    _validar_remision(proceso, decision, ahora_local)
    hoy, ahora = ahora_local.date(), ahora_local
    motivo = _texto(decision.motivo)
    texto = _texto_con_formato(decision.texto)
    nombre, contenido = acta
    # El acta es el soporte de la decisión: se guarda tal como se recibió.
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "convivencia",
        nombre,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        conservar_original=True,
    )
    fecha = f"{decision.fecha_asamblea:%d/%m/%Y}"
    await _actuar(
        uow,
        proceso,
        TipoActuacion.REMISION_ASAMBLEA,
        contexto.usuario.id,
        f"Se remite a la asamblea por falta de consejeros habilitados. Motivo: {motivo}. "
        f"La asamblea decidió el {fecha} (acta adjunta)."[:_MAX_TEXTO],
        ahora,
        archivo.id,
    )
    await _resolver(
        uow,
        notificaciones,
        proceso,
        decision.sancionar,
        f"Decisión de la asamblea del {fecha}: {texto}",
        contexto.usuario.id,
        None,
        hoy,
        ahora,
        multa=decision.valor_multa,
        dias_restriccion=decision.dias_restriccion,
        adjunto_archivo_id=archivo.id,
    )
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_REMITIDO_ASAMBLEA", contexto.usuario.id)
    return await expediente(uow, contexto, proceso.id)


async def interponer_recurso(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    texto: str,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Expediente:
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if not contexto.residencias(proceso.unidad_id):
        raise AccesoDenegado("SOLO_LA_UNIDAD", "Solo los residentes de la unidad pueden recurrir")
    if proceso.estado != EstadoSancion.SANCIONADO:
        raise Conflicto("ESTADO_INVALIDO", "Solo se recurre una sanción que no está en firme")
    if proceso.plazo_recurso is not None and hoy > proceso.plazo_recurso:
        raise Conflicto("PLAZO_VENCIDO", "El plazo para interponer el recurso ya venció")
    archivo_id = await _adjunto(uow, almacen, limpiador, contexto, adjunto, max_bytes)
    await _actuar(
        uow,
        proceso,
        TipoActuacion.RECURSO,
        contexto.usuario.id,
        _texto_con_formato(texto),
        ahora,
        archivo_id,
    )
    await _abrir_ronda(uow, notificaciones, proceso, RondaSancion.RECURSO, ahora)
    await _auditar(uow, proceso, "RECURSO_INTERPUESTO", contexto.usuario.id)
    return await expediente(uow, contexto, proceso.id)


async def archivar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    motivo: str,
    ahora: datetime,
    notificaciones: ServicioNotificaciones | None = None,
) -> Expediente:
    """La administración archiva un proceso antes de la decisión (por ejemplo, conciliación) o
    uno pendiente de instancia (si estaba en recurso, la sanción queda revocada)."""
    _exigir_admin(contexto)
    proceso = await _proceso(uow, contexto, proceso_id, bloquear=True)
    if proceso.estado not in {
        EstadoSancion.ABIERTO,
        EstadoSancion.CITADO_A_DESCARGOS,
        EstadoSancion.EN_DECISION,
        EstadoSancion.PENDIENTE_INSTANCIA,
    }:
        raise Conflicto("ESTADO_INVALIDO", "El proceso ya fue decidido")
    await uow.convivencia.actualizar_proceso(
        contexto.conjunto_id,
        proceso.id,
        _cambio(proceso, estado=EstadoSancion.ARCHIVADO, ronda=None),
        ahora,
    )
    await _actuar(uow, proceso, TipoActuacion.ARCHIVO, contexto.usuario.id, _texto(motivo), ahora)
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_ARCHIVADO", contexto.usuario.id)
    if proceso.estado == EstadoSancion.PENDIENTE_INSTANCIA and notificaciones is not None:
        # La unidad ya presentó descargos o recurso: se le avisa cómo terminó.
        await _avisar(
            uow,
            notificaciones,
            proceso,
            await _usuarios(uow, proceso.conjunto_id, Rol.RESIDENT, proceso.unidad_id),
            f"Proceso archivado: {proceso.radicado}",
            "Consulta el motivo en el expediente.",
        )
    return await expediente(uow, contexto, proceso.id)


async def _firmar(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    pendiente: ProcesoSancion,
    hoy: date,
    ahora: datetime,
) -> bool:
    # Se vuelve a leer bloqueado: si mientras tanto se interpuso un recurso, ya no se firma.
    proceso = await uow.convivencia.proceso(pendiente.conjunto_id, pendiente.id, bloquear=True)
    if (
        proceso is None
        or proceso.estado != EstadoSancion.SANCIONADO
        or proceso.plazo_recurso is None
        or proceso.plazo_recurso >= hoy
    ):
        return False
    cambio = _en_firme(proceso, hoy, ahora)
    await uow.convivencia.actualizar_proceso(proceso.conjunto_id, proceso.id, cambio, ahora)
    await _actuar(
        uow,
        proceso,
        TipoActuacion.FIRMEZA,
        None,
        "La sanción quedó en firme: venció el plazo sin que se interpusiera recurso.",
        ahora,
    )
    await _auditar(uow, proceso, "PROCESO_CONVIVENCIA_EN_FIRME", None)
    cuerpo = _texto_firmeza(cambio, proceso.valor_multa)
    if cuerpo:
        await _avisar(
            uow,
            notificaciones,
            proceso,
            await _usuarios(uow, proceso.conjunto_id, Rol.RESIDENT, proceso.unidad_id),
            f"Sanción en firme: {proceso.radicado}",
            cuerpo,
        )
    await _avisar_reservas_en_restriccion(uow, notificaciones, proceso, cambio)
    return True


async def firmar_vencidos(
    uow: UnidadDeTrabajo, notificaciones: Notificador, hoy: date, ahora: datetime
) -> int:
    """Tarea diaria: las sanciones sin recurso quedan en firme al vencer el plazo.

    Cada proceso va en su propio punto de guardado: si uno falla, los demás quedan en firme y
    el fallido se reintenta en la siguiente corrida. Los avisos de un proceso salen solo si se
    guardó (y, si ``notificaciones`` acumula, después de confirmar la transacción)."""
    firmados = 0
    for pendiente in await uow.convivencia.por_firmar(hoy):
        avisos = AvisosDiferidos()
        try:
            async with uow.punto_de_guardado():
                if not await _firmar(uow, avisos, pendiente, hoy, ahora):
                    continue
        except Exception:
            _log.exception("No se pudo dejar en firme el proceso %s", pendiente.id)
            continue
        firmados += 1
        await avisos.entregar(uow, notificaciones)
    return firmados


# -- consultas -------------------------------------------------------------------------------


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estado: EstadoSancion | None
) -> Sequence[ProcesoSancion]:
    estados = frozenset({estado}) if estado else None
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        return await uow.convivencia.procesos(contexto.conjunto_id, None, estados)
    if not contexto.unidad_ids:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.convivencia.procesos(
        contexto.conjunto_id, contexto.historial_por_unidad, estados
    )


async def expediente(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, proceso_id: UUID
) -> Expediente:
    proceso = await _proceso(uow, contexto, proceso_id)
    votos = None
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        ronda = proceso.ronda
        if ronda is None:
            tipos = {
                a.tipo for a in await uow.convivencia.actuaciones(contexto.conjunto_id, proceso.id)
            }
            ronda = (
                RondaSancion.RECURSO if TipoActuacion.RECURSO in tipos else RondaSancion.DECISION
            )
        votos = await uow.convivencia.votos(contexto.conjunto_id, proceso.id, ronda)
    usuario_id = contexto.usuario.id
    puedo_votar = (
        proceso.ronda is not None
        and proceso.organo_decisor == OrganoDecisor.CONSEJO
        and contexto.tiene_rol(Rol.CONSEJO)
        and usuario_id in proceso.consejeros_requeridos
        and not any(v.consejero_id == usuario_id for v in votos or ())
    )
    return Expediente(
        proceso=proceso,
        actuaciones=await uow.convivencia.actuaciones(contexto.conjunto_id, proceso.id),
        votos=votos,
        puedo_votar=puedo_votar,
    )


async def adjunto_actuacion(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    proceso_id: UUID,
    actuacion_id: UUID,
) -> str:
    proceso = await _proceso(uow, contexto, proceso_id)
    actuacion = await uow.convivencia.actuacion(contexto.conjunto_id, proceso.id, actuacion_id)
    if actuacion is None or actuacion.adjunto_archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "La actuación no tiene adjunto")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, actuacion.adjunto_archivo_id)
    )


async def proceso_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, proceso_id: UUID
) -> ProcesoSancion:
    """Para los documentos del proceso: la administración, el consejo y la unidad."""
    return await _proceso(uow, contexto, proceso_id)


async def restricciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> Sequence[ProcesoSancion]:
    """Restricciones de zonas comunes vigentes o por venir: la administración y el consejo
    ven todas; el residente, las de sus unidades."""
    if contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        return await uow.convivencia.restricciones_vigentes(contexto.conjunto_id, None, hoy)
    if not contexto.unidad_ids:
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return await uow.convivencia.restricciones_vigentes(
        contexto.conjunto_id, contexto.unidad_ids, hoy
    )


async def conductas(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Conducta]:
    """Conductas activas para abrir procesos (se configuran en la sección CONVIVENCIA)."""
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    return [c for c in await uow.convivencia.conductas(contexto.conjunto_id) if c.datos.activa]
