"""Cartera y recaudo de cuotas: estado de cuenta, pagos, bandeja de aprobación, extractos,
fondo de imprevistos, indicadores, certificados y documentos (README, sección 6.4)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, SuperAdmin, Uow, requiere_roles
from app.api.schemas.cartera import (
    AnulacionCuentaEntrada,
    AplicacionSalida,
    AprobarPagoEntrada,
    CertificadoSalida,
    ConciliacionParqueaderoEntrada,
    CuentaCobroSalida,
    DetalleCuentaSalida,
    DocumentoGeneradoSalida,
    EfectivoEntrada,
    EnlacePagoCuotaSalida,
    EstadoCuentaCarteraSalida,
    FacturacionEntrada,
    FondoSalida,
    ImportacionExtractoSalida,
    IndicadoresSalida,
    MediosPagoCuotaSalida,
    MotivoCertificadoEntrada,
    MovimientoFondoSalida,
    MovimientoSalida,
    PagoCuotaSalida,
    PagoEnRevisionSalida,
    PagoLlaveParqueaderoSalida,
    PagoWompiEntrada,
    Periodo,
    RechazoEntrada,
    RechazoPagoParqueaderoEntrada,
    ResultadoImportacionSalida,
    ResumenFacturacionSalida,
    SolicitudCertificadoEntrada,
    TasaReferenciaEntrada,
    TasaReferenciaSalida,
    VerificacionSalida,
    VistaPreviaAnulacionCuentaSalida,
    VistaPreviaFacturacionSalida,
)
from app.api.schemas.parqueaderos import PagoSalida
from app.api.schemas.registros import DescargaSalida
from app.application import (
    accesos_sensibles,
    anulaciones_cartera,
    cartera,
    certificados,
    conciliacion_parqueadero,
    documentos_pdf,
    extractos,
    pagos_cuota,
)
from app.application.archivos import PDF_O_IMAGEN, guardar_archivo
from app.application.cobros import Pasarela
from app.application.lectores_extracto import MapeoColumnas
from app.application.pagos_cuota import MONTO_MAXIMO, DatosPagoManual, Soporte
from app.domain.cartera import NuevaTasaReferencia, periodo_de
from app.domain.entidades import ContextoConjunto
from app.domain.enums import (
    CanalPagoCuota,
    EstadoCertificado,
    EstadoCuentaCobro,
    EstadoPagoCuota,
    FormatoExtracto,
    MetodoPagoCuota,
    Rol,
    TipoCertificado,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
)
from app.domain.puertos import FiltroCuentas, FiltroPagos

router = APIRouter(tags=["cartera"])
publico = APIRouter(tags=["publico"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]
# La administración y los órganos de control (consejo, auditor y revisor fiscal), en lectura.
LecturaCartera = Annotated[ContextoConjunto, Depends(requiere_roles(*cartera.ROLES_LECTURA))]

_DOCUMENTO_CERTIFICADO = {
    TipoCertificado.PAZ_Y_SALVO: TipoDocumentoGenerado.PAZ_Y_SALVO,
    TipoCertificado.CERTIFICADO_DEUDA: TipoDocumentoGenerado.CERTIFICADO_DEUDA,
}


def _pasarela(deps: Deps) -> Pasarela:
    return Pasarela(
        wompi=deps.wompi, secretos=deps.secretos, minutos_enlace=deps.pagos.minutos_enlace
    )


# -- estado de cuenta y cuentas de cobro -----


@router.get("/cartera/medios-pago", response_model=MediosPagoCuotaSalida)
async def medios_de_pago(uow: Uow, contexto: Contexto) -> MediosPagoCuotaSalida:
    """Canales habilitados para pagar las cuotas y la llave Bre-B del conjunto."""
    return MediosPagoCuotaSalida.desde(await pagos_cuota.medios_de_pago(uow, contexto.conjunto_id))


@router.get("/cartera/unidades/{unidad_id}/estado-cuenta", response_model=EstadoCuentaCarteraSalida)
async def estado_cuenta(
    unidad_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> EstadoCuentaCarteraSalida:
    estado = await cartera.estado_de_cuenta_unidad(uow, contexto, unidad_id, deps.hoy())
    await accesos_sensibles.registrar(
        uow, contexto, "ESTADO_CUENTA", unidad_id, unidad_id, deps.reloj.ahora()
    )
    return EstadoCuentaCarteraSalida.desde(estado)


@router.get("/cartera/cuentas", response_model=list[CuentaCobroSalida])
async def listar_cuentas(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    periodo: Periodo | None = None,
    unidad_id: Annotated[UUID | None, Query(alias="unidadId")] = None,
    estado: EstadoCuentaCobro | None = None,
    con_saldo: Annotated[bool, Query(alias="conSaldo")] = False,
) -> list[CuentaCobroSalida]:
    filtro = FiltroCuentas(
        periodo=periodo, unidad_id=unidad_id, estado=estado, solo_con_saldo=con_saldo
    )
    cuentas = await cartera.listar_cuentas(uow, contexto, filtro)
    await accesos_sensibles.registrar(
        uow,
        contexto,
        "CUENTAS_COBRO",
        unidad_id or contexto.conjunto_id,
        unidad_id,
        deps.reloj.ahora(),
    )
    return [CuentaCobroSalida.desde(c) for c in cuentas]


@router.get("/cartera/cuentas/{cuenta_id}", response_model=DetalleCuentaSalida)
async def detalle_cuenta(
    cuenta_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleCuentaSalida:
    detalle = await cartera.detalle_cuenta(uow, contexto, cuenta_id)
    await accesos_sensibles.registrar(
        uow, contexto, "CUENTA_COBRO", cuenta_id, detalle.cuenta.unidad_id, deps.reloj.ahora()
    )
    return DetalleCuentaSalida.desde(detalle)


@router.get("/cartera/cuentas/{cuenta_id}/pdf", response_model=DescargaSalida)
async def pdf_cuenta(cuenta_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    documento = await documentos_pdf.ultimo_de(
        uow, contexto, TipoDocumentoGenerado.CUENTA_COBRO, cuenta_id
    )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


@router.get(
    "/cartera/cuentas/{cuenta_id}/anulacion/vista-previa",
    response_model=VistaPreviaAnulacionCuentaSalida,
)
async def vista_previa_anulacion_cuenta(
    cuenta_id: UUID, uow: Uow, contexto: SoloAdmin
) -> VistaPreviaAnulacionCuentaSalida:
    """Cómo queda el fondo de imprevistos si se anula la cuenta (para advertir un saldo
    negativo antes de confirmar)."""
    vista = await anulaciones_cartera.vista_previa_anulacion_cuenta(uow, contexto, cuenta_id)
    return VistaPreviaAnulacionCuentaSalida.desde(vista)


@router.post("/cartera/cuentas/{cuenta_id}/anulacion", response_model=CuentaCobroSalida)
async def anular_cuenta(
    cuenta_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: AnulacionCuentaEntrada
) -> CuentaCobroSalida:
    """Anula la cuenta: lo abonado vuelve a ser saldo a favor y se reaplica (README, 6.4)."""
    cuenta = await anulaciones_cartera.anular_cuenta(
        uow,
        deps.notificaciones,
        deps.avisos,
        deps.reloj,
        deps.hoy(),
        contexto,
        cuenta_id,
        entrada.motivo,
    )
    return CuentaCobroSalida.desde(cuenta)


@router.post(
    "/cartera/cuentas/{cuenta_id}/refacturacion",
    response_model=CuentaCobroSalida,
    status_code=201,
)
async def refacturar_cuenta(
    cuenta_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> CuentaCobroSalida:
    """Vuelve a facturar la unidad y el periodo de una cuenta anulada (cuenta y número nuevos)
    con los conceptos y valores de la cuenta anulada."""
    cuenta = await cartera.refacturar_cuenta(uow, deps.reloj, deps.hoy(), contexto, cuenta_id)
    return CuentaCobroSalida.desde(cuenta)


@router.get("/cartera/facturacion/vista-previa", response_model=VistaPreviaFacturacionSalida)
async def vista_previa_facturacion(
    uow: Uow, deps: Deps, contexto: SoloAdmin, periodo: Periodo
) -> VistaPreviaFacturacionSalida:
    """Cuántas unidades se facturarían en el periodo, para confirmarlo antes de facturar."""
    vista = await cartera.vista_previa_facturacion(uow, contexto, periodo, deps.hoy())
    return VistaPreviaFacturacionSalida.desde(vista)


@router.post("/cartera/facturacion", response_model=ResumenFacturacionSalida)
async def facturar(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: FacturacionEntrada
) -> ResumenFacturacionSalida:
    resumen = await cartera.generar_facturacion(
        uow,
        deps.reloj,
        deps.hoy(),
        contexto.conjunto_id,
        entrada.periodo,
        contexto.usuario.id,
        entrada.forzar,
    )
    return ResumenFacturacionSalida.desde(resumen)


@router.get("/cartera/indicadores", response_model=IndicadoresSalida)
async def indicadores(
    uow: Uow, deps: Deps, contexto: Contexto, periodo: Periodo | None = None
) -> IndicadoresSalida:
    hoy = deps.hoy()
    resultado = await cartera.indicadores(uow, contexto, periodo or periodo_de(hoy), hoy)
    return IndicadoresSalida.desde(resultado)


# -- pagos -----


@router.post("/cartera/pagos/comprobante", response_model=PagoCuotaSalida, status_code=201)
async def registrar_comprobante(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    archivo: Annotated[UploadFile, File()],
    unidad_id: Annotated[UUID, Form(alias="unidadId")],
    monto: Annotated[int, Form(gt=0, le=MONTO_MAXIMO)],
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    metodo: Annotated[MetodoPagoCuota, Form()],
    referencia: Annotated[str | None, Form(max_length=60)] = None,
    cuenta_cobro_id: Annotated[UUID | None, Form(alias="cuentaCobroId")] = None,
    confirmar_duplicado: Annotated[bool, Form(alias="confirmarDuplicado")] = False,
) -> PagoCuotaSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    pago = await pagos_cuota.registrar_comprobante(
        uow,
        deps.almacen,
        deps.notificaciones,
        deps.reloj,
        deps.hoy(),
        contexto,
        DatosPagoManual(
            unidad_id, monto, fecha_pago, metodo, referencia, cuenta_cobro_id, confirmar_duplicado
        ),
        Soporte(archivo.filename or "comprobante", contenido, deps.archivo_max_bytes),
    )
    return PagoCuotaSalida.desde(pago)


@router.post("/cartera/pagos/llave", response_model=PagoCuotaSalida, status_code=201)
async def registrar_pago_llave(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    unidad_id: Annotated[UUID, Form(alias="unidadId")],
    monto: Annotated[int, Form(gt=0, le=MONTO_MAXIMO)],
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    referencia: Annotated[str, Form(min_length=1, max_length=60)],
    cuenta_cobro_id: Annotated[UUID | None, Form(alias="cuentaCobroId")] = None,
    archivo: Annotated[UploadFile | None, File()] = None,
    confirmar_duplicado: Annotated[bool, Form(alias="confirmarDuplicado")] = False,
) -> PagoCuotaSalida:
    soporte = None
    if archivo is not None:
        contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
        soporte = Soporte(archivo.filename or "comprobante", contenido, deps.archivo_max_bytes)
    pago = await pagos_cuota.registrar_pago_llave(
        uow,
        deps.almacen,
        deps.notificaciones,
        deps.reloj,
        deps.hoy(),
        contexto,
        DatosPagoManual(
            unidad_id,
            monto,
            fecha_pago,
            MetodoPagoCuota.BRE_B,
            referencia,
            cuenta_cobro_id,
            confirmar_duplicado,
        ),
        soporte,
    )
    return PagoCuotaSalida.desde(pago)


@router.post("/cartera/pagos/efectivo", response_model=PagoCuotaSalida, status_code=201)
async def registrar_efectivo(
    uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: EfectivoEntrada
) -> PagoCuotaSalida:
    pago = await pagos_cuota.registrar_efectivo(
        uow,
        deps.reloj,
        deps.hoy(),
        contexto,
        DatosPagoManual(
            entrada.unidad_id,
            entrada.monto,
            entrada.fecha_pago,
            MetodoPagoCuota.EFECTIVO,
            entrada.referencia,
            entrada.cuenta_cobro_id,
            bool(entrada.confirmar_duplicado),
        ),
    )
    return PagoCuotaSalida.desde(pago)


@router.post("/cartera/pagos/wompi", response_model=EnlacePagoCuotaSalida, status_code=201)
async def pagar_wompi(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: PagoWompiEntrada
) -> EnlacePagoCuotaSalida:
    enlace = await pagos_cuota.iniciar_pago_wompi(
        uow,
        deps.reloj,
        _pasarela(deps),
        deps.hoy(),
        contexto,
        entrada.unidad_id,
        entrada.cuenta_cobro_id,
        deps.avisos.url_app,
    )
    return EnlacePagoCuotaSalida.desde(enlace)


@router.get("/cartera/pagos", response_model=list[PagoCuotaSalida])
async def listar_pagos(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    estado: EstadoPagoCuota | None = None,
    unidad_id: Annotated[UUID | None, Query(alias="unidadId")] = None,
    canal: CanalPagoCuota | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[PagoCuotaSalida]:
    filtro = FiltroPagos(estado=estado, unidad_id=unidad_id, canal=canal, desde=desde, hasta=hasta)
    pagos = await pagos_cuota.listar_pagos(uow, contexto, filtro)
    await accesos_sensibles.registrar(
        uow,
        contexto,
        "PAGOS_CUOTA",
        unidad_id or contexto.conjunto_id,
        unidad_id,
        deps.reloj.ahora(),
    )
    return [PagoCuotaSalida.desde(p) for p in pagos]


@router.get("/cartera/pagos/{pago_id}", response_model=PagoCuotaSalida)
async def obtener_pago(pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> PagoCuotaSalida:
    pago = await pagos_cuota.obtener_pago(uow, contexto, pago_id)
    await accesos_sensibles.registrar(
        uow, contexto, "PAGO_CUOTA", pago_id, pago.unidad_id, deps.reloj.ahora()
    )
    return PagoCuotaSalida.desde(pago)


@router.post("/cartera/pagos/{pago_id}/consulta", response_model=PagoCuotaSalida)
async def consultar_pago(
    pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> PagoCuotaSalida:
    pago = await pagos_cuota.consultar_pago_wompi(
        uow, deps.reloj, _pasarela(deps), deps.hoy(), contexto, pago_id
    )
    return PagoCuotaSalida.desde(pago)


@router.get("/cartera/pagos/{pago_id}/aplicaciones", response_model=list[AplicacionSalida])
async def aplicaciones(pago_id: UUID, uow: Uow, contexto: Contexto) -> list[AplicacionSalida]:
    return [
        AplicacionSalida.desde(a) for a in await pagos_cuota.aplicaciones(uow, contexto, pago_id)
    ]


@router.get("/cartera/pagos/{pago_id}/comprobante", response_model=DescargaSalida)
async def comprobante(pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await pagos_cuota.url_comprobante(uow, deps.almacen, contexto, pago_id)
    )


@router.post("/cartera/pagos/{pago_id}/anulacion", response_model=PagoCuotaSalida)
async def anular_pago(
    pago_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    motivo: Annotated[str, Form(max_length=2000)],
    devolucion_fecha: Annotated[date | None, Form(alias="devolucionFecha")] = None,
    soporte: Annotated[UploadFile | None, File()] = None,
) -> PagoCuotaSalida:
    """Anula un pago aprobado. Wompi y recaudo bancario exigen la fecha y el soporte de la
    devolución hecha por fuera de tuCasa (README, 6.4)."""
    archivo = None
    if soporte is not None:
        contenido = await leer_limitado(soporte, deps.archivo_max_bytes)
        archivo = Soporte(soporte.filename or "soporte", contenido, deps.archivo_max_bytes)
    pago = await anulaciones_cartera.anular_pago(
        uow,
        deps.almacen,
        deps.notificaciones,
        deps.avisos,
        deps.reloj,
        deps.hoy(),
        contexto,
        pago_id,
        anulaciones_cartera.DatosAnulacionPago(motivo, devolucion_fecha, archivo),
    )
    return PagoCuotaSalida.desde(pago)


@router.get("/cartera/pagos/{pago_id}/soporte-anulacion", response_model=DescargaSalida)
async def soporte_anulacion(
    pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await anulaciones_cartera.url_soporte(uow, deps.almacen, contexto, pago_id)
    )


@router.get("/cartera/pagos/{pago_id}/recibo", response_model=DescargaSalida)
async def recibo(pago_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    documento = await documentos_pdf.ultimo_de(
        uow, contexto, TipoDocumentoGenerado.RECIBO_PAGO, pago_id
    )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


# -- bandeja de pagos por revisar y extractos -----


@router.get("/cartera/bandeja", response_model=list[PagoEnRevisionSalida])
async def bandeja(uow: Uow, contexto: LecturaCartera) -> list[PagoEnRevisionSalida]:
    """La administración aprueba o rechaza; los órganos de control la consultan en lectura."""
    return [PagoEnRevisionSalida.desde(p) for p in await extractos.bandeja(uow, contexto)]


@router.post("/cartera/pagos/{pago_id}/aprobacion", response_model=PagoCuotaSalida)
async def aprobar_pago(
    pago_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: AprobarPagoEntrada
) -> PagoCuotaSalida:
    pago = await pagos_cuota.aprobar_pago(
        uow, deps.reloj, deps.avisos, deps.hoy(), contexto, pago_id, entrada.movimiento_id
    )
    return PagoCuotaSalida.desde(pago)


@router.post("/cartera/pagos/{pago_id}/rechazo", response_model=PagoCuotaSalida)
async def rechazar_pago(
    pago_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: RechazoEntrada
) -> PagoCuotaSalida:
    pago = await pagos_cuota.rechazar_pago(
        uow, deps.reloj, deps.avisos, contexto, pago_id, entrada.observacion
    )
    return PagoCuotaSalida.desde(pago)


@router.get("/cartera/conciliacion-parqueadero", response_model=list[PagoLlaveParqueaderoSalida])
async def bandeja_parqueadero(
    uow: Uow, deps: Deps, contexto: SoloAdmin
) -> list[PagoLlaveParqueaderoSalida]:
    """Pagos de parqueadero por llave Bre-B por cruzar con el extracto (Fase 4)."""
    pendientes = await conciliacion_parqueadero.bandeja(uow, contexto, deps.zona_horaria)
    return [PagoLlaveParqueaderoSalida.desde(p) for p in pendientes]


@router.post("/cartera/conciliacion-parqueadero/{pago_id}", response_model=PagoSalida)
async def conciliar_pago_parqueadero(
    pago_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: ConciliacionParqueaderoEntrada,
) -> PagoSalida:
    pago = await conciliacion_parqueadero.conciliar(
        uow, deps.reloj, contexto, pago_id, entrada.movimiento_id
    )
    return PagoSalida.desde(pago)


@router.post("/cartera/conciliacion-parqueadero/{pago_id}/rechazo", response_model=PagoSalida)
async def rechazar_pago_parqueadero(
    pago_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: RechazoPagoParqueaderoEntrada,
) -> PagoSalida:
    """La transferencia no llegó: el pago se rechaza y el cobro vuelve a quedar pendiente."""
    pago = await conciliacion_parqueadero.rechazar(
        uow, deps.reloj, contexto, pago_id, entrada.motivo
    )
    return PagoSalida.desde(pago)


@router.post("/cartera/extractos", response_model=ResultadoImportacionSalida, status_code=201)
async def importar_extracto(
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    archivo: Annotated[UploadFile, File()],
    formato: Annotated[FormatoExtracto, Form()],
    banco: Annotated[str, Form(min_length=1, max_length=80)],
    columna_fecha: Annotated[str | None, Form(alias="columnaFecha", max_length=80)] = None,
    columna_valor: Annotated[str | None, Form(alias="columnaValor", max_length=80)] = None,
    columna_descripcion: Annotated[
        str | None, Form(alias="columnaDescripcion", max_length=80)
    ] = None,
    columna_referencia: Annotated[
        str | None, Form(alias="columnaReferencia", max_length=80)
    ] = None,
    columna_debito: Annotated[str | None, Form(alias="columnaDebito", max_length=80)] = None,
) -> ResultadoImportacionSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    mapeo = (
        MapeoColumnas(
            fecha=columna_fecha,
            valor=columna_valor,
            descripcion=columna_descripcion,
            referencia=columna_referencia,
            debito=columna_debito,
        )
        if columna_fecha and columna_valor
        else None
    )
    resultado = await extractos.importar(
        uow,
        deps.almacen,
        deps.reloj,
        deps.avisos,
        deps.hoy(),
        contexto,
        formato,
        banco,
        archivo.filename or "extracto",
        contenido,
        deps.archivo_max_bytes,
        mapeo,
    )
    return ResultadoImportacionSalida.desde(resultado)


@router.get("/cartera/extractos", response_model=list[ImportacionExtractoSalida])
async def importaciones(uow: Uow, contexto: Contexto) -> list[ImportacionExtractoSalida]:
    return [
        ImportacionExtractoSalida.desde(i) for i in await extractos.importaciones(uow, contexto)
    ]


@router.get("/cartera/movimientos", response_model=list[MovimientoSalida])
async def movimientos(
    uow: Uow, contexto: Contexto, pendientes: bool = True
) -> list[MovimientoSalida]:
    return [
        MovimientoSalida.desde(m) for m in await extractos.movimientos(uow, contexto, pendientes)
    ]


# -- fondo de imprevistos -----


@router.get("/cartera/fondo", response_model=FondoSalida)
async def fondo(uow: Uow, contexto: Contexto) -> FondoSalida:
    saldo, lista = await cartera.movimientos_fondo(uow, contexto)
    return FondoSalida(saldo=saldo, movimientos=[MovimientoFondoSalida.desde(m) for m in lista])


@router.post("/cartera/fondo/movimientos", response_model=MovimientoFondoSalida, status_code=201)
async def registrar_movimiento_fondo(
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    tipo: Annotated[TipoMovimientoFondo, Form()],
    valor: Annotated[int, Form()],
    fecha: Annotated[date, Form()],
    descripcion: Annotated[str, Form(min_length=3, max_length=500)],
    acta_documento_id: Annotated[UUID | None, Form(alias="actaDocumentoId")] = None,
    soporte: Annotated[UploadFile | None, File()] = None,
) -> MovimientoFondoSalida:
    soporte_id = None
    if soporte is not None:
        contenido = await leer_limitado(soporte, deps.archivo_max_bytes)
        archivo = await guardar_archivo(
            uow,
            deps.almacen,
            contexto.conjunto_id,
            contexto.usuario.id,
            "fondo",
            soporte.filename or "soporte",
            contenido,
            PDF_O_IMAGEN,
            deps.archivo_max_bytes,
            # Soporte contable del fondo: se guarda tal como se recibió.
            conservar_original=True,
        )
        soporte_id = archivo.id
    movimiento = await cartera.registrar_movimiento_fondo(
        uow,
        deps.reloj,
        contexto,
        tipo,
        valor,
        fecha,
        descripcion,
        acta_documento_id,
        soporte_id,
        deps.hoy(),
    )
    return MovimientoFondoSalida.desde(movimiento)


# -- certificados -----


@router.post("/cartera/certificados", response_model=CertificadoSalida, status_code=201)
async def solicitar_certificado(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: SolicitudCertificadoEntrada
) -> CertificadoSalida:
    certificado = await certificados.solicitar(
        uow, deps.reloj, deps.notificaciones, contexto, entrada.unidad_id, entrada.tipo
    )
    return CertificadoSalida.desde(certificado)


@router.get("/cartera/certificados", response_model=list[CertificadoSalida])
async def listar_certificados(
    uow: Uow, contexto: Contexto, estado: EstadoCertificado | None = None
) -> list[CertificadoSalida]:
    return [CertificadoSalida.desde(c) for c in await certificados.listar(uow, contexto, estado)]


@router.post("/cartera/certificados/{certificado_id}/aprobacion", response_model=CertificadoSalida)
async def aprobar_certificado(
    certificado_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> CertificadoSalida:
    certificado = await certificados.aprobar(uow, deps.reloj, deps.hoy(), contexto, certificado_id)
    return CertificadoSalida.desde(certificado)


@router.post("/cartera/certificados/{certificado_id}/rechazo", response_model=CertificadoSalida)
async def rechazar_certificado(
    certificado_id: UUID, uow: Uow, contexto: SoloAdmin, entrada: MotivoCertificadoEntrada
) -> CertificadoSalida:
    certificado = await certificados.rechazar(uow, contexto, certificado_id, entrada.motivo)
    return CertificadoSalida.desde(certificado)


@router.post("/cartera/certificados/{certificado_id}/anulacion", response_model=CertificadoSalida)
async def anular_certificado(
    certificado_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    entrada: MotivoCertificadoEntrada,
) -> CertificadoSalida:
    certificado = await certificados.anular(
        uow, deps.reloj, deps.avisos, contexto, certificado_id, entrada.motivo
    )
    return CertificadoSalida.desde(certificado)


@router.get("/cartera/certificados/{certificado_id}/pdf", response_model=DescargaSalida)
async def pdf_certificado(
    certificado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    certificado = await certificados.obtener(uow, contexto, certificado_id)
    documento = await documentos_pdf.ultimo_de(
        uow, contexto, _DOCUMENTO_CERTIFICADO[certificado.tipo], certificado_id
    )
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


# -- documentos y evidencias de envío -----


@router.get("/cartera/documentos", response_model=list[DocumentoGeneradoSalida])
async def listar_documentos(
    uow: Uow, contexto: Contexto, tipo: TipoDocumentoGenerado | None = None
) -> list[DocumentoGeneradoSalida]:
    lista = await documentos_pdf.listar_con_envios(uow, contexto, tipo)
    return [DocumentoGeneradoSalida.con_envios(d) for d in lista]


@router.get("/cartera/documentos/{documento_id}/descarga", response_model=DescargaSalida)
async def descargar_documento(
    documento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    documento = await documentos_pdf.documento_visible(uow, contexto, documento_id)
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, documento))


@router.post("/cartera/documentos/{documento_id}/reenvio", status_code=202)
async def reenviar_documento(documento_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin) -> None:
    await documentos_pdf.reenviar(uow, deps.reloj, contexto, documento_id)


# -- tasas de referencia (SUPER_ADMIN) -----


@router.get("/plataforma/tasas-referencia", response_model=list[TasaReferenciaSalida])
async def listar_tasas(uow: Uow, _: SuperAdmin) -> list[TasaReferenciaSalida]:
    return [TasaReferenciaSalida.desde(t) for t in await cartera.tasas_referencia(uow)]


@router.post("/plataforma/tasas-referencia", response_model=TasaReferenciaSalida, status_code=201)
async def registrar_tasa(
    uow: Uow, deps: Deps, super_admin: SuperAdmin, entrada: TasaReferenciaEntrada
) -> TasaReferenciaSalida:
    tasa = await cartera.registrar_tasa_referencia(
        uow,
        deps.avisos,
        NuevaTasaReferencia(
            vigente_desde=entrada.vigente_desde,
            vigente_hasta=entrada.vigente_hasta,
            interes_bancario_corriente_ea=entrada.interes_bancario_corriente_ea,
            tasa_usura_ea=entrada.tasa_usura_ea,
            fuente=entrada.fuente,
            registrada_por_id=super_admin.id,
        ),
    )
    return TasaReferenciaSalida.desde(tasa)


# -- verificación pública -----


@publico.get("/publico/certificados/{codigo}", response_model=VerificacionSalida)
async def verificar_certificado(codigo: str, uow: Uow, deps: Deps) -> VerificacionSalida:
    return VerificacionSalida.desde(await certificados.verificar(uow, deps.hoy(), codigo[:32]))
