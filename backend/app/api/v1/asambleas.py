"""Asambleas de copropietarios (Fase 15)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Response, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.asambleas import (
    AsambleaSalida,
    AsistenciaEntrada,
    AsistenciaSalida,
    CancelacionEntrada,
    ConvocatoriaEntrada,
    DetalleAsambleaSalida,
    EleccionEntrada,
    PoderEntrada,
    PoderSalida,
    PostulacionEntrada,
    PostulacionMesaEntrada,
    PostulacionSalida,
    ReglamentoSalida,
    RetiroAsistenciaEntrada,
    VotacionEntrada,
    VotacionSalida,
    VotoEntrada,
    VotoMesaEntrada,
    VotosEmitidosSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.application import asambleas
from app.application.asambleas import Apoderado, DatosConvocatoria
from app.domain.asambleas import estado_escaneo
from app.domain.enums import Rol

router = APIRouter(tags=["asambleas"])


async def _votacion_salida(
    uow: Uow, deps: Deps, contexto: Contexto, asamblea_id: UUID, votacion_id: UUID
) -> VotacionSalida:
    """La votación con su resultado y el quórum actual, como la ve el detalle."""
    detalle = await asambleas.detalle(uow, contexto, asamblea_id, deps.reloj.ahora())
    total = detalle.quorum.coeficiente_total
    return next(
        VotacionSalida.desde(v, total) for v in detalle.votaciones if v.votacion.id == votacion_id
    )


@router.get("/asambleas", response_model=list[AsambleaSalida])
async def listar(uow: Uow, contexto: Contexto) -> list[AsambleaSalida]:
    return [AsambleaSalida.desde(a) for a in await asambleas.listar(uow, contexto)]


@router.get("/asambleas/reglamento", response_model=ReglamentoSalida)
async def reglamento(uow: Uow, contexto: Contexto) -> ReglamentoSalida:
    """Valores del reglamento con que arranca el formulario de la convocatoria (ADMIN)."""
    return ReglamentoSalida.desde(await asambleas.reglamento(uow, contexto))


@router.post("/asambleas", response_model=AsambleaSalida, status_code=201)
async def convocar(
    entrada: ConvocatoriaEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AsambleaSalida:
    asamblea = await asambleas.convocar(
        uow,
        deps.notificaciones,
        contexto,
        DatosConvocatoria(
            tipo=entrada.tipo,
            modalidad=entrada.modalidad,
            titulo=entrada.titulo,
            orden_del_dia=entrada.orden_del_dia,
            fecha_hora=entrada.fecha_hora,
            lugar=entrada.lugar,
            enlace_reunion=entrada.enlace_reunion,
            sistema_votacion=entrada.sistema_votacion,
            max_poderes=entrada.max_poderes,
            # Si no se envía, el límite sale del reglamento; ``null`` enviado es «sin límite».
            max_poderes_del_reglamento="max_poderes" not in entrada.model_fields_set,
        ),
        entrada.asamblea_previa_id,
        deps.reloj.ahora(),
    )
    return AsambleaSalida.desde(asamblea)


@router.get("/asambleas/{asamblea_id}", response_model=DetalleAsambleaSalida)
async def detalle(
    asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DetalleAsambleaSalida:
    return DetalleAsambleaSalida.desde(
        await asambleas.detalle(uow, contexto, asamblea_id, deps.reloj.ahora())
    )


@router.post("/asambleas/{asamblea_id}/cancelacion", response_model=AsambleaSalida)
async def cancelar(
    asamblea_id: UUID, entrada: CancelacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AsambleaSalida:
    asamblea = await asambleas.cancelar(
        uow, deps.notificaciones, contexto, asamblea_id, entrada.motivo, deps.reloj.ahora()
    )
    return AsambleaSalida.desde(asamblea)


@router.post("/asambleas/{asamblea_id}/inicio", response_model=AsambleaSalida)
async def iniciar(asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> AsambleaSalida:
    asamblea = await asambleas.iniciar(
        uow, deps.notificaciones, contexto, asamblea_id, deps.reloj.ahora()
    )
    return AsambleaSalida.desde(asamblea)


@router.post("/asambleas/{asamblea_id}/cierre", response_model=AsambleaSalida)
async def cerrar(asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> AsambleaSalida:
    return AsambleaSalida.desde(
        await asambleas.cerrar(uow, contexto, asamblea_id, deps.reloj.ahora())
    )


@router.post("/asambleas/{asamblea_id}/sin-quorum", response_model=AsambleaSalida)
async def declarar_sin_quorum(
    asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> AsambleaSalida:
    return AsambleaSalida.desde(
        await asambleas.declarar_sin_quorum(uow, contexto, asamblea_id, deps.reloj.ahora())
    )


@router.post("/asambleas/{asamblea_id}/acta", response_model=AsambleaSalida)
async def adjuntar_acta(
    asamblea_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    acta: Annotated[UploadFile, File()],
) -> AsambleaSalida:
    asamblea = await asambleas.adjuntar_acta(
        uow,
        deps.almacen,
        contexto,
        asamblea_id,
        acta.filename or "acta.pdf",
        await leer_limitado(acta, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return AsambleaSalida.desde(asamblea)


@router.get("/asambleas/{asamblea_id}/acta", response_model=DescargaSalida)
async def acta(asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DescargaSalida:
    return DescargaSalida(
        url=await asambleas.url_acta(uow, deps.almacen, contexto, asamblea_id, deps.reloj.ahora())
    )


# -- poderes ---------------------------------------------------------------------------------


@router.post("/asambleas/{asamblea_id}/poderes", response_model=PoderSalida, status_code=201)
async def otorgar_poder(
    asamblea_id: UUID, entrada: PoderEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> PoderSalida:
    poder = await asambleas.otorgar_poder(
        uow,
        contexto,
        asamblea_id,
        entrada.unidad_id,
        Apoderado(
            nombre=entrada.apoderado_nombre,
            documento=entrada.apoderado_documento,
            correo=entrada.apoderado_correo,
        ),
        deps.reloj.ahora(),
    )
    # Si el apoderado tiene cuenta solo lo sabe la administración.
    return PoderSalida.desde(poder, ver_cuenta=contexto.tiene_rol(Rol.ADMIN), estado_escaneo=None)


@router.post(
    "/asambleas/{asamblea_id}/poderes-en-papel", response_model=PoderSalida, status_code=201
)
async def registrar_poder(
    asamblea_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    unidad_id: Annotated[UUID, Form(alias="unidadId")],
    apoderado_nombre: Annotated[str, Form(alias="apoderadoNombre", max_length=200)],
    apoderado_documento: Annotated[str, Form(alias="apoderadoDocumento", max_length=30)],
    documento: Annotated[UploadFile, File()],
    apoderado_correo: Annotated[str | None, Form(alias="apoderadoCorreo", max_length=254)] = None,
) -> PoderSalida:
    poder = await asambleas.registrar_poder(
        uow,
        deps.almacen,
        deps.imagenes,
        contexto,
        asamblea_id,
        unidad_id,
        Apoderado(nombre=apoderado_nombre, documento=apoderado_documento, correo=apoderado_correo),
        (documento.filename or "poder", await leer_limitado(documento, deps.archivo_max_bytes)),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    # La asamblea aún no ha empezado: la copia recién subida está disponible.
    return PoderSalida.desde(
        poder, ver_cuenta=True, estado_escaneo=estado_escaneo(poder, None, deps.reloj.ahora())
    )


@router.delete("/asambleas/{asamblea_id}/poderes/{poder_id}", status_code=204)
async def revocar_poder(
    asamblea_id: UUID, poder_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> Response:
    await asambleas.revocar_poder(uow, contexto, asamblea_id, poder_id, deps.reloj.ahora())
    return Response(status_code=204)


@router.get("/asambleas/{asamblea_id}/poderes/{poder_id}/documento", response_model=DescargaSalida)
async def documento_poder(
    asamblea_id: UUID, poder_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await asambleas.url_poder(
        uow, deps.almacen, contexto, asamblea_id, poder_id, deps.reloj.ahora()
    )
    return DescargaSalida(url=url)


# -- asistencia ------------------------------------------------------------------------------


@router.post(
    "/asambleas/{asamblea_id}/mi-asistencia",
    response_model=list[AsistenciaSalida],
    status_code=201,
)
async def registrar_mi_asistencia(
    asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> list[AsistenciaSalida]:
    registradas = await asambleas.registrar_mi_asistencia(
        uow, contexto, asamblea_id, deps.reloj.ahora()
    )
    return [AsistenciaSalida.desde(a) for a in registradas]


@router.delete("/asambleas/{asamblea_id}/mi-asistencia", status_code=204)
async def retirarme(asamblea_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> Response:
    await asambleas.retirarme(uow, contexto, asamblea_id, deps.reloj.ahora())
    return Response(status_code=204)


@router.post(
    "/asambleas/{asamblea_id}/asistencias", response_model=AsistenciaSalida, status_code=201
)
async def registrar_asistencia(
    asamblea_id: UUID, entrada: AsistenciaEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> AsistenciaSalida:
    asistencia = await asambleas.registrar_asistencia(
        uow,
        contexto,
        asamblea_id,
        entrada.unidad_id,
        entrada.representacion,
        deps.reloj.ahora(),
        entrada.asistente_documento,
    )
    return AsistenciaSalida.desde(asistencia)


@router.post("/asambleas/{asamblea_id}/asistencias/{unidad_id}/retiro", status_code=204)
async def retirar_asistencia(
    asamblea_id: UUID,
    unidad_id: UUID,
    entrada: RetiroAsistenciaEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> Response:
    """La mesa registra un retiro; el de una asistencia hecha desde la app exige motivo."""
    await asambleas.retirar_asistencia(
        uow, contexto, asamblea_id, unidad_id, entrada.motivo, deps.reloj.ahora()
    )
    return Response(status_code=204)


# -- votaciones ------------------------------------------------------------------------------


@router.post("/asambleas/{asamblea_id}/votaciones", response_model=VotacionSalida, status_code=201)
async def crear_votacion(
    asamblea_id: UUID, entrada: VotacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> VotacionSalida:
    votacion = await asambleas.crear_votacion(
        uow,
        contexto,
        asamblea_id,
        entrada.enunciado,
        entrada.opciones,
        entrada.mayoria,
        deps.reloj.ahora(),
    )
    return await _votacion_salida(uow, deps, contexto, asamblea_id, votacion.id)


@router.post(
    "/asambleas/{asamblea_id}/votaciones/{votacion_id}/apertura", response_model=VotacionSalida
)
async def abrir_votacion(
    asamblea_id: UUID, votacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> VotacionSalida:
    votacion = await asambleas.abrir_votacion(
        uow, contexto, asamblea_id, votacion_id, deps.reloj.ahora()
    )
    return await _votacion_salida(uow, deps, contexto, asamblea_id, votacion.id)


@router.post(
    "/asambleas/{asamblea_id}/votaciones/{votacion_id}/cierre", response_model=VotacionSalida
)
async def cerrar_votacion(
    asamblea_id: UUID, votacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> VotacionSalida:
    votacion = await asambleas.cerrar_votacion(
        uow, contexto, asamblea_id, votacion_id, deps.reloj.ahora()
    )
    return await _votacion_salida(uow, deps, contexto, asamblea_id, votacion.id)


@router.post(
    "/asambleas/{asamblea_id}/votaciones/{votacion_id}/votos",
    response_model=VotosEmitidosSalida,
    status_code=201,
)
async def votar(
    asamblea_id: UUID,
    votacion_id: UUID,
    entrada: VotoEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> VotosEmitidosSalida:
    votos = await asambleas.votar(
        uow,
        contexto,
        asamblea_id,
        votacion_id,
        entrada.marcadas,
        entrada.unidad_ids,
        deps.reloj.ahora(),
    )
    return VotosEmitidosSalida(votos=votos)


@router.post(
    "/asambleas/{asamblea_id}/votaciones/{votacion_id}/votos-mesa",
    response_model=VotosEmitidosSalida,
    status_code=201,
)
async def registrar_voto(
    asamblea_id: UUID,
    votacion_id: UUID,
    entrada: VotoMesaEntrada,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
) -> VotosEmitidosSalida:
    await asambleas.registrar_voto(
        uow,
        contexto,
        asamblea_id,
        votacion_id,
        entrada.unidad_id,
        entrada.marcadas,
        deps.reloj.ahora(),
    )
    return VotosEmitidosSalida(votos=1)


# -- elección del consejo ----------------------------------------------------------------


@router.post("/asambleas/{asamblea_id}/eleccion-consejo", response_model=AsambleaSalida)
async def abrir_postulaciones(asamblea_id: UUID, uow: Uow, contexto: Contexto) -> AsambleaSalida:
    """La asamblea elige consejo: abre las postulaciones de los propietarios."""
    return AsambleaSalida.desde(await asambleas.abrir_postulaciones(uow, contexto, asamblea_id))


@router.post(
    "/asambleas/{asamblea_id}/postulaciones", response_model=PostulacionSalida, status_code=201
)
async def postularme(
    asamblea_id: UUID, entrada: PostulacionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> PostulacionSalida:
    postulacion = await asambleas.postularme(
        uow, contexto, asamblea_id, entrada.presentacion, deps.reloj.ahora()
    )
    return PostulacionSalida.desde(postulacion)


@router.post(
    "/asambleas/{asamblea_id}/postulaciones-mesa",
    response_model=PostulacionSalida,
    status_code=201,
)
async def postular(
    asamblea_id: UUID, entrada: PostulacionMesaEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> PostulacionSalida:
    postulacion = await asambleas.postular(
        uow, contexto, asamblea_id, entrada.usuario_id, entrada.presentacion, deps.reloj.ahora()
    )
    return PostulacionSalida.desde(postulacion)


@router.delete("/asambleas/{asamblea_id}/postulaciones/{postulacion_id}", status_code=204)
async def retirar_postulacion(
    asamblea_id: UUID, postulacion_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> Response:
    await asambleas.retirar_postulacion(
        uow, contexto, asamblea_id, postulacion_id, deps.reloj.ahora()
    )
    return Response(status_code=204)


@router.post(
    "/asambleas/{asamblea_id}/eleccion-consejo/votacion",
    response_model=VotacionSalida,
    status_code=201,
)
async def preparar_eleccion(
    asamblea_id: UUID, entrada: EleccionEntrada, uow: Uow, deps: Deps, contexto: Contexto
) -> VotacionSalida:
    votacion = await asambleas.preparar_eleccion(
        uow, contexto, asamblea_id, entrada.puestos, deps.reloj.ahora()
    )
    return await _votacion_salida(uow, deps, contexto, asamblea_id, votacion.id)
