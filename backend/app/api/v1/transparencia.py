"""Egresos con aprobación del consejo, alertas de control, propietarios auditores, hallazgos y
registro de accesos a datos sensibles (Fase 7)."""

from datetime import date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.cartera import MovimientoSalida, Periodo
from app.api.schemas.registros import DescargaSalida
from app.api.schemas.transparencia import (
    AccesoSensibleSalida,
    AceptacionTurnoEntrada,
    AlertaSalida,
    CategoriaEgresoSalida,
    CompromisoAuditoriaSalida,
    DetalleEgresoSalida,
    DetalleHallazgoSalida,
    EgresoSalida,
    HallazgoEntrada,
    HallazgoSalida,
    InformeEntrada,
    InscripcionEntrada,
    InscripcionSalida,
    LigarDebitoEntrada,
    MotivoEntrada,
    TurnoSalida,
    VotoEgresoEntrada,
)
from app.application import accesos_sensibles, alertas, auditores, egresos, hallazgos
from app.application.egresos import DatosPago
from app.domain.enums import EstadoEgreso, MedioPagoEgreso, TipoAlertaControl
from app.domain.transparencia import DatosEgreso

router = APIRouter(tags=["transparencia"])


async def _archivo(archivo: UploadFile, max_bytes: int) -> tuple[str, bytes]:
    return archivo.filename or "documento.pdf", await leer_limitado(archivo, max_bytes)


# -- egresos ---------------------------------------------------------------------------------


@router.get("/egresos/categorias", response_model=list[CategoriaEgresoSalida])
async def categorias(uow: Uow, contexto: Contexto) -> list[CategoriaEgresoSalida]:
    return [CategoriaEgresoSalida.desde(c) for c in await egresos.categorias(uow, contexto)]


@router.get("/egresos/debitos", response_model=list[MovimientoSalida])
async def debitos_pendientes(uow: Uow, contexto: Contexto) -> list[MovimientoSalida]:
    return [MovimientoSalida.desde(m) for m in await egresos.debitos_pendientes(uow, contexto)]


@router.get("/egresos", response_model=list[EgresoSalida])
async def listar(
    uow: Uow,
    contexto: Contexto,
    estado: Annotated[list[EstadoEgreso] | None, Query()] = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[EgresoSalida]:
    estados = frozenset(estado) if estado else None
    return [
        EgresoSalida.desde(e) for e in await egresos.listar(uow, contexto, estados, desde, hasta)
    ]


@router.post("/egresos", response_model=EgresoSalida, status_code=201)
async def registrar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha: Annotated[date, Form()],
    categoria_id: Annotated[UUID, Form(alias="categoriaId")],
    proveedor_id: Annotated[UUID, Form(alias="proveedorId")],
    descripcion: Annotated[str, Form(min_length=1, max_length=1000)],
    valor: Annotated[int, Form(gt=0)],
    medio_pago: Annotated[MedioPagoEgreso, Form(alias="medioPago")],
    soporte: Annotated[UploadFile, File()],
    contrato_id: Annotated[UUID | None, Form(alias="contratoId")] = None,
) -> EgresoSalida:
    datos = DatosEgreso(
        fecha=fecha,
        categoria_id=categoria_id,
        proveedor_id=proveedor_id,
        contrato_id=contrato_id,
        descripcion=descripcion,
        valor=valor,
        medio_pago=medio_pago,
    )
    egreso = await egresos.registrar(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        datos,
        await _archivo(soporte, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return EgresoSalida.desde(egreso)


@router.get("/egresos/{egreso_id}", response_model=DetalleEgresoSalida)
async def detalle(egreso_id: UUID, uow: Uow, contexto: Contexto) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(await egresos.detalle(uow, contexto, egreso_id))


@router.post("/egresos/{egreso_id}/envio", response_model=DetalleEgresoSalida)
async def enviar(egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.enviar(uow, deps.notificaciones, contexto, egreso_id, deps.reloj.ahora())
    )


@router.post("/egresos/{egreso_id}/votos", response_model=DetalleEgresoSalida)
async def votar(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: VotoEgresoEntrada
) -> DetalleEgresoSalida:
    resultado = await egresos.votar(
        uow,
        deps.notificaciones,
        contexto,
        egreso_id,
        entrada.decision,
        entrada.comentario,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/pago", response_model=DetalleEgresoSalida)
async def pagar(
    egreso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    comprobante: Annotated[UploadFile, File()],
    movimiento_id: Annotated[UUID | None, Form(alias="movimientoId")] = None,
    retenciones: Annotated[int, Form(ge=0)] = 0,
) -> DetalleEgresoSalida:
    resultado = await egresos.pagar(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        egreso_id,
        DatosPago(
            fecha_pago=fecha_pago, movimiento_bancario_id=movimiento_id, retenciones=retenciones
        ),
        await _archivo(comprobante, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
        deps.zona_horaria,
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/pago-urgente", response_model=DetalleEgresoSalida)
async def pagar_urgente(
    egreso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    motivo: Annotated[str, Form(min_length=1, max_length=1000)],
    fecha_pago: Annotated[date, Form(alias="fechaPago")],
    comprobante: Annotated[UploadFile, File()],
    movimiento_id: Annotated[UUID | None, Form(alias="movimientoId")] = None,
    retenciones: Annotated[int, Form(ge=0)] = 0,
) -> DetalleEgresoSalida:
    resultado = await egresos.pagar_urgente(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        egreso_id,
        motivo,
        DatosPago(
            fecha_pago=fecha_pago, movimiento_bancario_id=movimiento_id, retenciones=retenciones
        ),
        await _archivo(comprobante, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleEgresoSalida.desde(resultado)


@router.post("/egresos/{egreso_id}/debito", response_model=DetalleEgresoSalida)
async def ligar_debito(
    egreso_id: UUID, uow: Uow, contexto: Contexto, entrada: LigarDebitoEntrada
) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.ligar_movimiento(uow, contexto, egreso_id, entrada.movimiento_id)
    )


@router.post("/egresos/{egreso_id}/anulacion", response_model=DetalleEgresoSalida)
async def anular(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: MotivoEntrada
) -> DetalleEgresoSalida:
    return DetalleEgresoSalida.desde(
        await egresos.anular(uow, contexto, egreso_id, entrada.motivo, deps.reloj.ahora())
    )


@router.get("/egresos/{egreso_id}/soporte", response_model=DescargaSalida)
async def soporte(egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await egresos.url_archivo(uow, deps.almacen, contexto, egreso_id, comprobante=False)
    )


@router.get("/egresos/{egreso_id}/comprobante", response_model=DescargaSalida)
async def comprobante_pago(
    egreso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await egresos.url_archivo(uow, deps.almacen, contexto, egreso_id, comprobante=True)
    )


# -- alertas de control ----------------------------------------------------------------------


@router.get("/alertas", response_model=list[AlertaSalida])
async def listar_alertas(
    uow: Uow,
    contexto: Contexto,
    tipo: TipoAlertaControl | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[AlertaSalida]:
    return [AlertaSalida.desde(a) for a in await alertas.listar(uow, contexto, tipo, desde, hasta)]


# -- propietarios auditores ------------------------------------------------------------------


@router.get("/auditoria/inscripciones", response_model=list[InscripcionSalida])
async def inscripciones(uow: Uow, contexto: Contexto) -> list[InscripcionSalida]:
    return [InscripcionSalida.desde(i) for i in await auditores.inscripciones(uow, contexto)]


@router.post("/auditoria/inscripciones", response_model=InscripcionSalida, status_code=201)
async def inscribirse(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: InscripcionEntrada
) -> InscripcionSalida:
    return InscripcionSalida.desde(
        await auditores.inscribirse(uow, contexto, entrada.unidad_id, deps.reloj.ahora())
    )


@router.delete("/auditoria/inscripciones/mia", status_code=204)
async def retirarse(uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    await auditores.retirarse(uow, contexto, deps.reloj.ahora())
    return Response(status_code=204)


@router.get("/auditoria/compromisos", response_model=list[CompromisoAuditoriaSalida])
async def compromisos_sorteo(
    uow: Uow, contexto: Contexto, periodo: Periodo | None = None
) -> list[CompromisoAuditoriaSalida]:
    """Compromisos previos del sorteo de auditores: el hash antes del sorteo y la semilla
    revelada con su verificación después."""
    return [
        CompromisoAuditoriaSalida.desde(c)
        for c in await auditores.compromisos(uow, contexto, periodo)
    ]


@router.post(
    "/auditoria/compromisos/{compromiso_id}/anulacion", response_model=CompromisoAuditoriaSalida
)
async def anular_compromiso_sorteo(
    compromiso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: MotivoEntrada
) -> CompromisoAuditoriaSalida:
    """Anula el compromiso publicado (administración o consejo); la siguiente corrida de la
    tarea publica uno nuevo con la lista de elegibles de ese momento."""
    compromiso = await auditores.anular_compromiso(
        uow, contexto, compromiso_id, entrada.motivo, deps.reloj.ahora()
    )
    return CompromisoAuditoriaSalida.desde(auditores.verificar(compromiso, None))


@router.get("/auditoria/turnos", response_model=list[TurnoSalida])
async def turnos(uow: Uow, contexto: Contexto, periodo: Periodo | None = None) -> list[TurnoSalida]:
    return [TurnoSalida.desde(t) for t in await auditores.turnos(uow, contexto, periodo)]


@router.post("/auditoria/turnos/{turno_id}/aceptacion", response_model=TurnoSalida)
async def aceptar_turno(
    turno_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: AceptacionTurnoEntrada
) -> TurnoSalida:
    turno = await auditores.aceptar(
        uow,
        deps.notificaciones,
        contexto,
        turno_id,
        entrada.acepta_confidencialidad,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return TurnoSalida.desde(turno)


@router.post("/auditoria/turnos/{turno_id}/rechazo", response_model=TurnoSalida)
async def declinar_turno(turno_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> TurnoSalida:
    turno = await auditores.declinar(
        uow, deps.notificaciones, contexto, turno_id, deps.hoy(), deps.reloj.ahora()
    )
    return TurnoSalida.desde(turno)


@router.post("/auditoria/turnos/{turno_id}/cierre", response_model=TurnoSalida)
async def cerrar_turno(
    turno_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: InformeEntrada
) -> TurnoSalida:
    turno = await auditores.cerrar(
        uow,
        deps.notificaciones,
        contexto,
        turno_id,
        entrada.informe,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return TurnoSalida.desde(turno)


# -- hallazgos -------------------------------------------------------------------------------


@router.get("/auditoria/hallazgos", response_model=list[HallazgoSalida])
async def listar_hallazgos(
    uow: Uow, contexto: Contexto, desde: date | None = None, hasta: date | None = None
) -> list[HallazgoSalida]:
    return [HallazgoSalida.desde(h) for h in await hallazgos.listar(uow, contexto, desde, hasta)]


@router.post("/auditoria/hallazgos", response_model=HallazgoSalida, status_code=201)
async def crear_hallazgo(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: HallazgoEntrada
) -> HallazgoSalida:
    hallazgo = await hallazgos.crear(
        uow,
        deps.notificaciones,
        contexto,
        entrada.titulo,
        entrada.descripcion,
        entrada.severidad,
        entrada.evidencias_dominio(),
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return HallazgoSalida.desde(hallazgo)


@router.get("/auditoria/hallazgos/{hallazgo_id}", response_model=DetalleHallazgoSalida)
async def detalle_hallazgo(
    hallazgo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleHallazgoSalida:
    return DetalleHallazgoSalida.desde(
        await hallazgos.detalle(uow, contexto, hallazgo_id, deps.hoy())
    )


@router.post("/auditoria/hallazgos/{hallazgo_id}/respuestas", response_model=DetalleHallazgoSalida)
async def responder_hallazgo(
    hallazgo_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    mensaje: Annotated[str, Form(min_length=1, max_length=20_000)],
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> DetalleHallazgoSalida:
    archivo = (
        await _archivo(adjunto, deps.archivo_max_bytes)
        if adjunto is not None and adjunto.filename
        else None
    )
    resultado = await hallazgos.responder(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        hallazgo_id,
        mensaje,
        archivo,
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return DetalleHallazgoSalida.desde(resultado)


@router.post("/auditoria/hallazgos/{hallazgo_id}/publicacion", response_model=DetalleHallazgoSalida)
async def publicar_hallazgo(
    hallazgo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleHallazgoSalida:
    return DetalleHallazgoSalida.desde(
        await hallazgos.publicar(uow, contexto, hallazgo_id, deps.hoy(), deps.reloj.ahora())
    )


@router.post("/auditoria/hallazgos/{hallazgo_id}/cierre", response_model=DetalleHallazgoSalida)
async def cerrar_hallazgo(
    hallazgo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleHallazgoSalida:
    return DetalleHallazgoSalida.desde(
        await hallazgos.cerrar(uow, contexto, hallazgo_id, deps.hoy(), deps.reloj.ahora())
    )


@router.get(
    "/auditoria/hallazgos/{hallazgo_id}/respuestas/{respuesta_id}/adjunto",
    response_model=DescargaSalida,
)
async def adjunto_respuesta(
    hallazgo_id: UUID, respuesta_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await hallazgos.url_adjunto(uow, deps.almacen, contexto, hallazgo_id, respuesta_id)
    )


# -- accesos a datos sensibles ---------------------------------------------------------------


@router.get("/auditoria/accesos", response_model=list[AccesoSensibleSalida])
async def accesos(
    uow: Uow, deps: Deps, contexto: Contexto, desde: date, hasta: date
) -> list[AccesoSensibleSalida]:
    zona = deps.zona_horaria
    inicio = datetime.combine(desde, time.min, zona)
    fin = datetime.combine(hasta + timedelta(days=1), time.min, zona)
    return [
        AccesoSensibleSalida.desde(a)
        for a in await accesos_sensibles.listar(uow, contexto, inicio, fin)
    ]
