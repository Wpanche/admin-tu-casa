"""Parqueaderos: mapa de portería, mi parqueadero, asignaciones, sorteos, cobros y caja."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.configuracion import FilasHojaSalida
from app.api.schemas.parqueaderos import (
    AnulacionSorteoEntrada,
    AsignacionesSalida,
    AsignacionSalida,
    AsignarCeldaEntrada,
    AsignarVisitanteEntrada,
    AvisoLlegadaSalida,
    CeldaSalida,
    CierrePagoDuplicadoEntrada,
    CierreTurnoEntrada,
    CobroSalida,
    ComprobanteSalida,
    CompromisoSorteoSalida,
    EnlacePagoSalida,
    ExoneracionEntrada,
    InscritoSorteoSalida,
    LlaveBreBEntrada,
    LlaveConjuntoSalida,
    MapaSalida,
    MiParqueaderoSalida,
    MiTurnoSalida,
    NequiEntrada,
    OcupacionSalida,
    PagoDuplicadoSalida,
    PagoSalida,
    PrestamoEntrada,
    PrestamoSalida,
    ReasignarEntrada,
    ReporteOcupacionSalida,
    ResumenRecaudoSalida,
    SalidaParqueaderoSalida,
    ServicioEntrada,
    SorteoEntrada,
    SorteoSalida,
    TurnoCajaSalida,
    VehiculoResidenteEntrada,
    VoyLlegandoEntrada,
)
from app.application import cobros, pagos_cuota, parqueaderos, reservas_externas
from app.application import pagos_duplicados as pagos_duplicados_app
from app.application.cobros import Pasarela, SalidaParqueadero
from app.application.configuracion.parqueaderos import plantilla_celdas
from app.core.errores import Conflicto, DatosInvalidos
from app.core.hojas import filas_de_hoja, tipo_xlsx
from app.domain.entidades import ContextoConjunto
from app.domain.enums import (
    EstadoPagoDuplicado,
    MetodoCobroParqueadero,
    ModalidadParqueadero,
    OrigenAsignacion,
    Rol,
    TipoVehiculo,
)
from app.domain.puertos import Transacciones, UnidadDeTrabajo

router = APIRouter(tags=["parqueaderos"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]
# El ADMIN entra con MFA; el guarda no lo necesita.
AdminOGuarda = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN, Rol.GUARD))]


def _pasarela(deps: Deps) -> Pasarela:
    return Pasarela(
        wompi=deps.wompi, secretos=deps.secretos, minutos_enlace=deps.pagos.minutos_enlace
    )


def _transacciones(deps: Deps) -> Transacciones:
    """Transacciones cortas propias, fuera de la de la petición."""

    async def ejecutar[T](trabajo: Callable[[UnidadDeTrabajo], Awaitable[T]]) -> T:
        async with deps.transaccion() as uow:
            return await trabajo(uow)

    return ejecutar


def _salida(deps: Deps, salida: SalidaParqueadero) -> SalidaParqueaderoSalida:
    return SalidaParqueaderoSalida.desde(salida, deps.reloj.ahora())


# -- portería ----------------------------------------------------------------------------


@router.get("/parqueaderos/mapa", response_model=MapaSalida)
async def mapa(uow: Uow, deps: Deps, contexto: Contexto) -> MapaSalida:
    return MapaSalida.desde(await parqueaderos.mapa(uow, deps.reloj, contexto))


@router.get("/parqueaderos/sugerencias", response_model=list[CeldaSalida])
async def sugerencias(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    tipo_vehiculo: Annotated[TipoVehiculo, Query(alias="tipoVehiculo")],
    movilidad_reducida: Annotated[bool, Query(alias="movilidadReducida")] = False,
) -> list[CeldaSalida]:
    celdas = await parqueaderos.sugerencias(
        uow, deps.reloj, contexto, tipo_vehiculo, movilidad_reducida
    )
    return [CeldaSalida.desde(c) for c in celdas]


@router.post("/parqueaderos/visitantes", response_model=OcupacionSalida, status_code=201)
async def asignar_visitante(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: AsignarVisitanteEntrada
) -> OcupacionSalida:
    ocupacion = await parqueaderos.asignar_visitante(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        entrada.registro_acceso_id,
        entrada.parqueadero_id,
        entrada.tipo_vehiculo,
        entrada.placa,
    )
    return OcupacionSalida.desde(ocupacion, deps.reloj.ahora())


@router.post(
    "/parqueaderos/ocupaciones/{ocupacion_id}/reasignacion", response_model=OcupacionSalida
)
async def reasignar(
    ocupacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ReasignarEntrada
) -> OcupacionSalida:
    ocupacion = await parqueaderos.reasignar_visitante(
        uow, deps.reloj, deps.notificaciones, contexto, ocupacion_id, entrada.parqueadero_id
    )
    return OcupacionSalida.desde(ocupacion, deps.reloj.ahora())


@router.post("/parqueaderos/residentes/entrada", response_model=OcupacionSalida, status_code=201)
async def entrada_residente(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: VehiculoResidenteEntrada
) -> OcupacionSalida:
    ocupacion = await parqueaderos.registrar_entrada_residente(
        uow, deps.reloj, contexto, entrada.vehiculo_id, entrada.placa
    )
    return OcupacionSalida.desde(ocupacion, deps.reloj.ahora())


@router.post("/parqueaderos/residentes/salida", response_model=OcupacionSalida)
async def salida_residente(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: VehiculoResidenteEntrada
) -> OcupacionSalida:
    ocupacion = await parqueaderos.registrar_salida_residente(
        uow, deps.reloj, contexto, entrada.vehiculo_id, entrada.placa
    )
    return OcupacionSalida.desde(ocupacion, deps.reloj.ahora())


@router.put("/parqueaderos/celdas/{parqueadero_id}/servicio", status_code=204)
async def cambiar_servicio(
    parqueadero_id: UUID, uow: Uow, contexto: SoloAdmin, entrada: ServicioEntrada
) -> None:
    await parqueaderos.cambiar_servicio(
        uow, contexto, parqueadero_id, entrada.fuera_de_servicio, entrada.motivo
    )


# -- salida de visitantes y cobro --------------------------------------------------------


@router.get(
    "/parqueaderos/ocupaciones/{ocupacion_id}/salida", response_model=SalidaParqueaderoSalida
)
async def ver_salida(
    ocupacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> SalidaParqueaderoSalida:
    return _salida(deps, await cobros.salida(uow, contexto, ocupacion_id))


@router.post(
    "/parqueaderos/ocupaciones/{ocupacion_id}/salida", response_model=SalidaParqueaderoSalida
)
async def registrar_salida(
    ocupacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> SalidaParqueaderoSalida:
    salida = await cobros.registrar_salida(
        uow, deps.reloj, deps.notificaciones, contexto, ocupacion_id, deps.zona_horaria
    )
    return _salida(deps, salida)


@router.post(
    "/parqueaderos/ocupaciones/{ocupacion_id}/salida/confirmacion",
    response_model=SalidaParqueaderoSalida,
)
async def confirmar_salida(
    ocupacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> SalidaParqueaderoSalida:
    salida = await cobros.confirmar_salida(
        uow, deps.reloj, deps.notificaciones, contexto, ocupacion_id, deps.zona_horaria
    )
    return _salida(deps, salida)


@router.post("/parqueaderos/cobros/{cobro_id}/efectivo", response_model=SalidaParqueaderoSalida)
async def pagar_en_efectivo(
    cobro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> SalidaParqueaderoSalida:
    salida = await cobros.pagar_en_efectivo(
        uow, deps.reloj, deps.notificaciones, contexto, cobro_id
    )
    return _salida(deps, salida)


@router.post("/parqueaderos/cobros/{cobro_id}/llave", response_model=SalidaParqueaderoSalida)
async def pagar_con_llave(
    cobro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: LlaveBreBEntrada
) -> SalidaParqueaderoSalida:
    salida = await cobros.pagar_con_llave(
        uow, deps.reloj, deps.notificaciones, contexto, cobro_id, entrada.referencia_transferencia
    )
    return _salida(deps, salida)


@router.post("/parqueaderos/cobros/{cobro_id}/cargo-unidad", response_model=SalidaParqueaderoSalida)
async def cargar_a_unidad(
    cobro_id: UUID, uow: Uow, deps: Deps, contexto: AdminOGuarda
) -> SalidaParqueaderoSalida:
    salida = await cobros.cargar_a_unidad(uow, deps.reloj, deps.notificaciones, contexto, cobro_id)
    return _salida(deps, salida)


@router.post("/parqueaderos/cobros/{cobro_id}/exoneracion", response_model=SalidaParqueaderoSalida)
async def exonerar(
    cobro_id: UUID, uow: Uow, deps: Deps, contexto: AdminOGuarda, entrada: ExoneracionEntrada
) -> SalidaParqueaderoSalida:
    salida = await cobros.exonerar(
        uow, deps.reloj, deps.notificaciones, contexto, cobro_id, entrada.motivo
    )
    return _salida(deps, salida)


@router.post("/parqueaderos/cobros/{cobro_id}/nequi", response_model=PagoSalida, status_code=201)
async def cobrar_nequi(
    cobro_id: UUID, deps: Deps, contexto: Contexto, entrada: NequiEntrada
) -> PagoSalida:
    """El pago se guarda en su propia transacción antes de llamar a Wompi (ver el caso de uso)."""
    pago = await cobros.cobrar_nequi(
        _transacciones(deps),
        deps.reloj,
        deps.notificaciones,
        _pasarela(deps),
        contexto,
        cobro_id,
        entrada.celular,
    )
    return PagoSalida.desde(pago)


@router.post(
    "/parqueaderos/cobros/{cobro_id}/enlace", response_model=EnlacePagoSalida, status_code=201
)
async def enlace_de_pago(
    cobro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> EnlacePagoSalida:
    enlace = await cobros.enlace_de_pago(
        uow, deps.reloj, _pasarela(deps), contexto, cobro_id, deps.avisos.url_app
    )
    return EnlacePagoSalida.desde(enlace)


@router.post("/parqueaderos/pagos/{pago_id}/anulacion", response_model=PagoSalida)
async def anular_pago(pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> PagoSalida:
    """«Usar otro método»: anula el pago en curso (si Wompi ya lo aprobó, lo devuelve)."""
    return PagoSalida.desde(await cobros.anular_pago(uow, deps.reloj, contexto, pago_id))


@router.get("/parqueaderos/pagos/{pago_id}", response_model=PagoSalida)
async def consultar_pago(pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> PagoSalida:
    pago = await cobros.consultar_pago(
        uow, deps.reloj, deps.notificaciones, _pasarela(deps), contexto, pago_id
    )
    return PagoSalida.desde(pago)


@router.get("/parqueaderos/llave", response_model=LlaveConjuntoSalida)
async def llave_del_conjunto(uow: Uow, contexto: Contexto) -> LlaveConjuntoSalida:
    """La llave Bre-B del conjunto para mostrarla al visitante en la tablet."""
    parqueaderos.exigir_roles(contexto, Rol.GUARD, Rol.ADMIN)
    configuracion = await uow.configuracion_parqueaderos.obtener(contexto.conjunto_id)
    recaudo = await uow.configuracion_recaudo.obtener(contexto.conjunto_id)
    disponibles = cobros.metodos_disponibles(configuracion, recaudo)
    if MetodoCobroParqueadero.LLAVE_BRE_B not in disponibles or recaudo.breb_llave is None:
        raise Conflicto("METODO_NO_HABILITADO", "El conjunto no tiene habilitada la llave Bre-B")
    return LlaveConjuntoSalida(
        llave=recaudo.breb_llave, titular=recaudo.breb_titular, banco=recaudo.breb_banco
    )


# -- residente ---------------------------------------------------------------------------


@router.get("/parqueaderos/mio", response_model=MiParqueaderoSalida)
async def mi_parqueadero(uow: Uow, deps: Deps, contexto: Contexto) -> MiParqueaderoSalida:
    mio = await parqueaderos.mi_parqueadero(uow, deps.reloj, contexto)
    recaudo = await uow.configuracion_recaudo.obtener(contexto.conjunto_id)
    wompi = MetodoCobroParqueadero.WOMPI in cobros.metodos_disponibles(mio.configuracion, recaudo)
    return MiParqueaderoSalida.desde(mio, deps.reloj.ahora(), wompi)


@router.get("/parqueaderos/mio/cobros", response_model=list[CobroSalida])
async def cobros_de_mis_visitantes(uow: Uow, deps: Deps, contexto: Contexto) -> list[CobroSalida]:
    """Cobros de parqueadero de los visitantes de mis unidades en los últimos 12 meses."""
    desde = deps.reloj.ahora() - timedelta(days=366)
    return [
        CobroSalida.desde(c)
        for c in await cobros.cobros_de_mis_visitantes(uow, contexto, desde, deps.zona_horaria)
    ]


@router.post(
    "/parqueaderos/mio/{parqueadero_id}/prestamo", response_model=PrestamoSalida, status_code=201
)
async def prestar(
    parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: PrestamoEntrada
) -> PrestamoSalida:
    prestamo = await parqueaderos.prestar_celda(
        uow, deps.reloj, contexto, parqueadero_id, entrada.hasta
    )
    return PrestamoSalida.de(prestamo)


@router.delete("/parqueaderos/mio/{parqueadero_id}/prestamo", status_code=204)
async def cancelar_prestamo(parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await parqueaderos.cancelar_prestamo(uow, deps.reloj, contexto, parqueadero_id)


@router.post(
    "/parqueaderos/mio/{parqueadero_id}/llegada",
    response_model=AvisoLlegadaSalida,
    status_code=201,
)
async def voy_llegando(
    parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: VoyLlegandoEntrada
) -> AvisoLlegadaSalida:
    aviso = await parqueaderos.voy_llegando(
        uow, deps.reloj, deps.notificaciones, contexto, parqueadero_id, entrada.minutos
    )
    return AvisoLlegadaSalida.desde(aviso)


@router.delete("/parqueaderos/mio/{parqueadero_id}/llegada", status_code=204)
async def cancelar_llegada(parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await parqueaderos.cancelar_aviso(uow, deps.reloj, contexto, parqueadero_id)


@router.post(
    "/parqueaderos/mio/visitantes/{ocupacion_id}/cobro",
    response_model=CobroSalida,
    responses={204: {"description": "La visita no tiene costo"}},
)
async def liquidar_visitante(
    ocupacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> CobroSalida | Response:
    """El anfitrión liquida el parqueadero de su visitante para pagarlo desde la app."""
    cobro = await cobros.liquidar_como_anfitrion(
        uow, deps.reloj, contexto, ocupacion_id, deps.zona_horaria
    )
    if cobro is None:
        return Response(status_code=204)
    return CobroSalida.desde(cobro)


# -- administración ----------------------------------------------------------------------


@router.get("/parqueaderos/asignaciones", response_model=AsignacionesSalida)
async def asignaciones(uow: Uow, contexto: Contexto) -> AsignacionesSalida:
    celdas, vigentes = await parqueaderos.asignaciones(uow, contexto)
    return AsignacionesSalida(
        celdas=[CeldaSalida.desde(c) for c in celdas],
        asignaciones=[AsignacionSalida.desde(a) for a in vigentes.values()],
    )


@router.put("/parqueaderos/celdas/{parqueadero_id}/asignacion", response_model=AsignacionSalida)
async def asignar_celda(
    parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: AsignarCeldaEntrada
) -> AsignacionSalida:
    celda = await uow.parqueaderos.por_id(contexto.conjunto_id, parqueadero_id)
    origen = (
        OrigenAsignacion.PROPIEDAD
        if celda is not None and celda.datos.unidad_privada_id is not None
        else OrigenAsignacion.ASIGNACION_ADMIN
    )
    asignacion = await parqueaderos.asignar_celda(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        parqueadero_id,
        entrada.unidad_id,
        origen,
        entrada.vehiculo_id,
    )
    return AsignacionSalida.desde(asignacion)


@router.delete("/parqueaderos/celdas/{parqueadero_id}/asignacion", status_code=204)
async def liberar_celda(parqueadero_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    await parqueaderos.liberar_celda(uow, deps.reloj, contexto, parqueadero_id)


_MAX_FILAS_CELDAS = 5000


@router.get(
    "/parqueaderos/celdas/plantilla",
    response_class=Response,
    responses={200: {"content": {tipo_xlsx(): {}}}},
)
async def plantilla_de_celdas(
    uow: Uow, contexto: SoloAdmin, modalidad: ModalidadParqueadero
) -> Response:
    """Plantilla de Excel para cargar celdas con la modalidad que se está configurando."""
    unidades = await uow.unidades.listar(contexto.conjunto_id)
    return Response(
        content=plantilla_celdas(modalidad, unidades),
        media_type=tipo_xlsx(),
        headers={"Content-Disposition": 'attachment; filename="plantilla-celdas.xlsx"'},
    )


@router.post("/parqueaderos/celdas/lectura", response_model=FilasHojaSalida)
async def leer_hoja_de_celdas(
    deps: Deps, contexto: SoloAdmin, archivo: Annotated[UploadFile, File()]
) -> FilasHojaSalida:
    """Filas de texto de un Excel o CSV de celdas; la vista previa se valida en el portal
    contra el borrador y el servidor vuelve a validar al proponer."""
    del contexto  # solo exige el rol
    filas = filas_de_hoja(await leer_limitado(archivo, deps.archivo_max_bytes))
    if len(filas) > _MAX_FILAS_CELDAS + 1:
        raise DatosInvalidos(
            "ARCHIVO_MUY_LARGO", f"El archivo supera el máximo de {_MAX_FILAS_CELDAS} celdas"
        )
    return FilasHojaSalida(filas=filas)


@router.post(
    "/parqueaderos/sorteos/compromisos", response_model=CompromisoSorteoSalida, status_code=201
)
async def publicar_compromiso_sorteo(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: SorteoEntrada
) -> CompromisoSorteoSalida:
    """Publica el compromiso previo (hash) del sorteo. La lista ya no cambia: para cambiarla se
    anula el compromiso y se publica otro (409 COMPROMISO_VIGENTE mientras haya uno)."""
    compromiso = await parqueaderos.publicar_compromiso_sorteo(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        entrada.celda_ids,
        entrada.vigencia_hasta,
        deps.hoy(),
    )
    return CompromisoSorteoSalida.desde(compromiso)


@router.get("/parqueaderos/sorteos/inscritos", response_model=list[InscritoSorteoSalida])
async def inscritos_sorteo(uow: Uow, deps: Deps, contexto: SoloAdmin) -> list[InscritoSorteoSalida]:
    """Vehículos inscritos al sorteo: los que entran y los que quedan fuera, con su motivo."""
    return [
        InscritoSorteoSalida.desde(i)
        for i in await parqueaderos.inscritos(uow, contexto, deps.hoy())
    ]


@router.get("/parqueaderos/sorteos/compromisos", response_model=list[CompromisoSorteoSalida])
async def compromisos_sorteo(uow: Uow, contexto: Contexto) -> list[CompromisoSorteoSalida]:
    return [
        CompromisoSorteoSalida.desde(c)
        for c in await parqueaderos.compromisos_sorteo(uow, contexto)
    ]


@router.post(
    "/parqueaderos/sorteos/compromisos/{compromiso_id}/ejecucion",
    response_model=SorteoSalida,
    status_code=201,
)
async def ejecutar_compromiso_sorteo(
    compromiso_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> SorteoSalida:
    """Realiza el sorteo con la semilla del compromiso y la revela."""
    sorteo = await parqueaderos.ejecutar_compromiso_sorteo(
        uow, deps.reloj, deps.notificaciones, contexto, compromiso_id, deps.hoy()
    )
    return SorteoSalida.verificado(await parqueaderos.ver_sorteo(uow, contexto, sorteo.id))


@router.post(
    "/parqueaderos/sorteos/compromisos/{compromiso_id}/anulacion",
    response_model=CompromisoSorteoSalida,
)
async def anular_compromiso_sorteo(
    compromiso_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: AnulacionSorteoEntrada
) -> CompromisoSorteoSalida:
    compromiso = await parqueaderos.anular_compromiso_sorteo(
        uow, deps.reloj, contexto, compromiso_id, entrada.motivo
    )
    return CompromisoSorteoSalida.desde(compromiso)


@router.post("/parqueaderos/sorteos/{sorteo_id}/anulacion", response_model=SorteoSalida)
async def anular_sorteo(
    sorteo_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: AnulacionSorteoEntrada
) -> SorteoSalida:
    """Anula el sorteo (con motivo): sus celdas quedan libres para sortearse de nuevo."""
    await parqueaderos.anular_sorteo(
        uow, deps.reloj, deps.notificaciones, contexto, sorteo_id, entrada.motivo
    )
    return SorteoSalida.verificado(await parqueaderos.ver_sorteo(uow, contexto, sorteo_id))


@router.get("/parqueaderos/sorteos", response_model=list[SorteoSalida])
async def sorteos(uow: Uow, contexto: Contexto) -> list[SorteoSalida]:
    return [SorteoSalida.desde(s) for s in await parqueaderos.sorteos(uow, contexto)]


@router.get("/parqueaderos/sorteos/{sorteo_id}", response_model=SorteoSalida)
async def ver_sorteo(sorteo_id: UUID, uow: Uow, contexto: Contexto) -> SorteoSalida:
    return SorteoSalida.verificado(await parqueaderos.ver_sorteo(uow, contexto, sorteo_id))


@router.get("/parqueaderos/reportes/ocupacion", response_model=ReporteOcupacionSalida)
async def reporte_ocupacion(
    uow: Uow, deps: Deps, contexto: Contexto, desde: datetime, hasta: datetime
) -> ReporteOcupacionSalida:
    reporte = await parqueaderos.reporte_ocupacion(
        uow, contexto, desde, hasta, deps.zona_horaria.key
    )
    return ReporteOcupacionSalida.de(reporte)


# -- pagos duplicados --------------------------------------------------------------------


@router.get("/parqueaderos/pagos-duplicados", response_model=list[PagoDuplicadoSalida])
async def pagos_duplicados(
    uow: Uow, contexto: Contexto, estado: EstadoPagoDuplicado | None = None
) -> list[PagoDuplicadoSalida]:
    """Bandeja de pagos duplicados: la administración y, en solo lectura, los órganos de
    control."""
    return [
        PagoDuplicadoSalida.desde(d)
        for d in await pagos_duplicados_app.listar(uow, contexto, estado)
    ]


@router.post(
    "/parqueaderos/pagos-duplicados/{duplicado_id}/cierre", response_model=PagoDuplicadoSalida
)
async def cerrar_pago_duplicado(
    duplicado_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: CierrePagoDuplicadoEntrada,
) -> PagoDuplicadoSalida:
    """Cierra el pago duplicado con su resolución, motivo y fecha. Es definitivo: un segundo
    cierre responde 409 DUPLICADO_CERRADO."""
    duplicado = await pagos_duplicados_app.cerrar(
        uow,
        contexto,
        duplicado_id,
        entrada.resolucion,
        entrada.motivo,
        entrada.fecha_resolucion,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return PagoDuplicadoSalida.desde(duplicado)


# -- caja y recaudo ----------------------------------------------------------------------


@router.get("/caja/turno", response_model=MiTurnoSalida)
async def mi_turno(uow: Uow, contexto: Contexto) -> MiTurnoSalida:
    turno, efectivo = await cobros.mi_turno(uow, contexto)
    return MiTurnoSalida(
        turno=TurnoCajaSalida.desde(turno) if turno else None, efectivo_recibido=efectivo
    )


@router.post("/caja/turno", response_model=TurnoCajaSalida, status_code=201)
async def abrir_turno(uow: Uow, deps: Deps, contexto: Contexto) -> TurnoCajaSalida:
    return TurnoCajaSalida.desde(await cobros.abrir_turno(uow, deps.reloj, contexto))


@router.post("/caja/turno/cierre", response_model=TurnoCajaSalida)
async def cerrar_turno(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: CierreTurnoEntrada
) -> TurnoCajaSalida:
    turno = await cobros.cerrar_turno(
        uow, deps.reloj, contexto, entrada.efectivo_entregado, entrada.observaciones
    )
    return TurnoCajaSalida.desde(turno)


@router.post("/caja/turnos/{turno_id}/recepcion", response_model=TurnoCajaSalida)
async def recibir_turno(
    turno_id: UUID, uow: Uow, deps: Deps, contexto: AdminOGuarda
) -> TurnoCajaSalida:
    return TurnoCajaSalida.desde(await cobros.recibir_turno(uow, deps.reloj, contexto, turno_id))


@router.get("/caja/turnos", response_model=list[TurnoCajaSalida])
async def turnos(
    uow: Uow, contexto: Contexto, desde: datetime | None = None
) -> list[TurnoCajaSalida]:
    return [TurnoCajaSalida.desde(t) for t in await cobros.turnos(uow, contexto, desde)]


@router.get("/recaudo/parqueaderos", response_model=ResumenRecaudoSalida)
async def recaudo(
    uow: Uow, contexto: Contexto, desde: datetime, hasta: datetime
) -> ResumenRecaudoSalida:
    return ResumenRecaudoSalida.desde(list(await cobros.recaudo(uow, contexto, desde, hasta)))


@router.get(
    "/recaudo/parqueaderos.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
async def recaudo_csv(
    uow: Uow, deps: Deps, contexto: Contexto, desde: datetime, hasta: datetime
) -> Response:
    lineas = await cobros.recaudo(uow, contexto, desde, hasta)
    nombre = f"recaudo-parqueaderos-{desde.date()}-{hasta.date()}.csv"
    return Response(
        # BOM para que Excel reconozca las tildes.
        content="﻿" + cobros.recaudo_csv(lineas, deps.zona_horaria),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# -- público -----------------------------------------------------------------------------


@router.get("/publico/comprobantes/{token}", response_model=ComprobanteSalida)
async def comprobante(token: UUID, uow: Uow) -> ComprobanteSalida:
    return ComprobanteSalida.desde(await cobros.comprobante(uow, token))


@router.post("/webhooks/wompi/{conjunto_id}", status_code=200)
async def webhook_wompi(
    conjunto_id: UUID, request: Request, uow: Uow, deps: Deps
) -> dict[str, str]:
    """Eventos de Wompi. Sin sesión: la autenticidad se verifica con la firma del evento."""
    try:
        cuerpo = await request.json()
    except ValueError:
        cuerpo = None
    if not isinstance(cuerpo, dict):
        raise DatosInvalidos("EVENTO_INVALIDO", "El cuerpo del evento no es válido")
    resultado = await cobros.procesar_evento_wompi(
        uow,
        deps.reloj,
        _pasarela(deps),
        conjunto_id,
        cuerpo,
        [
            cobros.receptor_parqueadero(deps.reloj, deps.notificaciones),
            pagos_cuota.receptor_cuotas(deps.reloj, deps.hoy),
            reservas_externas.receptor(deps.reloj, deps.avisos, deps.notificaciones),
        ],
    )
    return {"resultado": resultado.motivo}
