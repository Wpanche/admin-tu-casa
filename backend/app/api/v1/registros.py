"""Vehículos, mascotas y repositorio documental del conjunto."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow, requiere_roles
from app.api.schemas.registros import (
    DescargaSalida,
    DocumentoEdicionEntrada,
    DocumentoSalida,
    DocumentoVehiculoSalida,
    MascotaEntrada,
    MascotaSalida,
    RechazoVehiculoEntrada,
    RequisitoVehiculoCambio,
    RequisitoVehiculoEntrada,
    RequisitoVehiculoSalida,
    SolicitudParqueaderoEntrada,
    VehiculoEntrada,
    VehiculoSalida,
    VencimientoSalida,
)
from app.application import documentos, registros
from app.domain.entidades import ContextoConjunto, DatosMascota
from app.domain.enums import CategoriaDocumento, EstadoVehiculo, Rol, TipoVehiculo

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
    uow: Uow,
    contexto: Contexto,
    unidad_id: UUID | None = None,
    estado: EstadoVehiculo | None = None,
) -> list[VehiculoSalida]:
    return [
        VehiculoSalida.desde(v) for v in await registros.vehiculos(uow, contexto, unidad_id, estado)
    ]


@router.get("/vehiculos/requisitos", response_model=list[RequisitoVehiculoSalida])
async def listar_requisitos_vehiculo(
    uow: Uow, contexto: Contexto, tipo: TipoVehiculo | None = None
) -> list[RequisitoVehiculoSalida]:
    return [
        RequisitoVehiculoSalida.desde(r)
        for r in await registros.requisitos_vehiculo(uow, contexto, tipo)
    ]


@router.post("/vehiculos/requisitos", response_model=RequisitoVehiculoSalida, status_code=201)
async def crear_requisito_vehiculo(
    uow: Uow, contexto: SoloAdmin, entrada: RequisitoVehiculoEntrada
) -> RequisitoVehiculoSalida:
    requisito = await registros.crear_requisito_vehiculo(
        uow,
        contexto,
        entrada.tipo_vehiculo,
        entrada.nombre,
        entrada.descripcion,
        entrada.pide_vencimiento,
    )
    return RequisitoVehiculoSalida.desde(requisito)


@router.put("/vehiculos/requisitos/{requisito_id}", response_model=RequisitoVehiculoSalida)
async def actualizar_requisito_vehiculo(
    requisito_id: UUID, uow: Uow, contexto: SoloAdmin, entrada: RequisitoVehiculoCambio
) -> RequisitoVehiculoSalida:
    requisito = await registros.actualizar_requisito_vehiculo(
        uow, contexto, requisito_id, entrada.nombre, entrada.descripcion, entrada.pide_vencimiento
    )
    return RequisitoVehiculoSalida.desde(requisito)


@router.delete("/vehiculos/requisitos/{requisito_id}", status_code=204)
async def retirar_requisito_vehiculo(requisito_id: UUID, uow: Uow, contexto: SoloAdmin) -> None:
    await registros.retirar_requisito_vehiculo(uow, contexto, requisito_id)


@router.get("/vehiculos/{vehiculo_id}/documentos", response_model=list[DocumentoVehiculoSalida])
async def listar_documentos_vehiculo(
    vehiculo_id: UUID, uow: Uow, contexto: Contexto
) -> list[DocumentoVehiculoSalida]:
    return [
        DocumentoVehiculoSalida.desde(d)
        for d in await registros.documentos_vehiculo(uow, contexto, vehiculo_id)
    ]


@router.post(
    "/vehiculos/{vehiculo_id}/documentos",
    response_model=DocumentoVehiculoSalida,
    status_code=201,
)
async def subir_documento_vehiculo(
    vehiculo_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    requisito_id: Annotated[UUID, Form(alias="requisitoId")],
    archivo: Annotated[UploadFile, File()],
    vence_en: Annotated[date | None, Form(alias="venceEn")] = None,
) -> DocumentoVehiculoSalida:
    contenido = await leer_limitado(archivo, deps.archivo_max_bytes)
    documento = await registros.subir_documento_vehiculo(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        vehiculo_id,
        requisito_id,
        vence_en,
        archivo.filename or "documento",
        contenido,
        deps.archivo_max_bytes,
        deps.hoy(),
    )
    return DocumentoVehiculoSalida.desde(documento)


@router.delete("/vehiculos/{vehiculo_id}/documentos/{documento_id}", status_code=204)
async def quitar_documento_vehiculo(
    vehiculo_id: UUID, documento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> None:
    await registros.quitar_documento_vehiculo(
        uow, deps.almacen, contexto, vehiculo_id, documento_id
    )


@router.get(
    "/vehiculos/{vehiculo_id}/documentos/{documento_id}/descarga",
    response_model=DescargaSalida,
)
async def descargar_documento_vehiculo(
    vehiculo_id: UUID, documento_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await registros.url_documento_vehiculo(
        uow, deps.almacen, contexto, vehiculo_id, documento_id
    )
    return DescargaSalida(url=url)


@router.post("/vehiculos/{vehiculo_id}/aprobacion", response_model=VehiculoSalida)
async def aprobar_vehiculo(
    vehiculo_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin
) -> VehiculoSalida:
    vehiculo = await registros.aprobar_vehiculo(
        uow, deps.notificaciones, contexto, vehiculo_id, deps.hoy()
    )
    return VehiculoSalida.desde(vehiculo)


@router.post("/vehiculos/{vehiculo_id}/rechazo", response_model=VehiculoSalida)
async def rechazar_vehiculo(
    vehiculo_id: UUID, uow: Uow, deps: Deps, contexto: SoloAdmin, entrada: RechazoVehiculoEntrada
) -> VehiculoSalida:
    vehiculo = await registros.rechazar_vehiculo(
        uow, deps.notificaciones, contexto, vehiculo_id, entrada.motivo
    )
    return VehiculoSalida.desde(vehiculo)


@router.put("/vehiculos/{vehiculo_id}/solicitud-parqueadero", response_model=VehiculoSalida)
async def solicitar_parqueadero(
    vehiculo_id: UUID, uow: Uow, contexto: Contexto, entrada: SolicitudParqueaderoEntrada
) -> VehiculoSalida:
    """Inscribe o retira el vehículo del sorteo de parqueaderos, dentro del cupo por tipo."""
    vehiculo = await registros.solicitar_parqueadero(uow, contexto, vehiculo_id, entrada.solicita)
    return VehiculoSalida.desde(vehiculo)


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
async def retirar_vehiculo(vehiculo_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await registros.retirar_vehiculo(uow, contexto, vehiculo_id, deps.reloj.ahora())


# -- mascotas ----------------------------------------------------------------------------


@router.get("/mascotas", response_model=list[MascotaSalida])
async def listar_mascotas(
    uow: Uow, contexto: Contexto, unidad_id: UUID | None = None
) -> list[MascotaSalida]:
    return [MascotaSalida.desde(m) for m in await registros.mascotas(uow, contexto, unidad_id)]


@router.get("/mascotas/vencimientos", response_model=list[VencimientoSalida])
async def vencimientos(uow: Uow, deps: Deps, contexto: SoloAdmin) -> list[VencimientoSalida]:
    return [
        VencimientoSalida.desde(v) for v in await registros.vencimientos(uow, contexto, deps.hoy())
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
        deps.imagenes,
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
