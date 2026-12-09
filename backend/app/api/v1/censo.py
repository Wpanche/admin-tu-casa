"""Censo de unidades: edición directa, torres e importación desde Excel o CSV."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Deps, Uow, requiere_roles
from app.api.schemas.configuracion import (
    ImportacionAplicadaSalida,
    ImportacionSalida,
    RenombradoSalida,
    RenombrarTorreEntrada,
    SolicitudSalida,
    TorreSalida,
    UnidadEdicionEntrada,
)
from app.api.schemas.esquemas import UnidadSalida
from app.application import unidades
from app.application.importacion import analizar_archivo, plantilla_unidades, propuestas_de
from app.core.errores import DatosInvalidos
from app.core.hojas import tipo_xlsx
from app.domain.entidades import ContextoConjunto
from app.domain.enums import Rol, TipoUnidad

router = APIRouter(tags=["censo"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]


@router.put("/unidades/{unidad_id}", response_model=UnidadSalida)
async def actualizar_unidad(
    unidad_id: UUID, uow: Uow, contexto: SoloAdmin, entrada: UnidadEdicionEntrada
) -> UnidadSalida:
    unidad = await unidades.actualizar_unidad(
        uow, contexto, unidad_id, entrada.torre_bloque, entrada.numero, entrada.tipo
    )
    return UnidadSalida.desde(unidad)


@router.get("/torres", response_model=list[TorreSalida])
async def listar_torres(uow: Uow, contexto: SoloAdmin) -> list[TorreSalida]:
    return [TorreSalida.desde(t) for t in await unidades.listar_torres(uow, contexto)]


@router.post("/torres/renombrar", response_model=RenombradoSalida)
async def renombrar_torre(
    uow: Uow, contexto: SoloAdmin, entrada: RenombrarTorreEntrada
) -> RenombradoSalida:
    cantidad = await unidades.renombrar_torre(uow, contexto, entrada.actual, entrada.nueva)
    return RenombradoSalida(unidades=cantidad)


@router.get(
    "/unidades/importacion/plantilla",
    response_class=Response,
    responses={200: {"content": {tipo_xlsx(): {}}}},
)
async def plantilla_importacion(uow: Uow, contexto: SoloAdmin) -> Response:
    """Plantilla de Excel con las unidades ya registradas, lista para completar."""
    unidades_conjunto = await uow.unidades.listar(contexto.conjunto_id)
    return Response(
        content=plantilla_unidades(unidades_conjunto),
        media_type=tipo_xlsx(),
        headers={"Content-Disposition": 'attachment; filename="plantilla-unidades.xlsx"'},
    )


@router.post("/unidades/importacion/vista-previa", response_model=ImportacionSalida)
async def vista_previa_importacion(
    uow: Uow, deps: Deps, contexto: SoloAdmin, archivo: Annotated[UploadFile, File()]
) -> ImportacionSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    existentes = await uow.unidades.listar(contexto.conjunto_id)
    return ImportacionSalida.desde(analizar_archivo(contenido, existentes))


@router.post("/unidades/importacion", response_model=ImportacionAplicadaSalida)
async def confirmar_importacion(
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    archivo: Annotated[UploadFile, File()],
    motivo: Annotated[str, Form(min_length=1, max_length=1000)],
) -> ImportacionAplicadaSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    analisis = analizar_archivo(contenido, await uow.unidades.listar(contexto.conjunto_id))
    propuestas, correcciones = propuestas_de(analisis)
    if not propuestas and not correcciones:
        raise DatosInvalidos("SIN_CAMBIOS", "El archivo no trae cambios frente al censo actual")
    for fila in correcciones:
        if fila.unidad is not None:
            await unidades.actualizar_unidad(
                uow,
                contexto,
                fila.unidad.id,
                fila.unidad.torre_bloque,
                fila.unidad.numero,
                TipoUnidad(fila.tipo.upper()),
            )
    solicitud = await deps.motor.proponer(uow, contexto, motivo, propuestas) if propuestas else None
    return ImportacionAplicadaSalida(
        solicitud=SolicitudSalida.desde(solicitud) if solicitud else None,
        tipos_corregidos=len(correcciones),
    )
