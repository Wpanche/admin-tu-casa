"""Portería: buscador, validación de visitas, accesos, correspondencia y minuta.

Las respuestas para el guarda usan esquemas sin datos sensibles (sección 6.7).
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.porteria import (
    AccesoManualEntrada,
    AccesoSalida,
    AprobacionEnPorteriaEntrada,
    BusquedaCodigoEntrada,
    CorrespondenciaSalida,
    EntregaEntrada,
    FichaUnidadSalida,
    IngresoEntrada,
    MinutaSalida,
    ProtocoloEntrada,
    ResultadoBusquedaSalida,
    ResultadoCodigoSalida,
    VisitaPorteriaSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import porteria, visitas
from app.application.visitas import DatosVisitante
from app.domain.enums import CategoriaMinuta, EstadoCorrespondencia, TipoCorrespondencia
from app.domain.porteria import FiltroAccesos, FiltroMinuta

router = APIRouter(tags=["porteria"])

_NO_ENCONTRADA = {
    "codigo": "VISITA_NO_ENCONTRADA",
    "mensaje": "El código no corresponde a ninguna visita",
}


async def _foto(archivo: UploadFile | None, max_bytes: int) -> tuple[str, bytes] | None:
    if archivo is None or not archivo.filename:
        return None
    return archivo.filename, await leer_limitado(archivo, max_bytes)


# -- buscador ----------------------------------------------------------------------------


@router.get("/porteria/buscar", response_model=list[ResultadoBusquedaSalida])
async def buscar(
    uow: Uow, contexto: Contexto, q: Annotated[str, Query(max_length=40)]
) -> list[ResultadoBusquedaSalida]:
    return [ResultadoBusquedaSalida.desde(r) for r in await porteria.buscar(uow, contexto, q)]


@router.get("/porteria/unidades/{unidad_id}", response_model=FichaUnidadSalida)
async def ficha(unidad_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> FichaUnidadSalida:
    ficha = await porteria.ficha_unidad(uow, deps.reloj, contexto, unidad_id)
    return FichaUnidadSalida.desde(ficha, deps.reloj.ahora())


# -- visitas -----------------------------------------------------------------------------


@router.post(
    "/porteria/visitas/codigo",
    response_model=ResultadoCodigoSalida,
    responses={404: {"description": "Código inexistente (cuenta como intento fallido)"}},
)
async def buscar_por_codigo(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: BusquedaCodigoEntrada
) -> ResultadoCodigoSalida | JSONResponse:
    resultado = await visitas.buscar_por_codigo(
        uow, deps.reloj, contexto, entrada.valor, deps.porteria.intentos_por_minuto
    )
    if resultado.autorizacion is None or resultado.metodo is None:
        # Se responde sin lanzar error para que el intento fallido quede guardado.
        return JSONResponse(status_code=404, content=_NO_ENCONTRADA)
    return ResultadoCodigoSalida(
        visita=VisitaPorteriaSalida.desde(resultado.autorizacion, deps.reloj.ahora()),
        metodo=resultado.metodo,
    )


@router.get("/porteria/visitas", response_model=list[VisitaPorteriaSalida])
async def buscar_visitas(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    documento: Annotated[str | None, Query(max_length=30)] = None,
    unidad_id: UUID | None = None,
) -> list[VisitaPorteriaSalida]:
    ahora = deps.reloj.ahora()
    if documento is not None:
        encontradas = await visitas.buscar_por_documento(uow, deps.reloj, contexto, documento)
    elif unidad_id is not None:
        encontradas = await visitas.visitas_del_dia(uow, deps.reloj, contexto, unidad_id)
    else:
        return []
    return [VisitaPorteriaSalida.desde(v, ahora) for v in encontradas]


@router.post("/porteria/visitas", response_model=VisitaPorteriaSalida, status_code=201)
async def solicitar_aprobacion(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: AprobacionEnPorteriaEntrada
) -> VisitaPorteriaSalida:
    visita = await visitas.solicitar_aprobacion(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        entrada.unidad_id,
        DatosVisitante(
            nombre=entrada.nombre_visitante,
            documento=entrada.documento_visitante,
            telefono=entrada.telefono_visitante,
            placa=entrada.placa_vehiculo,
        ),
    )
    return VisitaPorteriaSalida.desde(visita, deps.reloj.ahora())


@router.get("/porteria/visitas/{visita_id}", response_model=VisitaPorteriaSalida)
async def visita(visita_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> VisitaPorteriaSalida:
    encontrada = await visitas.visita_en_porteria(uow, contexto, visita_id)
    return VisitaPorteriaSalida.desde(encontrada, deps.reloj.ahora())


@router.post("/porteria/visitas/{visita_id}/ingreso", response_model=AccesoSalida, status_code=201)
async def registrar_ingreso(
    visita_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: IngresoEntrada
) -> AccesoSalida:
    registro = await visitas.registrar_ingreso(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        visita_id,
        entrada.metodo,
        entrada.documento_verificado,
        entrada.observaciones,
    )
    return AccesoSalida.desde(registro)


@router.post(
    "/porteria/visitas/{visita_id}/protocolo", response_model=AccesoSalida, status_code=201
)
async def aplicar_protocolo(
    visita_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ProtocoloEntrada
) -> AccesoSalida:
    registro = await visitas.aplicar_protocolo(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        visita_id,
        entrada.documento_verificado,
        entrada.observaciones,
    )
    return AccesoSalida.desde(registro)


# -- accesos -----------------------------------------------------------------------------


@router.post("/porteria/accesos", response_model=AccesoSalida, status_code=201)
async def registrar_manual(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: AccesoManualEntrada
) -> AccesoSalida:
    registro = await visitas.registrar_manual(
        uow,
        deps.reloj,
        deps.notificaciones,
        contexto,
        entrada.unidad_id,
        entrada.tipo,
        entrada.nombre_persona,
        entrada.documento,
        entrada.placa,
        entrada.documento_verificado,
        entrada.observaciones,
    )
    return AccesoSalida.desde(registro)


@router.get("/porteria/accesos", response_model=list[AccesoSalida])
async def listar_accesos(
    uow: Uow,
    contexto: Contexto,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    unidad_id: UUID | None = None,
    abiertos: bool = False,
) -> list[AccesoSalida]:
    filtro = FiltroAccesos(desde=desde, hasta=hasta, unidad_id=unidad_id, solo_abiertos=abiertos)
    return [AccesoSalida.desde(r) for r in await visitas.accesos(uow, contexto, filtro)]


@router.post("/porteria/accesos/{registro_id}/salida", response_model=AccesoSalida)
async def registrar_salida(
    registro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> AccesoSalida:
    return AccesoSalida.desde(
        await visitas.registrar_salida(uow, deps.reloj, contexto, registro_id)
    )


# -- correspondencia ---------------------------------------------------------------------


@router.post("/correspondencia", response_model=CorrespondenciaSalida, status_code=201)
async def registrar_correspondencia(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    unidad_id: Annotated[UUID, Form(alias="unidadId")],
    tipo: Annotated[TipoCorrespondencia, Form()],
    remitente: Annotated[str | None, Form(max_length=200)] = None,
    foto: Annotated[UploadFile | None, File()] = None,
) -> CorrespondenciaSalida:
    registro = await porteria.registrar_correspondencia(
        uow,
        deps.reloj,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        unidad_id,
        tipo,
        remitente,
        await _foto(foto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
    )
    return CorrespondenciaSalida.desde(registro)


@router.get("/correspondencia", response_model=list[CorrespondenciaSalida])
async def listar_correspondencia(
    uow: Uow, contexto: Contexto, estado: EstadoCorrespondencia | None = None
) -> list[CorrespondenciaSalida]:
    return [
        CorrespondenciaSalida.desde(c)
        for c in await porteria.correspondencia(uow, contexto, estado)
    ]


@router.post("/correspondencia/{correspondencia_id}/entrega", response_model=CorrespondenciaSalida)
async def entregar(
    correspondencia_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: EntregaEntrada
) -> CorrespondenciaSalida:
    registro = await porteria.entregar_correspondencia(
        uow, deps.reloj, deps.notificaciones, contexto, correspondencia_id, entrada.recibido_por
    )
    return CorrespondenciaSalida.desde(registro)


@router.get("/correspondencia/{correspondencia_id}/foto", response_model=DescargaSalida)
async def foto_correspondencia(
    correspondencia_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await porteria.foto_correspondencia(uow, deps.almacen, contexto, correspondencia_id)
    return DescargaSalida(url=url)


# -- minuta ------------------------------------------------------------------------------


@router.post("/porteria/minuta", response_model=MinutaSalida, status_code=201)
async def anotar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    categoria: Annotated[CategoriaMinuta, Form()],
    descripcion: Annotated[str, Form(min_length=1, max_length=2000)],
    foto: Annotated[UploadFile | None, File()] = None,
) -> MinutaSalida:
    entrada = await porteria.anotar_minuta(
        uow,
        deps.reloj,
        deps.almacen,
        deps.imagenes,
        contexto,
        categoria,
        descripcion,
        await _foto(foto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
    )
    return MinutaSalida.desde(entrada)


@router.get("/porteria/minuta", response_model=list[MinutaSalida])
async def listar_minuta(
    uow: Uow,
    contexto: Contexto,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    categoria: CategoriaMinuta | None = None,
) -> list[MinutaSalida]:
    filtro = FiltroMinuta(desde=desde, hasta=hasta, categoria=categoria)
    return [MinutaSalida.desde(e) for e in await porteria.minuta(uow, contexto, filtro)]


@router.get("/porteria/minuta/{entrada_id}/foto", response_model=DescargaSalida)
async def foto_minuta(entrada_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(url=await porteria.foto_minuta(uow, deps.almacen, contexto, entrada_id))
