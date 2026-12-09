"""Registro de proveedores y licitaciones (README, 6.29).

``router`` atiende al portal; ``publico`` al proveedor que se registra desde la página del
conjunto y al invitado que envía su propuesta con su enlace.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Path, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.licitaciones import (
    AdjudicacionEntrada,
    AmpliacionEntrada,
    CreadaSalida,
    DetalleLicitacionSalida,
    InvitacionEntrada,
    InvitacionSalida,
    LicitacionEntrada,
    PortalPropuestaSalida,
    RechazoRegistroEntrada,
    RegistroRecibidoSalida,
    RegistroSalida,
    ResumenLicitacionSalida,
    TerminoEntrada,
    VotoLicitacionEntrada,
)
from app.api.schemas.registros import DescargaSalida
from app.application import licitaciones
from app.application.licitaciones import ArchivoRecibido
from app.domain.licitaciones import DatosPropuesta, DatosRegistro, EstadoLicitacion

router = APIRouter(tags=["licitaciones"])
publico = APIRouter(tags=["publico"])

DireccionWeb = Annotated[str, Path(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9-]+$")]
Token = Annotated[str, Path(min_length=20, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")]


async def _recibido(archivo: UploadFile, nombre: str, max_bytes: int) -> ArchivoRecibido:
    return ArchivoRecibido(archivo.filename or nombre, await leer_limitado(archivo, max_bytes))


# -- registro de proveedores ------------------------------------------------------------------


@router.get("/proveedores/registros", response_model=list[RegistroSalida])
async def registros(uow: Uow, contexto: Contexto) -> list[RegistroSalida]:
    return [RegistroSalida.desde(r) for r in await licitaciones.registros(uow, contexto)]


@router.post("/proveedores/registros/{registro_id}/aprobacion", response_model=RegistroSalida)
async def aprobar_registro(
    registro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> RegistroSalida:
    return RegistroSalida.desde(
        await licitaciones.aprobar_registro(
            uow, deps.avisos, contexto, registro_id, deps.reloj.ahora()
        )
    )


@router.post("/proveedores/registros/{registro_id}/rechazo", response_model=RegistroSalida)
async def rechazar_registro(
    registro_id: UUID, entrada: RechazoRegistroEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> RegistroSalida:
    return RegistroSalida.desde(
        await licitaciones.rechazar_registro(
            uow, deps.avisos, contexto, registro_id, entrada.motivo, deps.reloj.ahora()
        )
    )


@router.get("/proveedores/registros/{registro_id}/rut", response_model=DescargaSalida)
async def rut(registro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await licitaciones.url_documento_registro(
            uow, deps.almacen, contexto, registro_id, camara=False
        )
    )


@router.get("/proveedores/registros/{registro_id}/camara", response_model=DescargaSalida)
async def camara(registro_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await licitaciones.url_documento_registro(
            uow, deps.almacen, contexto, registro_id, camara=True
        )
    )


# -- licitaciones -------------------------------------------------------------------------


@router.get("/licitaciones", response_model=list[ResumenLicitacionSalida])
async def listar(uow: Uow, contexto: Contexto) -> list[ResumenLicitacionSalida]:
    return [ResumenLicitacionSalida.de_resumen(r) for r in await licitaciones.listar(uow, contexto)]


@router.post("/licitaciones", response_model=CreadaSalida, status_code=201)
async def crear(
    entrada: LicitacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> CreadaSalida:
    return CreadaSalida(
        id=await licitaciones.crear(uow, contexto, entrada.datos(), deps.reloj.ahora())
    )


@router.get("/licitaciones/{licitacion_id}", response_model=DetalleLicitacionSalida)
async def detalle(
    licitacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, deps.reloj.ahora())
    )


@router.put("/licitaciones/{licitacion_id}", response_model=DetalleLicitacionSalida)
async def actualizar(
    licitacion_id: UUID, entrada: LicitacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.actualizar(uow, contexto, licitacion_id, entrada.datos(), ahora)
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.post("/licitaciones/{licitacion_id}/apertura", response_model=DetalleLicitacionSalida)
async def abrir(
    licitacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.abrir(uow, contexto, licitacion_id, ahora)
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.post("/licitaciones/{licitacion_id}/ampliacion", response_model=DetalleLicitacionSalida)
async def ampliar(
    licitacion_id: UUID, entrada: AmpliacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.ampliar(uow, contexto, licitacion_id, entrada.cierra_en, ahora)
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.post(
    "/licitaciones/{licitacion_id}/invitaciones",
    response_model=InvitacionSalida,
    status_code=201,
)
async def invitar(
    licitacion_id: UUID, entrada: InvitacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> InvitacionSalida:
    return InvitacionSalida.desde(
        await licitaciones.invitar(
            uow,
            deps.avisos,
            contexto,
            licitacion_id,
            entrada.proveedor_id,
            entrada.correo,
            deps.zona_horaria,
            deps.reloj.ahora(),
        )
    )


@router.post("/licitaciones/{licitacion_id}/termino", response_model=DetalleLicitacionSalida)
async def terminar(
    licitacion_id: UUID, entrada: TerminoEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.terminar(
        uow, contexto, licitacion_id, EstadoLicitacion(entrada.estado), entrada.motivo, ahora
    )
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.post("/licitaciones/{licitacion_id}/adjudicacion", response_model=DetalleLicitacionSalida)
async def adjudicar(
    licitacion_id: UUID, entrada: AdjudicacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.adjudicar(
        uow,
        deps.notificaciones,
        contexto,
        licitacion_id,
        entrada.propuesta_id,
        entrada.motivo,
        entrada.justificacion,
        ahora,
    )
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.post("/licitaciones/{licitacion_id}/votos", response_model=DetalleLicitacionSalida)
async def votar(
    licitacion_id: UUID, entrada: VotoLicitacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleLicitacionSalida:
    ahora = deps.reloj.ahora()
    await licitaciones.votar(
        uow,
        deps.notificaciones,
        contexto,
        licitacion_id,
        entrada.decision,
        entrada.comentario,
        ahora,
    )
    return DetalleLicitacionSalida.desde(
        await licitaciones.detalle(uow, contexto, licitacion_id, ahora)
    )


@router.get(
    "/licitaciones/{licitacion_id}/propuestas/{propuesta_id}/documento",
    response_model=DescargaSalida,
)
async def documento_propuesta(
    licitacion_id: UUID, propuesta_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(
        url=await licitaciones.url_propuesta(
            uow, deps.almacen, contexto, licitacion_id, propuesta_id, deps.reloj.ahora()
        )
    )


# -- público ------------------------------------------------------------------------------


@publico.post(
    "/publico/conjuntos/{direccion_web}/proveedores",
    response_model=RegistroRecibidoSalida,
    status_code=201,
)
async def registrar_proveedor(
    direccion_web: DireccionWeb,
    uow: Uow,
    deps: Deps,
    nombre: Annotated[str, Form(max_length=150)],
    nit: Annotated[str, Form(max_length=20)],
    contacto_nombre: Annotated[str, Form(alias="contactoNombre", max_length=120)],
    correo: Annotated[str, Form(max_length=254)],
    telefono: Annotated[str, Form(max_length=20)],
    servicios: Annotated[str, Form(max_length=1000)],
    autoriza: Annotated[bool, Form()],
    rut: Annotated[UploadFile, File()],
    camara: Annotated[UploadFile | None, File()] = None,
) -> RegistroRecibidoSalida:
    registro = await licitaciones.registrar_proveedor(
        uow,
        deps.almacen,
        deps.notificaciones,
        direccion_web,
        DatosRegistro(
            nombre=nombre,
            nit=nit,
            contacto_nombre=contacto_nombre,
            correo=correo,
            telefono=telefono,
            servicios=servicios,
        ),
        autoriza,
        await _recibido(rut, "rut.pdf", deps.archivo_max_bytes),
        await _recibido(camara, "camara.pdf", deps.archivo_max_bytes) if camara else None,
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return RegistroRecibidoSalida(recibido_en=registro.recibido_en)


@publico.get("/publico/licitaciones/{token}", response_model=PortalPropuestaSalida)
async def portal(token: Token, uow: Uow, deps: Deps) -> PortalPropuestaSalida:
    return PortalPropuestaSalida.desde(await licitaciones.portal(uow, token, deps.reloj.ahora()))


@publico.post("/publico/licitaciones/{token}", response_model=PortalPropuestaSalida)
async def enviar_propuesta(
    token: Token,
    uow: Uow,
    deps: Deps,
    valor: Annotated[int, Form(gt=0, le=10**13)],
    plazo_dias: Annotated[int, Form(alias="plazoDias", ge=1, le=3650)],
    descripcion: Annotated[str, Form(max_length=2000)],
    documento: Annotated[UploadFile, File()],
) -> PortalPropuestaSalida:
    return PortalPropuestaSalida.desde(
        await licitaciones.enviar_propuesta(
            uow,
            deps.almacen,
            deps.notificaciones,
            token,
            DatosPropuesta(valor=valor, plazo_dias=plazo_dias, descripcion=descripcion),
            await _recibido(documento, "propuesta.pdf", deps.archivo_max_bytes),
            deps.archivo_max_bytes,
            deps.reloj.ahora(),
        )
    )
