"""Convivencia, proveedores, contratos, pólizas, mantenimientos y tablero de indicadores."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.gestion import (
    ActivoEntrada,
    ActivoSalida,
    ConductaSalida,
    ContratoSalida,
    DecisionAsambleaEntrada,
    EjecucionSalida,
    ExpedienteSalida,
    PlanEntrada,
    PlanSalida,
    PolizaSalida,
    ProcesoEntrada,
    ProcesoSalida,
    ProveedorEntrada,
    ProveedorSalida,
    RestriccionSalida,
    TableroSalida,
    TextoEntrada,
    VotoSancionEntrada,
)
from app.api.schemas.registros import DescargaSalida
from app.application import convivencia, documentos_pdf, mantenimientos, tablero
from app.domain.comunidad import (
    DatosActivo,
    DatosContrato,
    DatosPlan,
    DatosPoliza,
    DatosProveedor,
)
from app.domain.enums import EstadoSancion, TipoDocumentoGenerado, TipoPoliza

router = APIRouter(tags=["gestion"])

_DOCUMENTOS_PROCESO = {
    "citacion": TipoDocumentoGenerado.CITACION_DESCARGOS,
    "decision": TipoDocumentoGenerado.DECISION_SANCION,
}


async def _archivo(archivo: UploadFile | None, max_bytes: int) -> tuple[str, bytes] | None:
    if archivo is None or not archivo.filename:
        return None
    return archivo.filename, await leer_limitado(archivo, max_bytes)


async def _obligatorio(archivo: UploadFile, max_bytes: int) -> tuple[str, bytes]:
    return archivo.filename or "documento.pdf", await leer_limitado(archivo, max_bytes)


# -- tablero ---------------------------------------------------------------------------------


@router.get("/tablero", response_model=TableroSalida)
async def indicadores(uow: Uow, deps: Deps, contexto: Contexto) -> TableroSalida:
    return TableroSalida.desde(await tablero.indicadores(uow, contexto, deps.ahora_local()))


# -- convivencia -----------------------------------------------------------------------------


@router.get("/convivencia/conductas", response_model=list[ConductaSalida])
async def conductas(uow: Uow, contexto: Contexto) -> list[ConductaSalida]:
    return [ConductaSalida.desde(c) for c in await convivencia.conductas(uow, contexto)]


@router.get("/convivencia/restricciones", response_model=list[RestriccionSalida])
async def restricciones(uow: Uow, contexto: Contexto, deps: Deps) -> list[RestriccionSalida]:
    """Restricciones de zonas comunes vigentes o por empezar (Art. 59 num. 3)."""
    return [
        RestriccionSalida.desde_proceso(p)
        for p in await convivencia.restricciones(uow, contexto, deps.hoy())
    ]


@router.get("/convivencia/procesos", response_model=list[ProcesoSalida])
async def procesos(
    uow: Uow, contexto: Contexto, estado: EstadoSancion | None = None
) -> list[ProcesoSalida]:
    return [ProcesoSalida.desde(p) for p in await convivencia.listar(uow, contexto, estado)]


@router.post("/convivencia/procesos", response_model=ProcesoSalida, status_code=201)
async def abrir_proceso(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: ProcesoEntrada
) -> ProcesoSalida:
    proceso = await convivencia.abrir(
        uow,
        contexto,
        entrada.unidad_id,
        entrada.conducta_id,
        entrada.hechos,
        entrada.origen,
        entrada.pqrs_id,
        # Hora local: el año del radicado es el del conjunto, no el de UTC.
        deps.ahora_local(),
    )
    return ProcesoSalida.desde(proceso)


@router.get("/convivencia/procesos/{proceso_id}", response_model=ExpedienteSalida)
async def expediente(proceso_id: UUID, uow: Uow, contexto: Contexto) -> ExpedienteSalida:
    return ExpedienteSalida.desde(await convivencia.expediente(uow, contexto, proceso_id))


@router.post("/convivencia/procesos/{proceso_id}/citacion", response_model=ExpedienteSalida)
async def citar(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: TextoEntrada
) -> ExpedienteSalida:
    resultado = await convivencia.citar(
        uow,
        deps.notificaciones,
        contexto,
        proceso_id,
        entrada.texto,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/descargos", response_model=ExpedienteSalida)
async def descargos(
    proceso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    texto: Annotated[str, Form(min_length=1, max_length=20_000)],
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> ExpedienteSalida:
    resultado = await convivencia.presentar_descargos(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        proceso_id,
        texto,
        await _archivo(adjunto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/decision", response_model=ExpedienteSalida)
async def pasar_a_decision(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> ExpedienteSalida:
    resultado = await convivencia.pasar_a_decision(
        uow, deps.notificaciones, contexto, proceso_id, deps.hoy(), deps.reloj.ahora()
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/pruebas", response_model=ExpedienteSalida)
async def prueba(
    proceso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    texto: Annotated[str, Form(min_length=1, max_length=20_000)],
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> ExpedienteSalida:
    resultado = await convivencia.agregar_prueba(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        proceso_id,
        texto,
        await _archivo(adjunto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/votos", response_model=ExpedienteSalida)
async def votar(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: VotoSancionEntrada
) -> ExpedienteSalida:
    resultado = await convivencia.votar(
        uow,
        deps.notificaciones,
        contexto,
        proceso_id,
        entrada.sancionar,
        entrada.comentario,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post(
    "/convivencia/procesos/{proceso_id}/decision-asamblea", response_model=ExpedienteSalida
)
async def decision_asamblea(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: DecisionAsambleaEntrada
) -> ExpedienteSalida:
    resultado = await convivencia.registrar_decision_asamblea(
        uow,
        deps.notificaciones,
        contexto,
        proceso_id,
        entrada.sancionar,
        entrada.texto,
        entrada.acta_documento_id,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/recurso", response_model=ExpedienteSalida)
async def recurso(
    proceso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    texto: Annotated[str, Form(min_length=1, max_length=20_000)],
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> ExpedienteSalida:
    resultado = await convivencia.interponer_recurso(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        proceso_id,
        texto,
        await _archivo(adjunto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/archivo", response_model=ExpedienteSalida)
async def archivar(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: TextoEntrada
) -> ExpedienteSalida:
    resultado = await convivencia.archivar(
        uow, contexto, proceso_id, entrada.texto, deps.reloj.ahora(), deps.notificaciones
    )
    return ExpedienteSalida.desde(resultado)


@router.post("/convivencia/procesos/{proceso_id}/reapertura", response_model=ExpedienteSalida)
async def reabrir_votacion(
    proceso_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: TextoEntrada
) -> ExpedienteSalida:
    """Proceso pendiente de instancia: reabre la votación del consejo (con motivo)."""
    resultado = await convivencia.reabrir_votacion(
        uow, deps.notificaciones, contexto, proceso_id, entrada.texto, deps.reloj.ahora()
    )
    return ExpedienteSalida.desde(resultado)


@router.post(
    "/convivencia/procesos/{proceso_id}/remision-asamblea", response_model=ExpedienteSalida
)
async def remitir_a_asamblea(
    proceso_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    sancionar: Annotated[bool, Form()],
    fecha_asamblea: Annotated[date, Form(alias="fechaAsamblea")],
    motivo: Annotated[str, Form(min_length=1, max_length=5000)],
    texto: Annotated[str, Form(min_length=1, max_length=20_000)],
    acta: Annotated[UploadFile, File()],
    valor_multa: Annotated[int | None, Form(alias="valorMulta", ge=0)] = None,
    dias_restriccion: Annotated[int | None, Form(alias="diasRestriccion", ge=0, le=365)] = None,
) -> ExpedienteSalida:
    """Proceso pendiente de instancia: registra lo que decidió la asamblea, con el acta."""
    resultado = await convivencia.remitir_a_asamblea(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        proceso_id,
        convivencia.DecisionRemitida(
            sancionar=sancionar,
            fecha_asamblea=fecha_asamblea,
            motivo=motivo,
            texto=texto,
            valor_multa=valor_multa,
            dias_restriccion=dias_restriccion,
        ),
        await _obligatorio(acta, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.ahora_local(),
    )
    return ExpedienteSalida.desde(resultado)


@router.get(
    "/convivencia/procesos/{proceso_id}/actuaciones/{actuacion_id}/adjunto",
    response_model=DescargaSalida,
)
async def adjunto_actuacion(
    proceso_id: UUID, actuacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await convivencia.adjunto_actuacion(uow, deps.almacen, contexto, proceso_id, actuacion_id)
    return DescargaSalida(url=url)


@router.get("/convivencia/procesos/{proceso_id}/{documento}", response_model=DescargaSalida)
async def documento_proceso(
    proceso_id: UUID,
    documento: Literal["citacion", "decision"],
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> DescargaSalida:
    tipo = _DOCUMENTOS_PROCESO[documento]
    await convivencia.proceso_visible(uow, contexto, proceso_id)
    generado = await documentos_pdf.ultimo_de(uow, contexto, tipo, proceso_id)
    return DescargaSalida(url=await documentos_pdf.url_documento(uow, deps.almacen, generado))


# -- proveedores, contratos y pólizas --------------------------------------------------------


def _proveedor(entrada: ProveedorEntrada) -> DatosProveedor:
    return DatosProveedor(
        nombre=entrada.nombre, nit=entrada.nit, contacto=entrada.contacto, activo=entrada.activo
    )


@router.get("/proveedores", response_model=list[ProveedorSalida])
async def proveedores(uow: Uow, contexto: Contexto) -> list[ProveedorSalida]:
    return [ProveedorSalida.desde(p) for p in await mantenimientos.proveedores(uow, contexto)]


@router.post("/proveedores", response_model=ProveedorSalida, status_code=201)
async def crear_proveedor(
    uow: Uow, contexto: Contexto, entrada: ProveedorEntrada
) -> ProveedorSalida:
    return ProveedorSalida.desde(
        await mantenimientos.crear_proveedor(uow, contexto, _proveedor(entrada))
    )


@router.put("/proveedores/{proveedor_id}", response_model=ProveedorSalida)
async def actualizar_proveedor(
    proveedor_id: UUID, uow: Uow, contexto: Contexto, entrada: ProveedorEntrada
) -> ProveedorSalida:
    return ProveedorSalida.desde(
        await mantenimientos.actualizar_proveedor(uow, contexto, proveedor_id, _proveedor(entrada))
    )


@router.get("/contratos", response_model=list[ContratoSalida])
async def contratos(uow: Uow, contexto: Contexto) -> list[ContratoSalida]:
    return [ContratoSalida.desde(c) for c in await mantenimientos.contratos(uow, contexto)]


@router.post("/contratos", response_model=ContratoSalida, status_code=201)
async def crear_contrato(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    proveedor_id: Annotated[UUID, Form(alias="proveedorId")],
    objeto: Annotated[str, Form(min_length=1, max_length=500)],
    inicio: Annotated[date, Form()],
    fin: Annotated[date, Form()],
    renovacion_automatica: Annotated[bool, Form(alias="renovacionAutomatica")],
    dias_alerta: Annotated[int, Form(alias="diasAlerta", ge=1, le=365)],
    documento: Annotated[UploadFile, File()],
    valor_mensual: Annotated[int | None, Form(alias="valorMensual", ge=0)] = None,
    cotizaciones: Annotated[int | None, Form(ge=0, le=20)] = None,
) -> ContratoSalida:
    datos = DatosContrato(
        proveedor_id=proveedor_id,
        objeto=objeto,
        valor_mensual=valor_mensual,
        inicio=inicio,
        fin=fin,
        renovacion_automatica=renovacion_automatica,
        dias_alerta=dias_alerta,
        cotizaciones=cotizaciones,
    )
    contrato = await mantenimientos.crear_contrato(
        uow,
        deps.almacen,
        contexto,
        datos,
        await _obligatorio(documento, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
    )
    return ContratoSalida.desde(contrato)


@router.post("/contratos/{contrato_id}/terminar", response_model=ContratoSalida)
async def terminar_contrato(
    contrato_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> ContratoSalida:
    return ContratoSalida.desde(
        await mantenimientos.terminar_contrato(uow, contexto, contrato_id, deps.reloj.ahora())
    )


@router.get("/contratos/{contrato_id}/documento", response_model=DescargaSalida)
async def documento_contrato(
    contrato_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await mantenimientos.documento_contrato(uow, deps.almacen, contexto, contrato_id)
    )


@router.get("/polizas", response_model=list[PolizaSalida])
async def polizas(uow: Uow, contexto: Contexto) -> list[PolizaSalida]:
    return [PolizaSalida.desde(p) for p in await mantenimientos.polizas(uow, contexto)]


@router.post("/polizas", response_model=PolizaSalida, status_code=201)
async def crear_poliza(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    tipo: Annotated[TipoPoliza, Form()],
    aseguradora: Annotated[str, Form(min_length=1, max_length=150)],
    numero: Annotated[str, Form(min_length=1, max_length=80)],
    valor_asegurado: Annotated[int, Form(alias="valorAsegurado", gt=0)],
    inicio: Annotated[date, Form()],
    vence: Annotated[date, Form()],
    documento: Annotated[UploadFile, File()],
    reemplaza_a_id: Annotated[UUID | None, Form(alias="reemplazaAId")] = None,
) -> PolizaSalida:
    datos = DatosPoliza(
        tipo=tipo,
        aseguradora=aseguradora,
        numero=numero,
        valor_asegurado=valor_asegurado,
        inicio=inicio,
        vence=vence,
        reemplaza_a_id=reemplaza_a_id,
    )
    poliza = await mantenimientos.crear_poliza(
        uow,
        deps.almacen,
        contexto,
        datos,
        await _obligatorio(documento, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
    )
    return PolizaSalida.desde(poliza)


@router.get("/polizas/{poliza_id}/documento", response_model=DescargaSalida)
async def documento_poliza(
    poliza_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await mantenimientos.documento_poliza(uow, deps.almacen, contexto, poliza_id)
    )


# -- mantenimientos --------------------------------------------------------------------------


def _activo(entrada: ActivoEntrada) -> DatosActivo:
    return DatosActivo(
        nombre=entrada.nombre,
        tipo=entrada.tipo,
        ubicacion=entrada.ubicacion,
        requiere_certificacion=entrada.requiere_certificacion,
        activo=entrada.activo,
    )


def _plan(entrada: PlanEntrada) -> DatosPlan:
    return DatosPlan(
        activo_id=entrada.activo_id,
        actividad=entrada.actividad,
        frecuencia_dias=entrada.frecuencia_dias,
        proveedor_id=entrada.proveedor_id,
        proxima_fecha=entrada.proxima_fecha,
        dias_alerta=entrada.dias_alerta,
        activo=entrada.activo,
    )


@router.get("/mantenimientos/activos", response_model=list[ActivoSalida])
async def activos(uow: Uow, contexto: Contexto) -> list[ActivoSalida]:
    return [ActivoSalida.desde(a) for a in await mantenimientos.activos(uow, contexto)]


@router.post("/mantenimientos/activos", response_model=ActivoSalida, status_code=201)
async def crear_activo(uow: Uow, contexto: Contexto, entrada: ActivoEntrada) -> ActivoSalida:
    return ActivoSalida.desde(await mantenimientos.crear_activo(uow, contexto, _activo(entrada)))


@router.put("/mantenimientos/activos/{activo_id}", response_model=ActivoSalida)
async def actualizar_activo(
    activo_id: UUID, uow: Uow, contexto: Contexto, entrada: ActivoEntrada
) -> ActivoSalida:
    return ActivoSalida.desde(
        await mantenimientos.actualizar_activo(
            uow, contexto, activo_id, _activo(entrada), entrada.motivo
        )
    )


@router.get("/mantenimientos/planes", response_model=list[PlanSalida])
async def planes(uow: Uow, contexto: Contexto) -> list[PlanSalida]:
    return [PlanSalida.desde(p) for p in await mantenimientos.planes(uow, contexto)]


@router.post("/mantenimientos/planes", response_model=PlanSalida, status_code=201)
async def crear_plan(uow: Uow, contexto: Contexto, entrada: PlanEntrada) -> PlanSalida:
    return PlanSalida.desde(await mantenimientos.crear_plan(uow, contexto, _plan(entrada)))


@router.put("/mantenimientos/planes/{plan_id}", response_model=PlanSalida)
async def actualizar_plan(
    plan_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: PlanEntrada
) -> PlanSalida:
    return PlanSalida.desde(
        await mantenimientos.actualizar_plan(
            uow,
            deps.notificaciones,
            contexto,
            plan_id,
            _plan(entrada),
            entrada.motivo,
            deps.hoy(),
        )
    )


@router.get("/mantenimientos/planes/{plan_id}/ejecuciones", response_model=list[EjecucionSalida])
async def ejecuciones(plan_id: UUID, uow: Uow, contexto: Contexto) -> list[EjecucionSalida]:
    return [
        EjecucionSalida.desde(e) for e in await mantenimientos.ejecuciones(uow, contexto, plan_id)
    ]


@router.post(
    "/mantenimientos/planes/{plan_id}/ejecuciones",
    response_model=EjecucionSalida,
    status_code=201,
)
async def registrar_ejecucion(
    plan_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    fecha: Annotated[date, Form()],
    proveedor_id: Annotated[UUID | None, Form(alias="proveedorId")] = None,
    observaciones: Annotated[str | None, Form(max_length=2000)] = None,
    certificado_vence: Annotated[date | None, Form(alias="certificadoVence")] = None,
    soporte: Annotated[UploadFile | None, File()] = None,
    certificado: Annotated[UploadFile | None, File()] = None,
) -> EjecucionSalida:
    ejecucion = await mantenimientos.registrar_ejecucion(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        plan_id,
        fecha,
        proveedor_id,
        observaciones,
        await _archivo(soporte, deps.archivo_max_bytes),
        await _archivo(certificado, deps.archivo_max_bytes),
        certificado_vence,
        deps.archivo_max_bytes,
        deps.hoy(),
        deps.reloj.ahora(),
    )
    return EjecucionSalida.desde(ejecucion)


@router.get(
    "/mantenimientos/planes/{plan_id}/ejecuciones/{ejecucion_id}/archivo",
    response_model=DescargaSalida,
)
async def archivo_ejecucion(
    plan_id: UUID,
    ejecucion_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    certificado: Annotated[bool, Query()] = False,
) -> DescargaSalida:
    url = await mantenimientos.archivo_ejecucion(
        uow, deps.almacen, contexto, plan_id, ejecucion_id, certificado
    )
    return DescargaSalida(url=url)
