"""Parqueaderos: mapa en tiempo real, visitantes, residentes, préstamos, avisos de
llegada, asignaciones, sorteo y reportes (README, sección 6.10)."""

import secrets
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.notificaciones import ServicioNotificaciones
from app.application.registros import normalizar_placa
from app.application.sorteo_vehiculos import Inscrito, inscritos_sorteo
from app.application.visitas import residentes_que_habitan
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario, Vehiculo
from app.domain.enums import (
    CATEGORIAS_ASIGNABLES,
    CategoriaParqueadero,
    EstadoAvisoLlegada,
    EstadoCelda,
    EstadoCompromisoSorteo,
    EstadoPrestamo,
    OrigenAsignacion,
    OrigenVisita,
    Rol,
    TipoAcceso,
    TipoOcupacion,
    TipoUnidad,
    TipoVehiculo,
)
from app.domain.parqueaderos import (
    ALGORITMO_SORTEO_VEHICULOS,
    MAX_HORAS_VISITANTE,
    Asignacion,
    AvisoLlegada,
    CompromisoSorteo,
    ConfiguracionParqueaderos,
    NuevaAsignacion,
    NuevaOcupacion,
    NuevoCompromisoSorteo,
    Ocupacion,
    Parqueadero,
    Prestamo,
    SituacionCelda,
    Sorteo,
    TarifaVisitante,
    VehiculoSorteo,
    estado_celda,
    fin_previsto_visitante,
    liquidar,
    prioridad_para_visitante,
    sortear,
    sortear_por_tipo,
)
from app.domain.porteria import AutorizacionVisita
from app.domain.puertos import (
    AvisoInmediato,
    EventoTiempoReal,
    ExcesoTiempo,
    Reloj,
    UnidadDeTrabajo,
    UsoCelda,
    UsoPorHora,
)
from app.domain.reservas_externas import RecursoExterno
from app.domain.sorteos import coincide, huella, lista_parqueaderos, lista_parqueaderos_vehiculos

ROLES_PORTERIA = frozenset({Rol.GUARD, Rol.ADMIN})
ROLES_CONTROL = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
# Eventos de tiempo real que publica este módulo.
EVENTO_CELDAS = "PARQUEADEROS"
EVENTO_AVISO_LLEGADA = "AVISO_LLEGADA"
EVENTO_TIEMPO_EXCEDIDO = "TIEMPO_EXCEDIDO"
_MAX_HORAS_PRESTAMO = 24
_MAX_MINUTOS_LLEGADA = 180
_LIMITE_CELDAS_REPORTE = 10


# -- utilidades --------------------------------------------------------------------------


def exigir_roles(contexto: ContextoConjunto, *roles: Rol) -> None:
    if not contexto.tiene_rol(*roles):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


def _exigir_habitante(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    """Solo quien vive en la unidad usa su parqueadero (no el propietario no residente)."""
    if not any(m.reside_en_unidad for m in contexto.residencias(unidad_id)):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


def unidades_habitadas(contexto: ContextoConjunto) -> list[UUID]:
    return sorted(
        {
            m.unidad_id
            for m in contexto.membresias
            if m.rol == Rol.RESIDENT and m.reside_en_unidad and m.unidad_id is not None
        },
        key=str,
    )


async def configuracion_habilitada(
    uow: UnidadDeTrabajo, conjunto_id: UUID
) -> ConfiguracionParqueaderos:
    configuracion = await uow.configuracion_parqueaderos.obtener(conjunto_id)
    if not configuracion.habilitado:
        raise Conflicto("SIN_PARQUEADEROS", "El conjunto no tiene parqueaderos configurados")
    return configuracion


async def publicar(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    tipo: str,
    unidad_ids: Iterable[UUID] = (),
    datos: dict[str, str] | None = None,
) -> None:
    """Avisa a portería, a la administración y a las unidades afectadas que algo cambió."""
    await uow.eventos.publicar(
        EventoTiempoReal(
            conjunto_id=conjunto_id,
            tipo=tipo,
            roles=ROLES_PORTERIA,
            unidad_ids=frozenset(unidad_ids),
            datos=datos,
        )
    )


async def _guardas(uow: UnidadDeTrabajo, conjunto_id: UUID) -> list[Usuario]:
    return [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=Rol.GUARD)]


async def _celda(
    uow: UnidadDeTrabajo, conjunto_id: UUID, parqueadero_id: UUID, *, bloquear: bool = False
) -> Parqueadero:
    celda = await uow.parqueaderos.por_id(conjunto_id, parqueadero_id, bloquear=bloquear)
    if celda is None or not celda.datos.activo:
        raise NoEncontrado("PARQUEADERO_NO_ENCONTRADO", "La celda no existe")
    return celda


async def _situacion(uow: UnidadDeTrabajo, celda: Parqueadero, ahora: datetime) -> SituacionCelda:
    conjunto_id = celda.conjunto_id
    return SituacionCelda(
        celda=celda,
        asignacion=await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id),
        ocupacion=await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id),
        prestamo=await uow.ocupaciones.prestamo_activo(conjunto_id, celda.id),
        aviso=await uow.ocupaciones.aviso_vigente(conjunto_id, celda.id, ahora),
        reservas_externas=(await _reservas_externas(uow, conjunto_id, ahora)).get(celda.id, ()),
    )


async def _reservas_externas(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ahora: datetime
) -> dict[UUID, tuple[tuple[datetime, datetime], ...]]:
    """Franjas de las reservas de externos por celda, hasta el máximo de horas que puede
    quedarse un visitante (lo que alcanza a recortar su permanencia)."""
    franjas: dict[UUID, list[tuple[datetime, datetime]]] = {}
    for reserva in await uow.reservas_externas.vivas_en(
        conjunto_id, ahora, ahora + timedelta(hours=MAX_HORAS_VISITANTE)
    ):
        if reserva.franja.recurso == RecursoExterno.PARQUEADERO:
            franjas.setdefault(reserva.franja.recurso_id, []).append(
                (reserva.franja.desde, reserva.franja.hasta)
            )
    return {celda: tuple(lista) for celda, lista in franjas.items()}


async def situaciones(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ahora: datetime
) -> list[SituacionCelda]:
    """Situación de todas las celdas activas, con cinco consultas en total."""
    asignaciones = {
        a.parqueadero_id: a for a in await uow.parqueaderos.asignaciones_vigentes(conjunto_id)
    }
    ocupaciones = {o.parqueadero_id: o for o in await uow.ocupaciones.abiertas(conjunto_id)}
    prestamos = {p.parqueadero_id: p for p in await uow.ocupaciones.prestamos_activos(conjunto_id)}
    avisos = {
        a.parqueadero_id: a for a in await uow.ocupaciones.avisos_vigentes(conjunto_id, ahora)
    }
    reservas = await _reservas_externas(uow, conjunto_id, ahora)
    return [
        SituacionCelda(
            celda=celda,
            asignacion=asignaciones.get(celda.id),
            ocupacion=ocupaciones.get(celda.id),
            prestamo=prestamos.get(celda.id),
            aviso=avisos.get(celda.id),
            reservas_externas=reservas.get(celda.id, ()),
        )
        for celda in await uow.parqueaderos.listar(conjunto_id)
    ]


@dataclass(frozen=True, slots=True)
class ValorEnCurso:
    """Lo que llevaría pagando un visitante si saliera ahora."""

    valor: int
    minutos: int
    # Minutos que le quedan de tiempo gratis (0 si ya los agotó).
    minutos_gratis_restantes: int


def valor_en_curso(
    ocupacion: Ocupacion,
    configuracion: ConfiguracionParqueaderos,
    tarifas: dict[TipoVehiculo, TarifaVisitante],
    ahora: datetime,
) -> ValorEnCurso | None:
    if ocupacion.tipo != TipoOcupacion.VISITANTE or not configuracion.cobro_activo:
        return None
    tarifa = tarifas.get(ocupacion.tipo_vehiculo)
    if tarifa is None or not tarifa.datos.activa:
        return None
    liquidacion = liquidar(
        ocupacion.inicio,
        max(ahora, ocupacion.inicio),
        tarifa.datos,
        configuracion.modo_inicio_cobro,
        configuracion.unidad_cobro,
        configuracion.minutos_fraccion,
    )
    return ValorEnCurso(
        valor=liquidacion.valor,
        minutos=liquidacion.minutos_totales,
        minutos_gratis_restantes=max(tarifa.datos.minutos_gratis - liquidacion.minutos_totales, 0),
    )


# -- mapa de portería --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CeldaEnMapa:
    situacion: SituacionCelda
    estado: EstadoCelda
    en_curso: ValorEnCurso | None


@dataclass(frozen=True, slots=True)
class Mapa:
    configuracion: ConfiguracionParqueaderos
    celdas: list[CeldaEnMapa]
    ahora: datetime


async def mapa(uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto) -> Mapa:
    exigir_roles(contexto, *ROLES_PORTERIA)
    configuracion = await configuracion_habilitada(uow, contexto.conjunto_id)
    ahora = reloj.ahora()
    tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(contexto.conjunto_id, ahora)
    celdas = [
        CeldaEnMapa(
            situacion=s,
            estado=estado_celda(s, configuracion, ahora),
            en_curso=valor_en_curso(s.ocupacion, configuracion, tarifas, ahora)
            if s.ocupacion
            else None,
        )
        for s in await situaciones(uow, contexto.conjunto_id, ahora)
    ]
    return Mapa(configuracion=configuracion, celdas=celdas, ahora=ahora)


async def sugerencias(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    tipo_vehiculo: TipoVehiculo,
    movilidad_reducida: bool,
) -> list[Parqueadero]:
    """Celdas libres para un visitante, en el orden en que conviene asignarlas."""
    exigir_roles(contexto, *ROLES_PORTERIA)
    configuracion = await configuracion_habilitada(uow, contexto.conjunto_id)
    ahora = reloj.ahora()
    candidatas: list[tuple[int, str, Parqueadero]] = []
    for situacion in await situaciones(uow, contexto.conjunto_id, ahora):
        if situacion.celda.tipo_vehiculo != tipo_vehiculo:
            continue
        if estado_celda(situacion, configuracion, ahora) != EstadoCelda.LIBRE:
            continue
        prioridad = prioridad_para_visitante(situacion, movilidad_reducida, ahora)
        if prioridad is not None:
            candidatas.append((prioridad, situacion.celda.codigo, situacion.celda))
    return [c for _, _, c in sorted(candidatas, key=lambda x: (x[0], x[1]))]


def _fin_autorizacion(visita: AutorizacionVisita | None) -> datetime | None:
    """Hasta cuándo autoriza la visita la estadía del vehículo.

    Solo la franja de una visita previa limita el parqueo. En una visita aprobada en portería
    (o ingresada por protocolo) ``fecha_fin`` es la espera o la ventana para registrar el
    ingreso, no la estadía: rige solo ``horas_max_visitante``."""
    if visita is None or visita.origen == OrigenVisita.EN_PORTERIA:
        return None
    return visita.fecha_fin


async def _exigir_libre_para_visitante(
    uow: UnidadDeTrabajo,
    configuracion: ConfiguracionParqueaderos,
    celda: Parqueadero,
    tipo_vehiculo: TipoVehiculo,
    ahora: datetime,
) -> SituacionCelda:
    situacion = await _situacion(uow, celda, ahora)
    estado = estado_celda(situacion, configuracion, ahora)
    if estado == EstadoCelda.RESIDENTE_EN_CAMINO:
        raise Conflicto("RESIDENTE_EN_CAMINO", "El residente de esta celda viene llegando")
    if estado != EstadoCelda.LIBRE:
        raise Conflicto("CELDA_NO_DISPONIBLE", "La celda no está disponible para visitantes")
    if celda.tipo_vehiculo != tipo_vehiculo:
        raise Conflicto("TIPO_VEHICULO", "La celda no corresponde al tipo de vehículo")
    return situacion


async def asignar_visitante(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    registro_acceso_id: UUID,
    parqueadero_id: UUID,
    tipo_vehiculo: TipoVehiculo,
    placa: str | None,
) -> Ocupacion:
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    configuracion = await configuracion_habilitada(uow, conjunto_id)
    registro = await uow.accesos.por_id(conjunto_id, registro_acceso_id)
    if registro is None or registro.tipo != TipoAcceso.VISITANTE:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El ingreso del visitante no existe")
    if registro.hora_salida is not None:
        raise Conflicto("VISITANTE_SALIO", "El visitante ya registró su salida")
    if await uow.ocupaciones.abierta_de_acceso(conjunto_id, registro.id) is not None:
        raise Conflicto("VISITANTE_CON_CELDA", "El visitante ya tiene una celda; reasígnala")
    placa_final = normalizar_placa(placa) if placa else registro.placa
    if placa_final is None:
        raise DatosInvalidos("PLACA_REQUERIDA", "Indica la placa del vehículo")
    ahora = reloj.ahora()
    celda = await _celda(uow, conjunto_id, parqueadero_id, bloquear=True)
    situacion = await _exigir_libre_para_visitante(uow, configuracion, celda, tipo_vehiculo, ahora)
    fin_autorizacion = None
    if registro.autorizacion_id is not None:
        visita = await uow.visitas.por_id(conjunto_id, registro.autorizacion_id)
        fin_autorizacion = _fin_autorizacion(visita)
    prestamo = situacion.prestamo
    ocupacion = await uow.ocupaciones.crear(
        NuevaOcupacion(
            conjunto_id=conjunto_id,
            parqueadero_id=celda.id,
            tipo=TipoOcupacion.VISITANTE,
            unidad_id=registro.unidad_id,
            registro_acceso_id=registro.id,
            vehiculo_id=None,
            placa=placa_final,
            tipo_vehiculo=tipo_vehiculo,
            inicio=ahora,
            fin_previsto=fin_previsto_visitante(
                ahora,
                configuracion.horas_max_visitante,
                fin_autorizacion,
                prestamo.hasta if prestamo is not None and prestamo.vigente(ahora) else None,
                situacion.proxima_reserva_externa(ahora),
            ),
            registrada_por_id=contexto.usuario.id,
        )
    )
    await notificaciones.notificar(
        uow,
        conjunto_id,
        await residentes_que_habitan(uow, conjunto_id, registro.unidad_id),
        AvisoInmediato(
            tipo="VISITANTE_PARQUEADO",
            titulo=f"Tu visitante quedó en la celda {celda.codigo}",
            cuerpo=f"Vehículo {placa_final}. Puede quedarse hasta las "
            f"{ocupacion.fin_previsto:%H:%M}."
            if ocupacion.fin_previsto
            else "",
            ruta="/parqueadero",
            etiqueta=f"ocupacion-{ocupacion.id}",
        ),
    )
    unidades = {registro.unidad_id}
    if situacion.asignacion is not None:
        unidades.add(situacion.asignacion.unidad_id)
    await publicar(uow, conjunto_id, EVENTO_CELDAS, unidades)
    return ocupacion


async def _ocupacion_abierta(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ocupacion_id: UUID
) -> Ocupacion:
    ocupacion = await uow.ocupaciones.por_id(conjunto_id, ocupacion_id, bloquear=True)
    if ocupacion is None or ocupacion.fin is not None:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La celda no tiene ese vehículo")
    return ocupacion


async def celda_liberada(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    celda: Parqueadero,
    ahora: datetime,
) -> None:
    """Si el residente de la celda viene en camino, se le confirma que ya está libre."""
    aviso = await uow.ocupaciones.aviso_vigente(contexto.conjunto_id, celda.id, ahora)
    if aviso is None or aviso.estado != EstadoAvisoLlegada.ACTIVO:
        return
    await uow.ocupaciones.cambiar_estado_aviso(
        contexto.conjunto_id,
        aviso.id,
        EstadoAvisoLlegada.CELDA_LIBERADA,
        contexto.usuario.id,
        ahora,
    )
    if aviso.celda_ocupada:
        await notificaciones.notificar(
            uow,
            contexto.conjunto_id,
            await residentes_que_habitan(uow, contexto.conjunto_id, aviso.unidad_id),
            AvisoInmediato(
                tipo="PARQUEADERO_LIBERADO",
                titulo="Tu parqueadero está libre",
                cuerpo=f"La celda {celda.codigo} ya está disponible para ti.",
                ruta="/parqueadero",
                etiqueta=f"aviso-llegada-{aviso.id}",
            ),
        )


async def reasignar_visitante(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    ocupacion_id: UUID,
    parqueadero_id: UUID,
) -> Ocupacion:
    exigir_roles(contexto, Rol.GUARD)
    conjunto_id = contexto.conjunto_id
    configuracion = await configuracion_habilitada(uow, conjunto_id)
    ocupacion = await _ocupacion_abierta(uow, conjunto_id, ocupacion_id)
    if ocupacion.tipo != TipoOcupacion.VISITANTE:
        raise Conflicto("NO_ES_VISITANTE", "Solo se reasignan vehículos de visitantes")
    if ocupacion.parqueadero_id == parqueadero_id:
        raise Conflicto("MISMA_CELDA", "El vehículo ya está en esa celda")
    # Solo bloquea la reasignación un cobro liquidado con el vehículo en la salida; el que
    # pagó el anfitrión desde su app no, porque el visitante sigue adentro.
    cobro = await uow.cobros.por_ocupacion(conjunto_id, ocupacion.id)
    if cobro is not None and cobro.en_salida:
        raise Conflicto("SALIDA_EN_CURSO", "El visitante ya está en proceso de salida")
    ahora = reloj.ahora()
    anterior = await _celda(uow, conjunto_id, ocupacion.parqueadero_id)
    nueva = await _celda(uow, conjunto_id, parqueadero_id, bloquear=True)
    situacion = await _exigir_libre_para_visitante(
        uow, configuracion, nueva, ocupacion.tipo_vehiculo, ahora
    )
    registro = (
        await uow.accesos.por_id(conjunto_id, ocupacion.registro_acceso_id)
        if ocupacion.registro_acceso_id
        else None
    )
    fin_autorizacion = None
    if registro is not None and registro.autorizacion_id is not None:
        visita = await uow.visitas.por_id(conjunto_id, registro.autorizacion_id)
        fin_autorizacion = _fin_autorizacion(visita)
    prestamo = situacion.prestamo
    await uow.ocupaciones.mover(
        conjunto_id,
        ocupacion.id,
        nueva.id,
        fin_previsto_visitante(
            ocupacion.inicio,
            configuracion.horas_max_visitante,
            fin_autorizacion,
            prestamo.hasta if prestamo is not None and prestamo.vigente(ahora) else None,
            situacion.proxima_reserva_externa(ahora),
        ),
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="REASIGNAR_VISITANTE",
            entidad="ocupacion_parqueadero",
            entidad_id=str(ocupacion.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"desde": anterior.codigo, "hacia": nueva.codigo},
        )
    )
    await celda_liberada(uow, notificaciones, contexto, anterior, ahora)
    await notificaciones.notificar(
        uow,
        conjunto_id,
        await residentes_que_habitan(uow, conjunto_id, ocupacion.unidad_id),
        AvisoInmediato(
            tipo="VISITANTE_REASIGNADO",
            titulo=f"Tu visitante ahora está en la celda {nueva.codigo}",
            cuerpo=f"Portería movió el vehículo {ocupacion.placa or ''} desde la celda "
            f"{anterior.codigo}.",
            ruta="/parqueadero",
            etiqueta=f"ocupacion-{ocupacion.id}",
        ),
    )
    unidades = {ocupacion.unidad_id}
    for celda_id in (anterior.id, nueva.id):
        asignacion = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda_id)
        if asignacion is not None:
            unidades.add(asignacion.unidad_id)
    await publicar(uow, conjunto_id, EVENTO_CELDAS, unidades)
    actualizada = await uow.ocupaciones.por_id(conjunto_id, ocupacion.id)
    if actualizada is None:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La ocupación no existe")
    return actualizada


# -- vehículos de residentes -------------------------------------------------------------


async def _vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID | None, placa: str | None
) -> Vehiculo:
    conjunto_id = contexto.conjunto_id
    if vehiculo_id is not None:
        vehiculo = await uow.vehiculos.por_id(conjunto_id, vehiculo_id)
    elif placa:
        vehiculo = await uow.vehiculos.por_placa(conjunto_id, normalizar_placa(placa))
    else:
        raise DatosInvalidos("VEHICULO_REQUERIDO", "Indica el vehículo o su placa")
    if vehiculo is None:
        raise NoEncontrado("VEHICULO_NO_ENCONTRADO", "El vehículo no está registrado")
    if not contexto.tiene_rol(Rol.GUARD):
        _exigir_habitante(contexto, vehiculo.unidad_id)
    return vehiculo


def _celda_para_vehiculo(
    vehiculo: Vehiculo, asignaciones: Sequence[Asignacion], celdas: dict[UUID, Parqueadero]
) -> Asignacion | None:
    """La celda asignada al vehículo; si no tiene una propia, una de su unidad y su tipo."""
    propias = [a for a in asignaciones if a.vehiculo_id == vehiculo.id]
    if propias:
        return propias[0]
    return next(
        (
            a
            for a in asignaciones
            if a.vehiculo_id is None
            and a.parqueadero_id in celdas
            and celdas[a.parqueadero_id].tipo_vehiculo == vehiculo.tipo
        ),
        None,
    )


async def registrar_entrada_residente(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    vehiculo_id: UUID | None,
    placa: str | None,
) -> Ocupacion:
    """El guarda marca la entrada por placa, o el residente pulsa «Llegué»."""
    exigir_roles(contexto, Rol.GUARD, Rol.RESIDENT)
    conjunto_id = contexto.conjunto_id
    await configuracion_habilitada(uow, conjunto_id)
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id, placa)
    if await uow.ocupaciones.abierta_de_vehiculo(conjunto_id, vehiculo.id) is not None:
        raise Conflicto("VEHICULO_ADENTRO", "El vehículo ya está registrado adentro")
    asignaciones = await uow.parqueaderos.asignaciones_de_unidades(
        conjunto_id, [vehiculo.unidad_id]
    )
    celdas = {c.id: c for c in await uow.parqueaderos.listar(conjunto_id)}
    asignacion = _celda_para_vehiculo(vehiculo, asignaciones, celdas)
    if asignacion is None:
        raise Conflicto("SIN_CELDA_ASIGNADA", "La unidad no tiene una celda para este vehículo")
    celda = await _celda(uow, conjunto_id, asignacion.parqueadero_id, bloquear=True)
    ocupada = await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id)
    if ocupada is not None:
        raise Conflicto(
            "CELDA_OCUPADA",
            f"La celda {celda.codigo} está ocupada por {ocupada.placa or 'otro vehículo'}; "
            "reasigna al visitante primero",
        )
    ahora = reloj.ahora()
    ocupacion = await uow.ocupaciones.crear(
        NuevaOcupacion(
            conjunto_id=conjunto_id,
            parqueadero_id=celda.id,
            tipo=TipoOcupacion.RESIDENTE,
            unidad_id=vehiculo.unidad_id,
            registro_acceso_id=None,
            vehiculo_id=vehiculo.id,
            placa=vehiculo.placa,
            tipo_vehiculo=vehiculo.tipo,
            inicio=ahora,
            fin_previsto=None,
            registrada_por_id=contexto.usuario.id,
        )
    )
    aviso = await uow.ocupaciones.aviso_vigente(conjunto_id, celda.id, ahora)
    if aviso is not None:
        await uow.ocupaciones.cambiar_estado_aviso(
            conjunto_id, aviso.id, EstadoAvisoLlegada.CUMPLIDO, contexto.usuario.id, ahora
        )
    prestamo = await uow.ocupaciones.prestamo_activo(conjunto_id, celda.id)
    if prestamo is not None:
        await uow.ocupaciones.terminar_prestamo(
            conjunto_id, prestamo.id, EstadoPrestamo.FINALIZADA, ahora
        )
    await publicar(uow, conjunto_id, EVENTO_CELDAS, {vehiculo.unidad_id})
    return ocupacion


async def registrar_salida_residente(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    vehiculo_id: UUID | None,
    placa: str | None,
) -> Ocupacion:
    """El guarda marca la salida por placa, o el residente pulsa «Salí»."""
    exigir_roles(contexto, Rol.GUARD, Rol.RESIDENT)
    conjunto_id = contexto.conjunto_id
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id, placa)
    ocupacion = await uow.ocupaciones.abierta_de_vehiculo(conjunto_id, vehiculo.id)
    if ocupacion is None:
        raise Conflicto("VEHICULO_AFUERA", "El vehículo no está registrado adentro")
    await uow.ocupaciones.cerrar(conjunto_id, ocupacion.id, reloj.ahora(), contexto.usuario.id)
    await publicar(uow, conjunto_id, EVENTO_CELDAS, {vehiculo.unidad_id})
    cerrada = await uow.ocupaciones.por_id(conjunto_id, ocupacion.id)
    if cerrada is None:
        raise NoEncontrado("OCUPACION_NO_ENCONTRADA", "La ocupación no existe")
    return cerrada


# -- residente: mi parqueadero -----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MiCelda:
    situacion: SituacionCelda
    estado: EstadoCelda
    # Placa del vehículo que ocupa la celda: la del propio vehículo o la del visitante.
    placa_ocupante: str | None


@dataclass(frozen=True, slots=True)
class MiVisitante:
    ocupacion: Ocupacion
    celda: Parqueadero
    en_curso: ValorEnCurso | None


@dataclass(frozen=True, slots=True)
class MiParqueadero:
    configuracion: ConfiguracionParqueaderos
    celdas: list[MiCelda]
    visitantes: list[MiVisitante]
    vehiculos: list[Vehiculo]
    ocupaciones_propias: list[Ocupacion]


async def mi_parqueadero(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto
) -> MiParqueadero:
    exigir_roles(contexto, Rol.RESIDENT)
    conjunto_id = contexto.conjunto_id
    configuracion = await configuracion_habilitada(uow, conjunto_id)
    unidades = unidades_habitadas(contexto)
    ahora = reloj.ahora()
    asignaciones = await uow.parqueaderos.asignaciones_de_unidades(conjunto_id, unidades)
    celdas = {c.id: c for c in await uow.parqueaderos.listar(conjunto_id)}
    mias: list[MiCelda] = []
    for asignacion in asignaciones:
        celda = celdas.get(asignacion.parqueadero_id)
        if celda is None:
            continue
        situacion = await _situacion(uow, celda, ahora)
        ocupante = situacion.ocupacion
        mias.append(
            MiCelda(
                situacion=situacion,
                estado=estado_celda(situacion, configuracion, ahora),
                placa_ocupante=ocupante.placa if ocupante else None,
            )
        )
    tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(conjunto_id, ahora)
    visitantes = [
        MiVisitante(
            ocupacion=o,
            celda=celdas[o.parqueadero_id],
            en_curso=valor_en_curso(o, configuracion, tarifas, ahora),
        )
        for o in await uow.ocupaciones.de_visitantes_de_unidades(conjunto_id, unidades)
        if o.parqueadero_id in celdas
    ]
    vehiculos = [v for u in unidades for v in await uow.vehiculos.listar(conjunto_id, u)]
    propias = [
        o
        for v in vehiculos
        if (o := await uow.ocupaciones.abierta_de_vehiculo(conjunto_id, v.id)) is not None
    ]
    return MiParqueadero(
        configuracion=configuracion,
        celdas=mias,
        visitantes=visitantes,
        vehiculos=vehiculos,
        ocupaciones_propias=propias,
    )


async def _celda_propia(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, parqueadero_id: UUID
) -> tuple[Parqueadero, Asignacion]:
    celda = await _celda(uow, contexto.conjunto_id, parqueadero_id, bloquear=True)
    asignacion = await uow.parqueaderos.asignacion_vigente(contexto.conjunto_id, celda.id)
    if asignacion is None:
        raise NoEncontrado("PARQUEADERO_NO_ENCONTRADO", "La celda no existe")
    _exigir_habitante(contexto, asignacion.unidad_id)
    return celda, asignacion


async def prestar_celda(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    parqueadero_id: UUID,
    hasta: datetime,
) -> Prestamo:
    """«Mi celda está libre hasta las hh:mm»: portería puede asignarla a visitantes."""
    exigir_roles(contexto, Rol.RESIDENT)
    configuracion = await configuracion_habilitada(uow, contexto.conjunto_id)
    if not configuracion.permite_prestamo:
        raise Conflicto("PRESTAMO_NO_PERMITIDO", "El conjunto no permite prestar las celdas")
    celda, asignacion = await _celda_propia(uow, contexto, parqueadero_id)
    ahora = reloj.ahora()
    if hasta <= ahora:
        raise DatosInvalidos("HORA_INVALIDA", "La hora de fin debe ser posterior a ahora")
    if hasta > ahora + timedelta(hours=_MAX_HORAS_PRESTAMO):
        raise DatosInvalidos(
            "HORA_INVALIDA", f"Puedes prestar la celda máximo {_MAX_HORAS_PRESTAMO} horas"
        )
    if celda.fuera_de_servicio:
        raise Conflicto("CELDA_FUERA_DE_SERVICIO", "La celda está fuera de servicio")
    ocupacion = await uow.ocupaciones.abierta_de_celda(contexto.conjunto_id, celda.id)
    if ocupacion is not None and ocupacion.tipo == TipoOcupacion.RESIDENTE:
        raise Conflicto("CELDA_OCUPADA", "Tu vehículo está en la celda; registra tu salida")
    if await uow.ocupaciones.prestamo_activo(contexto.conjunto_id, celda.id) is not None:
        raise Conflicto("PRESTAMO_ACTIVO", "La celda ya está ofrecida; cancela el préstamo actual")
    aviso = await uow.ocupaciones.aviso_vigente(contexto.conjunto_id, celda.id, ahora)
    if aviso is not None:
        await uow.ocupaciones.cambiar_estado_aviso(
            contexto.conjunto_id, aviso.id, EstadoAvisoLlegada.CANCELADO, None, ahora
        )
    prestamo = await uow.ocupaciones.prestar(
        contexto.conjunto_id, celda.id, asignacion.unidad_id, contexto.usuario.id, ahora, hasta
    )
    await publicar(uow, contexto.conjunto_id, EVENTO_CELDAS, {asignacion.unidad_id})
    return prestamo


async def cancelar_prestamo(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, parqueadero_id: UUID
) -> None:
    exigir_roles(contexto, Rol.RESIDENT)
    _, asignacion = await _celda_propia(uow, contexto, parqueadero_id)
    prestamo = await uow.ocupaciones.prestamo_activo(contexto.conjunto_id, parqueadero_id)
    if prestamo is None:
        raise NoEncontrado("PRESTAMO_NO_ENCONTRADO", "La celda no está ofrecida")
    await uow.ocupaciones.terminar_prestamo(
        contexto.conjunto_id, prestamo.id, EstadoPrestamo.CANCELADA, reloj.ahora()
    )
    await publicar(uow, contexto.conjunto_id, EVENTO_CELDAS, {asignacion.unidad_id})


async def voy_llegando(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    parqueadero_id: UUID,
    minutos: int | None,
) -> AvisoLlegada:
    exigir_roles(contexto, Rol.RESIDENT)
    conjunto_id = contexto.conjunto_id
    configuracion = await configuracion_habilitada(uow, conjunto_id)
    celda, asignacion = await _celda_propia(uow, contexto, parqueadero_id)
    if minutos is not None and not 0 <= minutos <= _MAX_MINUTOS_LLEGADA:
        raise DatosInvalidos(
            "MINUTOS_INVALIDOS", f"Indica entre 0 y {_MAX_MINUTOS_LLEGADA} minutos"
        )
    ahora = reloj.ahora()
    if celda.fuera_de_servicio:
        raise Conflicto("CELDA_FUERA_DE_SERVICIO", "La celda está fuera de servicio")
    if await uow.ocupaciones.aviso_vigente(conjunto_id, celda.id, ahora) is not None:
        raise Conflicto("AVISO_VIGENTE", "Ya avisaste que vienes llegando")
    ocupacion = await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id)
    if ocupacion is not None and ocupacion.tipo == TipoOcupacion.RESIDENTE:
        raise Conflicto("CELDA_OCUPADA", "Hay un vehículo de tu unidad en la celda")
    prestamo = await uow.ocupaciones.prestamo_activo(conjunto_id, celda.id)
    if prestamo is not None:
        await uow.ocupaciones.terminar_prestamo(
            conjunto_id, prestamo.id, EstadoPrestamo.FINALIZADA, ahora
        )
    ocupada_por_visitante = ocupacion is not None
    aviso = await uow.ocupaciones.crear_aviso(
        conjunto_id,
        celda.id,
        asignacion.unidad_id,
        contexto.usuario.id,
        ahora + timedelta(minutes=minutos or 0),
        ahora + timedelta(minutes=configuracion.minutos_vigencia_aviso_llegada),
        ocupada_por_visitante,
        ahora,
    )
    if ocupacion is not None:
        # Alerta prioritaria en portería y aviso al anfitrión del visitante.
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await _guardas(uow, conjunto_id),
            AvisoInmediato(
                tipo="RESIDENTE_EN_CAMINO",
                titulo=f"Libera la celda {celda.codigo}",
                cuerpo=f"El residente de {asignacion.unidad_etiqueta} viene llegando. "
                f"Ocupada por {ocupacion.placa or 'un visitante'} (visita a "
                f"{ocupacion.unidad_etiqueta}).",
                ruta="/porteria/parqueaderos",
                etiqueta=f"aviso-llegada-{aviso.id}",
                respaldo_correo=False,
            ),
        )
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await residentes_que_habitan(uow, conjunto_id, ocupacion.unidad_id),
            AvisoInmediato(
                tipo="MOVER_VEHICULO_VISITANTE",
                titulo="Tu visitante debe mover su vehículo",
                cuerpo=f"El residente de la celda {celda.codigo} viene llegando. Portería "
                "le indicará a tu visitante dónde moverse.",
                ruta="/parqueadero",
                etiqueta=f"ocupacion-{ocupacion.id}",
            ),
        )
    unidades = {asignacion.unidad_id}
    if ocupacion is not None:
        unidades.add(ocupacion.unidad_id)
    await publicar(
        uow,
        conjunto_id,
        EVENTO_AVISO_LLEGADA if ocupada_por_visitante else EVENTO_CELDAS,
        unidades,
        {"parqueaderoId": str(celda.id), "codigo": celda.codigo},
    )
    return aviso


async def cancelar_aviso(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, parqueadero_id: UUID
) -> None:
    exigir_roles(contexto, Rol.RESIDENT)
    _, asignacion = await _celda_propia(uow, contexto, parqueadero_id)
    ahora = reloj.ahora()
    aviso = await uow.ocupaciones.aviso_vigente(contexto.conjunto_id, parqueadero_id, ahora)
    if aviso is None:
        raise NoEncontrado("AVISO_NO_ENCONTRADO", "No tienes un aviso de llegada vigente")
    await uow.ocupaciones.cambiar_estado_aviso(
        contexto.conjunto_id, aviso.id, EstadoAvisoLlegada.CANCELADO, None, ahora
    )
    await publicar(uow, contexto.conjunto_id, EVENTO_CELDAS, {asignacion.unidad_id})


# -- administración: servicio, asignaciones y sorteo --------------------------------------


async def cambiar_servicio(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    parqueadero_id: UUID,
    fuera: bool,
    motivo: str | None,
) -> None:
    exigir_roles(contexto, Rol.ADMIN)
    celda = await _celda(uow, contexto.conjunto_id, parqueadero_id, bloquear=True)
    motivo = (motivo or "").strip() or None
    if fuera and motivo is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica por qué la celda queda fuera de servicio")
    if fuera and await uow.ocupaciones.abierta_de_celda(contexto.conjunto_id, celda.id):
        raise Conflicto("CELDA_OCUPADA", "La celda está ocupada; libérala primero")
    await uow.parqueaderos.cambiar_servicio(contexto.conjunto_id, celda.id, fuera, motivo)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CELDA_FUERA_DE_SERVICIO" if fuera else "CELDA_EN_SERVICIO",
            entidad="parqueadero",
            entidad_id=str(celda.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"codigo": celda.codigo, "motivo": motivo},
        )
    )
    await publicar(uow, contexto.conjunto_id, EVENTO_CELDAS)


async def asignaciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> tuple[list[Parqueadero], dict[UUID, Asignacion]]:
    exigir_roles(contexto, *ROLES_CONTROL)
    celdas = list(await uow.parqueaderos.listar(contexto.conjunto_id))
    vigentes = {
        a.parqueadero_id: a
        for a in await uow.parqueaderos.asignaciones_vigentes(contexto.conjunto_id)
    }
    return celdas, vigentes


async def asignar_celda(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    parqueadero_id: UUID,
    unidad_id: UUID,
    origen: OrigenAsignacion,
    vehiculo_id: UUID | None,
) -> Asignacion:
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    await configuracion_habilitada(uow, conjunto_id)
    celda = await _celda(uow, conjunto_id, parqueadero_id, bloquear=True)
    if celda.categoria not in CATEGORIAS_ASIGNABLES:
        raise Conflicto("CELDA_NO_ASIGNABLE", "Las celdas de visitantes no se asignan a viviendas")
    if origen == OrigenAsignacion.SORTEO:
        raise DatosInvalidos("ORIGEN_INVALIDO", "Las asignaciones por sorteo las hace el sorteo")
    if origen == OrigenAsignacion.PROPIEDAD and celda.categoria != CategoriaParqueadero.PRIVADO:
        raise DatosInvalidos("ORIGEN_INVALIDO", "Solo una celda privada se asigna por propiedad")
    unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
    if unidad is None or not unidad.activa or unidad.tipo == TipoUnidad.PARQUEADERO:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La vivienda no existe")
    if vehiculo_id is not None:
        vehiculo = await uow.vehiculos.por_id(conjunto_id, vehiculo_id)
        if vehiculo is None or vehiculo.unidad_id != unidad_id:
            raise NoEncontrado("VEHICULO_NO_ENCONTRADO", "El vehículo no es de esa vivienda")
        if vehiculo.tipo != celda.tipo_vehiculo:
            raise Conflicto("TIPO_VEHICULO", "La celda no corresponde al tipo de vehículo")
    ahora = reloj.ahora()
    actual = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id)
    if actual is not None:
        if await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id):
            raise Conflicto("CELDA_OCUPADA", "La celda está ocupada; libérala primero")
        await uow.parqueaderos.terminar_asignacion(conjunto_id, actual.id, ahora)
    asignacion = await uow.parqueaderos.asignar(
        NuevaAsignacion(
            conjunto_id=conjunto_id,
            parqueadero_id=celda.id,
            unidad_id=unidad_id,
            vehiculo_id=vehiculo_id,
            origen=origen,
            sorteo_id=None,
            fecha_inicio=ahora,
            vigente_hasta=None,
            creada_por_id=contexto.usuario.id,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ASIGNAR_PARQUEADERO",
            entidad="parqueadero",
            entidad_id=str(celda.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "codigo": celda.codigo,
                "unidadId": str(unidad_id),
                "origen": origen.value,
                "anterior": str(actual.unidad_id) if actual else None,
            },
        )
    )
    await notificaciones.notificar(
        uow,
        conjunto_id,
        await residentes_que_habitan(uow, conjunto_id, unidad_id),
        AvisoInmediato(
            tipo="PARQUEADERO_ASIGNADO",
            titulo=f"Se asignó la celda {celda.codigo} a tu vivienda",
            cuerpo=f"Zona {celda.datos.zona}.",
            ruta="/parqueadero",
            etiqueta=f"asignacion-{asignacion.id}",
        ),
    )
    afectadas = {unidad_id} | ({actual.unidad_id} if actual else set())
    await publicar(uow, conjunto_id, EVENTO_CELDAS, afectadas)
    return asignacion


async def liberar_celda(
    uow: UnidadDeTrabajo, reloj: Reloj, contexto: ContextoConjunto, parqueadero_id: UUID
) -> None:
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    celda = await _celda(uow, conjunto_id, parqueadero_id, bloquear=True)
    actual = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id)
    if actual is None:
        raise NoEncontrado("ASIGNACION_NO_ENCONTRADA", "La celda no está asignada")
    if await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id):
        raise Conflicto("CELDA_OCUPADA", "La celda está ocupada; libérala primero")
    ahora = reloj.ahora()
    await _terminar_asignacion(uow, conjunto_id, actual, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="LIBERAR_PARQUEADERO",
            entidad="parqueadero",
            entidad_id=str(celda.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"codigo": celda.codigo, "unidadId": str(actual.unidad_id)},
        )
    )
    await publicar(uow, conjunto_id, EVENTO_CELDAS, {actual.unidad_id})


async def _terminar_asignacion(
    uow: UnidadDeTrabajo, conjunto_id: UUID, asignacion: Asignacion, cuando: datetime
) -> None:
    """Cierra la asignación con su préstamo y su aviso de llegada vigentes."""
    await uow.parqueaderos.terminar_asignacion(conjunto_id, asignacion.id, cuando)
    prestamo = await uow.ocupaciones.prestamo_activo(conjunto_id, asignacion.parqueadero_id)
    if prestamo is not None:
        await uow.ocupaciones.terminar_prestamo(
            conjunto_id, prestamo.id, EstadoPrestamo.CANCELADA, cuando
        )
    aviso = await uow.ocupaciones.aviso_vigente(conjunto_id, asignacion.parqueadero_id, cuando)
    if aviso is not None:
        await uow.ocupaciones.cambiar_estado_aviso(
            conjunto_id, aviso.id, EstadoAvisoLlegada.CANCELADO, None, cuando
        )


async def liberar_celdas_de_vehiculos_retirados(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    vehiculo_ids: Sequence[UUID],
    motivo: str,
    ahora: datetime,
) -> list[UUID]:
    """Cierra las asignaciones vigentes (por sorteo o de la administración) de vehículos que
    se dieron de baja: la celda queda libre para reasignarla. La asignación cerrada sigue en
    el historial. Una celda privada asignada por propiedad es de la unidad: no se libera.
    Devuelve los ids de las celdas liberadas."""
    if not vehiculo_ids:
        return []
    liberadas: list[UUID] = []
    unidades: set[UUID] = set()
    for asignacion in await uow.parqueaderos.asignaciones_de_vehiculos(conjunto_id, vehiculo_ids):
        if asignacion.origen == OrigenAsignacion.PROPIEDAD:
            continue
        await _terminar_asignacion(uow, conjunto_id, asignacion, ahora)
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="LIBERAR_PARQUEADERO",
                entidad="parqueadero",
                entidad_id=str(asignacion.parqueadero_id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={
                    "unidadId": str(asignacion.unidad_id),
                    "vehiculoId": str(asignacion.vehiculo_id),
                    "origen": asignacion.origen.value,
                    "motivo": motivo,
                },
            )
        )
        liberadas.append(asignacion.parqueadero_id)
        unidades.add(asignacion.unidad_id)
    if liberadas:
        await publicar(uow, conjunto_id, EVENTO_CELDAS, unidades)
    return liberadas


async def _celdas_para_sorteo(
    uow: UnidadDeTrabajo, conjunto_id: UUID, celda_ids: Sequence[UUID]
) -> list[Parqueadero]:
    celdas: list[Parqueadero] = []
    # Las celdas se bloquean siempre en el mismo orden: dos sorteos simultáneos (un doble
    # clic) no se cruzan; el segundo espera al primero y lo rechaza la regla del sorteo vigente.
    for celda_id in sorted(celda_ids, key=str):
        celda = await _celda(uow, conjunto_id, celda_id, bloquear=True)
        if celda.categoria != CategoriaParqueadero.COMUNAL:
            raise Conflicto("CELDA_NO_COMUNAL", f"La celda {celda.codigo} no es comunal")
        if await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id):
            raise Conflicto("CELDA_OCUPADA", f"La celda {celda.codigo} está ocupada")
        vigente = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id)
        if vigente is not None and vigente.origen == OrigenAsignacion.SORTEO:
            # Un sorteo no se repite hasta obtener el resultado deseado: para volver a sortear
            # la celda hay que anular antes el sorteo vigente, con motivo (queda auditado).
            raise Conflicto(
                "SORTEO_VIGENTE",
                f"La celda {celda.codigo} tiene una asignación vigente de otro sorteo: "
                "anúlalo antes de sortearla de nuevo",
            )
        celdas.append(celda)
    return celdas


async def _validar_viviendas(
    uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_ids: Sequence[UUID]
) -> None:
    for unidad_id in unidad_ids:
        unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
        if unidad is None or not unidad.activa or unidad.tipo == TipoUnidad.PARQUEADERO:
            raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "Una de las unidades no existe")


async def _validar_vehiculos(
    uow: UnidadDeTrabajo, conjunto_id: UUID, vehiculos: Sequence[VehiculoSorteo] | None
) -> None:
    """Un vehículo dado de baja después de publicar el compromiso (su dueño se fue de la
    unidad) no puede ganar una celda."""
    for vehiculo in vehiculos or ():
        if await uow.vehiculos.por_id(conjunto_id, vehiculo.vehiculo_id) is None:
            raise NoEncontrado(
                "VEHICULO_NO_ENCONTRADO", "Uno de los vehículos inscritos se dio de baja"
            )


async def inscritos(uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date) -> list[Inscrito]:
    """Vehículos inscritos al sorteo y, para cada uno, si entra o por qué queda fuera."""
    exigir_roles(contexto, Rol.ADMIN)
    configuracion = await configuracion_habilitada(uow, contexto.conjunto_id)
    return await inscritos_sorteo(uow, contexto.conjunto_id, configuracion, hoy)


_NOMBRE_TIPO_VEHICULO = {
    TipoVehiculo.CARRO: "Carro",
    TipoVehiculo.MOTO: "Moto",
    TipoVehiculo.BICICLETA: "Bicicleta",
}


def _lista_compromiso(compromiso: CompromisoSorteo) -> str:
    if compromiso.vehiculos is None or compromiso.tipos_celdas is None:
        return lista_parqueaderos(compromiso.participantes, compromiso.celdas)
    return lista_parqueaderos_vehiculos(
        ((v.vehiculo_id, v.unidad_id, v.tipo) for v in compromiso.vehiculos),
        compromiso.celdas,
        compromiso.tipos_celdas,
    )


def _resultado(
    semilla: str,
    participantes: Sequence[UUID],
    celdas: Sequence[UUID],
    vehiculos: Sequence[VehiculoSorteo] | None,
    tipos_celdas: Sequence[TipoVehiculo] | None,
) -> list[tuple[UUID, UUID]]:
    """El sorteo por vivienda o por vehículo, según cómo se publicó."""
    if vehiculos is None or tipos_celdas is None:
        return sortear(semilla, participantes, celdas)
    return sortear_por_tipo(semilla, vehiculos, celdas, tipos_celdas)


async def publicar_compromiso_sorteo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    celda_ids: Sequence[UUID],
    vigencia_hasta: date,
    hoy: date,
) -> CompromisoSorteo:
    """Publica el compromiso previo del sorteo: el hash de una semilla secreta y de la lista
    canónica de vehículos y celdas. La administración elige las celdas; los vehículos los pone
    el sistema (los inscritos que cumplen las reglas, README 6.33), del mismo tipo que alguna
    celda. La lista ya no cambia: para cambiarla se anula el compromiso y se publica otro."""
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    configuracion = await configuracion_habilitada(uow, conjunto_id)
    if vigencia_hasta <= hoy:
        raise DatosInvalidos("VIGENCIA_INVALIDA", "La vigencia debe terminar después de hoy")
    if not celda_ids:
        raise DatosInvalidos("SORTEO_VACIO", "Elige las celdas que se sortean")
    if len(set(celda_ids)) != len(celda_ids):
        raise DatosInvalidos("SORTEO_REPETIDO", "Hay celdas repetidas")
    celdas = await _celdas_para_sorteo(uow, conjunto_id, celda_ids)
    celdas.sort(key=lambda c: c.codigo)
    tipos_en_juego = {c.tipo_vehiculo for c in celdas}
    vehiculos = tuple(
        sorted(
            (
                i.para_sorteo()
                for i in await inscritos_sorteo(uow, conjunto_id, configuracion, hoy)
                if i.participa and i.vehiculo.tipo in tipos_en_juego
            ),
            key=lambda v: str(v.vehiculo_id),
        )
    )
    if not vehiculos:
        raise DatosInvalidos(
            "SIN_PARTICIPANTES",
            "Ningún vehículo inscrito cumple las reglas para esas celdas",
        )
    participantes = tuple(v.vehiculo_id for v in vehiculos)
    orden_celdas = tuple(c.id for c in celdas)
    tipos_celdas = tuple(c.tipo_vehiculo for c in celdas)
    semilla = secrets.token_hex(32)
    lista = lista_parqueaderos_vehiculos(
        ((v.vehiculo_id, v.unidad_id, v.tipo) for v in vehiculos), orden_celdas, tipos_celdas
    )
    compromiso = await uow.parqueaderos.publicar_compromiso(
        NuevoCompromisoSorteo(
            conjunto_id=conjunto_id,
            publicado_por_id=contexto.usuario.id,
            publicado_en=reloj.ahora(),
            vigencia_hasta=vigencia_hasta,
            hash=huella(semilla, lista),
            semilla=semilla,
            participantes=participantes,
            celdas=orden_celdas,
            lista_canonica=lista,
            algoritmo=ALGORITMO_SORTEO_VEHICULOS,
            vehiculos=vehiculos,
            tipos_celdas=tipos_celdas,
        )
    )
    if compromiso is None:
        raise Conflicto(
            "COMPROMISO_VIGENTE",
            "Ya hay un compromiso de sorteo publicado: para cambiar la lista de participantes "
            "anúlalo y publica uno nuevo",
        )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="COMPROMISO_SORTEO_PARQUEADEROS_PUBLICADO",
            entidad="compromiso_sorteo_parqueaderos",
            entidad_id=str(compromiso.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "hash": compromiso.hash,
                "listaCanonica": lista,
                "vigenciaHasta": vigencia_hasta.isoformat(),
                "excluirMorosos": configuracion.excluir_morosos_sorteo,
            },
        )
    )
    por_unidad: dict[UUID, int] = {}
    for v in vehiculos:
        por_unidad[v.unidad_id] = por_unidad.get(v.unidad_id, 0) + 1
    for unidad_id, cuantos in por_unidad.items():
        quienes = (
            "Tu vehículo participa"
            if cuantos == 1
            else f"{cuantos} vehículos de tu unidad participan"
        )
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await residentes_que_habitan(uow, conjunto_id, unidad_id),
            AvisoInmediato(
                tipo="SORTEO_PARQUEADEROS",
                titulo="Sorteo de parqueaderos anunciado",
                cuerpo=(
                    f"{quienes} "
                    f"en un sorteo de {len(orden_celdas)} celdas. Compromiso publicado "
                    f"(SHA-256): {compromiso.hash}. Con él podrás verificar el resultado."
                ),
                ruta="/parqueadero",
                etiqueta=f"compromiso-{compromiso.id}",
            ),
        )
    return compromiso


async def _compromiso_publicado(
    uow: UnidadDeTrabajo, conjunto_id: UUID, compromiso_id: UUID
) -> CompromisoSorteo:
    compromiso = await uow.parqueaderos.compromiso(conjunto_id, compromiso_id, bloquear=True)
    if compromiso is None:
        raise NoEncontrado("COMPROMISO_NO_ENCONTRADO", "El compromiso de sorteo no existe")
    if compromiso.estado == EstadoCompromisoSorteo.EJECUTADO:
        raise Conflicto("COMPROMISO_EJECUTADO", "El sorteo de este compromiso ya se realizó")
    if compromiso.estado == EstadoCompromisoSorteo.ANULADO:
        raise Conflicto("COMPROMISO_ANULADO", "El compromiso está anulado")
    return compromiso


async def ejecutar_compromiso_sorteo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    compromiso_id: UUID,
    hoy: date,
) -> Sorteo:
    """Realiza el sorteo comprometido: usa la semilla publicada en el hash, la revela y deja
    el resultado reproducible. Si algo de la lista ya no se puede sortear (una celda ocupada,
    una unidad retirada), no se sortea: se anula el compromiso y se publica otro."""
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    await configuracion_habilitada(uow, conjunto_id)
    compromiso = await _compromiso_publicado(uow, conjunto_id, compromiso_id)
    if not compromiso_integro(compromiso):
        raise Conflicto("COMPROMISO_ALTERADO", "El compromiso no coincide con su hash")
    if compromiso.vigencia_hasta <= hoy:
        raise Conflicto(
            "COMPROMISO_INVALIDO",
            "La vigencia del compromiso ya terminó: anúlalo y publica uno nuevo",
        )
    vehiculos = compromiso.vehiculos
    unidad_de = (
        {v.vehiculo_id: v.unidad_id for v in vehiculos}
        if vehiculos is not None
        else {u: u for u in compromiso.participantes}
    )
    try:
        celdas = await _celdas_para_sorteo(uow, conjunto_id, compromiso.celdas)
        await _validar_viviendas(uow, conjunto_id, sorted(set(unidad_de.values()), key=str))
        await _validar_vehiculos(uow, conjunto_id, vehiculos)
    except (Conflicto, NoEncontrado) as error:
        raise Conflicto(
            "COMPROMISO_INVALIDO", f"{error.mensaje}. Anula el compromiso y publica uno nuevo"
        ) from error
    semilla, participantes = compromiso.semilla, compromiso.participantes
    resultado = _resultado(
        semilla, participantes, compromiso.celdas, vehiculos, compromiso.tipos_celdas
    )
    ahora = reloj.ahora()
    sorteo = await uow.parqueaderos.registrar_sorteo(
        conjunto_id,
        contexto.usuario.id,
        ahora,
        compromiso.vigencia_hasta,
        compromiso.algoritmo,
        semilla,
        participantes,
        compromiso.celdas,
        resultado,
        vehiculos,
        compromiso.tipos_celdas,
    )
    if not await uow.parqueaderos.marcar_compromiso_ejecutado(
        conjunto_id, compromiso.id, sorteo.id, ahora
    ):
        raise Conflicto("COMPROMISO_EJECUTADO", "El sorteo de este compromiso ya se realizó")
    vigencia_hasta = compromiso.vigencia_hasta
    por_id = {c.id: c for c in celdas}
    for celda in celdas:
        actual = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id)
        if actual is not None:
            await _terminar_asignacion(uow, conjunto_id, actual, ahora)
    for ganador, celda_id in resultado:
        await uow.parqueaderos.asignar(
            NuevaAsignacion(
                conjunto_id=conjunto_id,
                parqueadero_id=celda_id,
                unidad_id=unidad_de[ganador],
                vehiculo_id=ganador if vehiculos is not None else None,
                origen=OrigenAsignacion.SORTEO,
                sorteo_id=sorteo.id,
                fecha_inicio=ahora,
                vigente_hasta=vigencia_hasta,
                creada_por_id=contexto.usuario.id,
            )
        )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="SORTEO_PARQUEADEROS",
            entidad="sorteo_parqueaderos",
            entidad_id=str(sorteo.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "algoritmo": compromiso.algoritmo,
                "compromisoId": str(compromiso.id),
                "hash": compromiso.hash,
                "semilla": semilla,
                "participantes": [str(u) for u in participantes],
                "celdas": [str(c) for c in compromiso.celdas],
                "resultado": [
                    {"participanteId": str(u), "parqueaderoId": str(p)} for u, p in resultado
                ],
                "vigenciaHasta": vigencia_hasta.isoformat(),
            },
        )
    )
    await _avisar_resultado(
        uow, notificaciones, conjunto_id, sorteo, unidad_de, resultado, por_id, vehiculos
    )
    await publicar(uow, conjunto_id, EVENTO_CELDAS, set(unidad_de.values()))
    return sorteo


async def _avisar_resultado(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    sorteo: Sorteo,
    unidad_de: dict[UUID, UUID],
    resultado: Sequence[tuple[UUID, UUID]],
    celdas: dict[UUID, Parqueadero],
    vehiculos: Sequence[VehiculoSorteo] | None,
) -> None:
    """Un aviso por unidad con lo que le correspondió (por vehículo, en los sorteos nuevos)."""
    ganadores = dict(resultado)
    lineas: dict[UUID, list[str]] = {}
    for participante, unidad_id in unidad_de.items():
        celda = celdas.get(ganadores[participante]) if participante in ganadores else None
        if vehiculos is None:
            texto = (
                f"A tu vivienda le correspondió la celda {celda.codigo} hasta el "
                f"{sorteo.vigencia_hasta:%d/%m/%Y}."
                if celda
                else "Esta vez no alcanzó una celda para tu vivienda."
            )
        else:
            vehiculo = await uow.vehiculos.por_id(conjunto_id, participante)
            nombre = f"tu vehículo {vehiculo.placa}" if vehiculo else "tu vehículo"
            texto = (
                f"A {nombre} le correspondió la celda {celda.codigo} hasta el "
                f"{sorteo.vigencia_hasta:%d/%m/%Y}."
                if celda
                else f"Esta vez no alcanzó una celda para {nombre}."
            )
        lineas.setdefault(unidad_id, []).append(texto)
    for unidad_id, textos in lineas.items():
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await residentes_que_habitan(uow, conjunto_id, unidad_id),
            AvisoInmediato(
                tipo="SORTEO_PARQUEADEROS",
                titulo="Resultado del sorteo de parqueaderos",
                cuerpo=" ".join(textos),
                ruta="/parqueadero",
                etiqueta=f"sorteo-{sorteo.id}",
            ),
        )


async def anular_compromiso_sorteo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    contexto: ContextoConjunto,
    compromiso_id: UUID,
    motivo: str,
) -> CompromisoSorteo:
    """Anula un compromiso publicado, con motivo: revela su semilla (para que se vea que no
    se descartó un resultado) y deja publicar otro con una lista distinta."""
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    motivo = motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la anulación")
    compromiso = await _compromiso_publicado(uow, conjunto_id, compromiso_id)
    if not await uow.parqueaderos.anular_compromiso(
        conjunto_id, compromiso.id, contexto.usuario.id, motivo, reloj.ahora()
    ):
        raise Conflicto("COMPROMISO_ANULADO", "El compromiso está anulado")
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ANULAR_COMPROMISO_SORTEO_PARQUEADEROS",
            entidad="compromiso_sorteo_parqueaderos",
            entidad_id=str(compromiso.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "antes": {"estado": str(compromiso.estado), "hash": compromiso.hash},
                "despues": {
                    "estado": str(EstadoCompromisoSorteo.ANULADO),
                    "motivo": motivo,
                    "semilla": compromiso.semilla,
                },
            },
        )
    )
    anulado = await uow.parqueaderos.compromiso(conjunto_id, compromiso.id)
    if anulado is None:
        raise NoEncontrado("COMPROMISO_NO_ENCONTRADO", "El compromiso de sorteo no existe")
    return anulado


def compromiso_integro(compromiso: CompromisoSorteo) -> bool:
    """La lista guardada es la de sus viviendas y celdas, y el hash es el de la semilla."""
    return compromiso.lista_canonica == _lista_compromiso(compromiso) and coincide(
        compromiso.hash, compromiso.semilla, compromiso.lista_canonica
    )


def hash_verificado(compromiso: CompromisoSorteo) -> bool | None:
    """Con la semilla revelada, si el hash coincide; None mientras la semilla sea secreta."""
    return None if compromiso.semilla_revelada is None else compromiso_integro(compromiso)


async def compromisos_sorteo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[CompromisoSorteo]:
    return await uow.parqueaderos.compromisos(contexto.conjunto_id)


async def anular_sorteo(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    sorteo_id: UUID,
    motivo: str,
) -> Sorteo:
    """Anula un sorteo con motivo: terminan sus asignaciones vigentes y las celdas quedan
    libres para sortearse otra vez. La anulación queda en la auditoría y en el sorteo."""
    exigir_roles(contexto, Rol.ADMIN)
    conjunto_id = contexto.conjunto_id
    motivo = motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la anulación")
    sorteo = await uow.parqueaderos.sorteo(conjunto_id, sorteo_id)
    if sorteo is None:
        raise NoEncontrado("SORTEO_NO_ENCONTRADO", "El sorteo no existe")
    if sorteo.anulado_en is not None:
        raise Conflicto("SORTEO_ANULADO", "El sorteo ya está anulado")
    vigentes: list[tuple[Parqueadero, Asignacion]] = []
    for celda_id in sorted(sorteo.celdas, key=str):
        celda = await uow.parqueaderos.por_id(conjunto_id, celda_id, bloquear=True)
        if celda is None:
            continue
        asignacion = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda.id)
        if asignacion is None or asignacion.sorteo_id != sorteo.id:
            continue
        if await uow.ocupaciones.abierta_de_celda(conjunto_id, celda.id):
            raise Conflicto("CELDA_OCUPADA", f"La celda {celda.codigo} está ocupada")
        vigentes.append((celda, asignacion))
    ahora = reloj.ahora()
    if not await uow.parqueaderos.anular_sorteo(
        conjunto_id, sorteo.id, contexto.usuario.id, motivo, ahora
    ):
        raise Conflicto("SORTEO_ANULADO", "El sorteo ya está anulado")
    for _, asignacion in vigentes:
        await _terminar_asignacion(uow, conjunto_id, asignacion, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ANULAR_SORTEO_PARQUEADEROS",
            entidad="sorteo_parqueaderos",
            entidad_id=str(sorteo.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={
                "motivo": motivo,
                "celdasLiberadas": [celda.codigo for celda, _ in vigentes],
            },
        )
    )
    for celda, asignacion in vigentes:
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await residentes_que_habitan(uow, conjunto_id, asignacion.unidad_id),
            AvisoInmediato(
                tipo="SORTEO_PARQUEADEROS",
                titulo="Se anuló el sorteo de parqueaderos",
                cuerpo=f"La administración anuló el sorteo: la celda {celda.codigo} ya no está "
                f"asignada a tu vivienda. Motivo: {motivo}",
                ruta="/parqueadero",
                etiqueta=f"sorteo-{sorteo.id}",
            ),
        )
    await publicar(uow, conjunto_id, EVENTO_CELDAS, {a.unidad_id for _, a in vigentes})
    anulado = await uow.parqueaderos.sorteo(conjunto_id, sorteo.id)
    if anulado is None:
        raise NoEncontrado("SORTEO_NO_ENCONTRADO", "El sorteo no existe")
    return anulado


@dataclass(frozen=True, slots=True)
class SorteoVerificado:
    sorteo: Sorteo
    reproducido: bool
    # Compromiso previo del sorteo (los anteriores a su implementación no lo tienen) y si su
    # hash coincide con la semilla y las listas del sorteo.
    compromiso: CompromisoSorteo | None
    hash_coincide: bool | None
    etiquetas_unidades: dict[UUID, str]
    codigos_celdas: dict[UUID, str]


async def ver_sorteo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, sorteo_id: UUID
) -> SorteoVerificado:
    """Cualquier miembro del conjunto puede ver el sorteo y comprobar que se reproduce."""
    sorteo = await uow.parqueaderos.sorteo(contexto.conjunto_id, sorteo_id)
    if sorteo is None:
        raise NoEncontrado("SORTEO_NO_ENCONTRADO", "El sorteo no existe")
    repetido = _resultado(
        sorteo.semilla, sorteo.participantes, sorteo.celdas, sorteo.vehiculos, sorteo.tipos_celdas
    )
    unidades = {
        u.id: f"{u.torre_bloque} {u.numero}".strip()
        for u in await uow.unidades.listar(contexto.conjunto_id)
    }
    todas = await uow.parqueaderos.listar(contexto.conjunto_id, solo_activos=False)
    celdas = {c.id: c.codigo for c in todas}
    compromiso = await uow.parqueaderos.compromiso_de_sorteo(contexto.conjunto_id, sorteo.id)
    hash_coincide = (
        None
        if compromiso is None
        else compromiso.semilla == sorteo.semilla
        and compromiso.participantes == sorteo.participantes
        and compromiso.celdas == sorteo.celdas
        and compromiso.vehiculos == sorteo.vehiculos
        and compromiso.tipos_celdas == sorteo.tipos_celdas
        and compromiso_integro(compromiso)
    )
    return SorteoVerificado(
        sorteo=sorteo,
        reproducido=tuple(repetido) == sorteo.resultado,
        compromiso=compromiso,
        hash_coincide=hash_coincide,
        etiquetas_unidades=(
            {u: unidades.get(u, "") for u in sorteo.participantes}
            if sorteo.vehiculos is None
            # En un sorteo por vehículo cada participante se muestra con su unidad y su tipo;
            # la placa no se publica a todo el conjunto.
            else {
                v.vehiculo_id: f"{unidades.get(v.unidad_id, '')} · {_NOMBRE_TIPO_VEHICULO[v.tipo]}"
                for v in sorteo.vehiculos
            }
        ),
        codigos_celdas={c: celdas.get(c, "") for c in sorteo.celdas},
    )


async def sorteos(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Sorteo]:
    return await uow.parqueaderos.sorteos(contexto.conjunto_id)


# -- reportes ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReporteOcupacion:
    desde: datetime
    hasta: datetime
    uso_por_hora: Sequence[UsoPorHora]
    celdas_mas_usadas: Sequence[UsoCelda]
    excesos: Sequence[ExcesoTiempo]


async def reporte_ocupacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    desde: datetime,
    hasta: datetime,
    zona_horaria: str,
) -> ReporteOcupacion:
    exigir_roles(contexto, *ROLES_CONTROL)
    if hasta <= desde:
        raise DatosInvalidos("RANGO_INVALIDO", "El fin del periodo debe ser posterior al inicio")
    if hasta - desde > timedelta(days=366):
        raise DatosInvalidos("RANGO_INVALIDO", "El periodo máximo es de un año")
    conjunto_id = contexto.conjunto_id
    return ReporteOcupacion(
        desde=desde,
        hasta=hasta,
        uso_por_hora=await uow.ocupaciones.uso_por_hora(conjunto_id, desde, hasta, zona_horaria),
        celdas_mas_usadas=await uow.ocupaciones.celdas_mas_usadas(
            conjunto_id, desde, hasta, _LIMITE_CELDAS_REPORTE
        ),
        excesos=await uow.ocupaciones.excesos(conjunto_id, desde, hasta),
    )


# -- tareas periódicas ------------------------------------------------------------------------


async def alertar_tiempos_excedidos(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, ahora: datetime
) -> int:
    """Alerta una sola vez por ocupación: al guarda y al residente anfitrión."""
    excedidas = await uow.ocupaciones.excedidas_sin_alerta(ahora)
    for ocupacion in excedidas:
        conjunto_id = ocupacion.conjunto_id
        celda = await uow.parqueaderos.por_id(conjunto_id, ocupacion.parqueadero_id)
        codigo = celda.codigo if celda else ""
        await uow.ocupaciones.marcar_alerta(ocupacion.id, ahora)
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await _guardas(uow, conjunto_id),
            AvisoInmediato(
                tipo="TIEMPO_EXCEDIDO",
                titulo=f"Tiempo excedido en la celda {codigo}",
                cuerpo=f"El visitante de {ocupacion.unidad_etiqueta} ({ocupacion.placa or ''}) "
                "superó su hora límite.",
                ruta="/porteria/parqueaderos",
                etiqueta=f"excedido-{ocupacion.id}",
                respaldo_correo=False,
            ),
        )
        await notificaciones.notificar(
            uow,
            conjunto_id,
            await residentes_que_habitan(uow, conjunto_id, ocupacion.unidad_id),
            AvisoInmediato(
                tipo="TIEMPO_EXCEDIDO",
                titulo="Tu visitante superó el tiempo de parqueadero",
                cuerpo=f"Vehículo {ocupacion.placa or ''} en la celda {codigo}.",
                ruta="/parqueadero",
                etiqueta=f"excedido-{ocupacion.id}",
            ),
        )
        await publicar(
            uow,
            conjunto_id,
            EVENTO_TIEMPO_EXCEDIDO,
            {ocupacion.unidad_id},
            {"parqueaderoId": str(ocupacion.parqueadero_id), "codigo": codigo},
        )
    return len(excedidas)


async def vencer_avisos_llegada(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    vencidos = await uow.ocupaciones.vencer_avisos(ahora)
    for aviso in vencidos:
        await publicar(uow, aviso.conjunto_id, EVENTO_CELDAS, {aviso.unidad_id})
    return len(vencidos)


async def finalizar_prestamos(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    return await uow.ocupaciones.finalizar_prestamos_vencidos(ahora)


async def vencer_asignaciones_sorteo(uow: UnidadDeTrabajo, hoy: date, ahora: datetime) -> int:
    vencidas = await uow.parqueaderos.asignaciones_vencidas(hoy)
    for asignacion in vencidas:
        await _terminar_asignacion(uow, asignacion.conjunto_id, asignacion, ahora)
        await publicar(uow, asignacion.conjunto_id, EVENTO_CELDAS, {asignacion.unidad_id})
    return len(vencidas)
