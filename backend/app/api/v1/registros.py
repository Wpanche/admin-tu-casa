"""Vehículos, mascotas y repositorio documental del conjunto."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.registros import (
    DescargaSalida,
    DocumentoEdicionEntrada,
    DocumentoSalida,
    MascotaEntrada,
    MascotaSalida,
    VehiculoEntrada,
    VehiculoSalida,
    VencimientoSalida,
)
from app.application import documentos, registros
from app.domain.entidades import ContextoConjunto, DatosMascota
from app.domain.enums import CategoriaDocumento, Rol

router = APIRouter(tags=["registros"])

SoloAdmin = Annotated[ContextoConjunto, Depends(requiere_roles(Rol.ADMIN))]
TipoAdjunto = Literal["VACUNAS", "POLIZA"]


def _datos(e: MascotaEntrada) -> DatosMascota:
    return DatosMascota(
        nombre=e.nombre,
        especie=e.especie,
        raza=e.raza,
        potencialmente_peligrosa=e.potencialmente_peligrosa,
        vacunas_vigentes_hasta=e.vacunas_vigentes_hasta,
        poliza_vence=e.poliza_vence,
    )


# -- vehículos ---------------------------------------------------------------------------


@router.get("/vehiculos", response_model=list[VehiculoSalida])
async def listar_vehiculos(
    uow: Uow, contexto: Contexto, unidad_id: UUID | None = None
) -> list[VehiculoSalida]:
    return [VehiculoSalida.desde(v) for v in await registros.vehiculos(uow, contexto, unidad_id)]


@router.post("/unidades/{unidad_id}/vehiculos", response_model=VehiculoSalida, status_code=201)
async def registrar_vehiculo(
    unidad_id: UUID, uow: Uow, contexto: Contexto, entrada: VehiculoEntrada
) -> VehiculoSalida:
    vehiculo = await registros.registrar_vehiculo(
        uow, contexto, unidad_id, entrada.placa, entrada.tipo, entrada.marca_color
    )
    return VehiculoSalida.desde(vehiculo)


@router.put("/vehiculos/{vehiculo_id}", response_model=VehiculoSalida)
async def actualizar_vehiculo(
    vehiculo_id: UUID, uow: Uow, contexto: Contexto, entrada: VehiculoEntrada
) -> VehiculoSalida:
    vehiculo = await registros.actualizar_vehiculo(
        uow, contexto, vehiculo_id, entrada.placa, entrada.tipo, entrada.marca_color
    )
    return VehiculoSalida.desde(vehiculo)


@router.delete("/vehiculos/{vehiculo_id}", status_code=204)
async def retirar_vehiculo(vehiculo_id: UUID, uow: Uow, contexto: Contexto) -> None:
    await registros.retirar_vehiculo(uow, contexto, vehiculo_id)


# -- mascotas ----------------------------------------------------------------------------


@router.get("/mascotas", response_model=list[MascotaSalida])
async def listar_mascotas(
    uow: Uow, contexto: Contexto, unidad_id: UUID | None = None
) -> list[MascotaSalida]:
    return [MascotaSalida.desde(m) for m in await registros.mascotas(uow, contexto, unidad_id)]


@router.get("/mascotas/vencimientos", response_model=list[VencimientoSalida])
async def vencimientos(uow: Uow, deps: Deps, contexto: SoloAdmin) -> list[VencimientoSalida]:
    return [
        VencimientoSalida.desde(v)
        for v in await registros.vencimientos(uow, contexto, deps.reloj.ahora().date())
    ]


@router.post("/unidades/{unidad_id}/mascotas", response_model=MascotaSalida, status_code=201)
async def registrar_mascota(
    unidad_id: UUID, uow: Uow, contexto: Contexto, entrada: MascotaEntrada
) -> MascotaSalida:
    return MascotaSalida.desde(
        await registros.registrar_mascota(uow, contexto, unidad_id, _datos(entrada))
    )


@router.put("/mascotas/{mascota_id}", response_model=MascotaSalida)
async def actualizar_mascota(
    mascota_id: UUID, uow: Uow, contexto: Contexto, entrada: MascotaEntrada
) -> MascotaSalida:
    return MascotaSalida.desde(
        await registros.actualizar_mascota(uow, contexto, mascota_id, _datos(entrada))
    )


@router.delete("/mascotas/{mascota_id}", status_code=204)
async def retirar_mascota(mascota_id: UUID, uow: Uow, contexto: Contexto) -> None:
    await registros.retirar_mascota(uow, contexto, mascota_id)


@router.post("/mascotas/{mascota_id}/archivos/{tipo}", response_model=MascotaSalida)
async def adjuntar_a_mascota(
    mascota_id: UUID,
    tipo: TipoAdjunto,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    archivo: Annotated[UploadFile, File()],
) -> MascotaSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    mascota = await registros.adjuntar_a_mascota(
        uow,
        deps.almacen,
        contexto,
        mascota_id,
        tipo,
        archivo.filename or "soporte",
        contenido,
        deps.archivo_max_bytes,
    )
    return MascotaSalida.desde(mascota)


@router.get("/mascotas/{mascota_id}/archivos/{tipo}", response_model=DescargaSalida)
async def descargar_adjunto_mascota(
    mascota_id: UUID, tipo: TipoAdjunto, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await registros.url_adjunto_mascota(uow, deps.almacen, contexto, mascota_id, tipo)
    return DescargaSalida(url=url)


# -- documentos --------------------------------------------------------------------------


@router.get("/documentos", response_model=list[DocumentoSalida])
async def listar_documentos(
    uow: Uow, contexto: Contexto, categoria: CategoriaDocumento | None = None
) -> list[DocumentoSalida]:
    return [DocumentoSalida.desde(d) for d in await documentos.listar(uow, contexto, categoria)]


@router.post("/documentos", response_model=DocumentoSalida, status_code=201)
async def publicar_documento(
    uow: Uow,
    deps: Deps,
    contexto: SoloAdmin,
    archivo: Annotated[UploadFile, File()],
    titulo: Annotated[str, Form(min_length=1, max_length=200)],
    categoria: Annotated[CategoriaDocumento, Form()],
    visible_para_residentes: Annotated[bool, Form(alias="visibleParaResidentes")] = False,
) -> DocumentoSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    documento = await documentos.publicar(
        uow,
        deps.almacen,
        contexto,
        titulo,
        categoria,
        visible_para_residentes,
        archivo.filename or titulo,
        contenido,
        deps.archivo_max_bytes,
    )
    return DocumentoSalida.desde(documento)


@router.put("/documentos/{documento_id}", response_model=DocumentoSalida)
async def actualizar_documento(
    documento_id: UUID, uow: Uow, contexto: SoloAdmin, entrada: DocumentoEdicionEntrada
) -> DocumentoSalida:
    documento = await documentos.actualizar(
        uow, contexto, documento_id, entrada.titulo, entrada.visible_para_residentes
    )
    return DocumentoSalida.desde(documento)


@router.delete("/documentos/{documento_id}", status_code=204)
async def retirar_documento(documento_id: UUID, uow: Uow, contexto: SoloAdmin) -> None:
    await documentos.retirar(uow, contexto, documento_id)


@router.get("/documentos/{documento_id}/descarga", response_model=DescargaSalida)
async def descargar_documento(
    documento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await documentos.url_descarga(uow, deps.almacen, contexto, documento_id)
    )
