"""Zonas comunes y reservas, muro de comunicados y PQRS."""

from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, UploadFile

from app.api.archivos import leer_limitado
from app.api.deps import Contexto, Deps, Uow
from app.api.schemas.comunidad import (
    CancelacionEntrada,
    ComunicadoEntrada,
    ComunicadoSalida,
    DetallePqrsSalida,
    DevolucionPagoEntrada,
    FranjaOcupadaSalida,
    PqrsSalida,
    ReservaEntrada,
    ReservaPorteriaSalida,
    ReservaSalida,
    ResolucionReservaEntrada,
    ResumenPqrsSalida,
    TramoDevolucionSalida,
    ZonaComunSalida,
)
from app.api.schemas.registros import DescargaSalida
from app.api.schemas.reservas_externas import LlaveBreBSalida
from app.application import comunicados, pqrs, reservas, reservas_externas
from app.application.residencia import exigir_dentro_de_residencia
from app.core.errores import DatosInvalidos
from app.domain.comunidad import DatosComunicado, NuevaReserva
from app.domain.enums import (
    CategoriaComunicado,
    EstadoDevolucion,
    EstadoPqrs,
    EstadoReserva,
    MedioPagoEgreso,
    TipoPqrs,
)

router = APIRouter(tags=["comunidad"])


async def _adjunto(archivo: UploadFile | None, max_bytes: int) -> tuple[str, bytes] | None:
    if archivo is None or not archivo.filename:
        return None
    return archivo.filename, await leer_limitado(archivo, max_bytes)


# -- zonas comunes y reservas --------------------------------------------------------------


@router.get("/zonas-comunes", response_model=list[ZonaComunSalida])
async def zonas(uow: Uow, contexto: Contexto) -> list[ZonaComunSalida]:
    return [ZonaComunSalida.desde(z) for z in await reservas.zonas_disponibles(uow, contexto)]


@router.get("/zonas-comunes/{zona_id}/ocupacion", response_model=list[FranjaOcupadaSalida])
async def ocupacion(
    zona_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, desde: date, hasta: date
) -> list[FranjaOcupadaSalida]:
    franjas = [
        FranjaOcupadaSalida(
            fecha=r.fecha,
            hora_inicio=r.hora_inicio,
            hora_fin=r.hora_fin,
            estado=r.estado,
            propia=r.unidad_id in contexto.unidad_ids,
        )
        for r in await reservas.ocupacion(uow, contexto, zona_id, desde, hasta)
    ]
    # Las franjas que tomaron externos (6.31) también ocupan la zona.
    franjas.extend(
        FranjaOcupadaSalida(
            fecha=f.fecha,
            hora_inicio=f.hora_inicio,
            hora_fin=f.hora_fin,
            estado=f.estado,
            propia=False,
        )
        for f in await reservas_externas.franjas_de_zona(
            uow, contexto.conjunto_id, zona_id, desde, hasta, deps.ahora_local()
        )
    )
    return sorted(franjas, key=lambda f: (f.fecha, f.hora_inicio))


@router.post("/reservas", response_model=ReservaSalida, status_code=201)
async def reservar(
    uow: Uow, deps: Deps, contexto: Contexto, entrada: ReservaEntrada
) -> ReservaSalida:
    nueva = NuevaReserva(
        conjunto_id=contexto.conjunto_id,
        zona_id=entrada.zona_id,
        unidad_id=entrada.unidad_id,
        solicitante_id=contexto.usuario.id,
        fecha=entrada.fecha,
        hora_inicio=entrada.hora_inicio,
        hora_fin=entrada.hora_fin,
        asistentes=entrada.asistentes,
        observaciones=entrada.observaciones,
        valor=0,
        estado=EstadoReserva.PENDIENTE_PAGO,
    )
    # Nadie reserva para después de su último día en la unidad (el arriendo que termina). Va
    # aquí y no en ``reservas.reservar`` solo mientras se integra con los cambios de reservas.
    exigir_dentro_de_residencia(contexto, entrada.unidad_id, entrada.fecha)
    reserva = await reservas.reservar(
        uow, deps.notificaciones, contexto, nueva, entrada.acepto_reglamento, deps.ahora_local()
    )
    return ReservaSalida.desde(reserva)


@router.get("/reservas", response_model=list[ReservaSalida])
async def listar_reservas(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    desde: date | None = None,
    hasta: date | None = None,
    zona_id: Annotated[UUID | None, Query(alias="zonaId")] = None,
    estado: EstadoReserva | None = None,
) -> list[ReservaSalida]:
    inicio = desde or deps.hoy()
    fin = hasta or inicio + timedelta(days=31)
    return [
        ReservaSalida.desde(r)
        for r in await reservas.listar(uow, contexto, inicio, fin, zona_id, estado)
    ]


@router.get("/porteria/reservas", response_model=list[ReservaPorteriaSalida])
async def reservas_del_dia(uow: Uow, deps: Deps, contexto: Contexto) -> list[ReservaPorteriaSalida]:
    return [
        ReservaPorteriaSalida.desde(r) for r in await reservas.del_dia(uow, contexto, deps.hoy())
    ]


@router.get("/zonas-comunes/politica-devolucion", response_model=list[TramoDevolucionSalida])
async def politica_devolucion(uow: Uow, contexto: Contexto) -> list[TramoDevolucionSalida]:
    """Tramos de devolución al cancelar una reserva pagada (cualquier miembro del conjunto)."""
    return [
        TramoDevolucionSalida.desde(t) for t in await reservas.politica_devolucion(uow, contexto)
    ]


@router.get("/reservas/alquileres", response_model=list[ReservaSalida])
async def alquileres_de_mis_unidades(
    uow: Uow, deps: Deps, contexto: Contexto
) -> list[ReservaSalida]:
    """Reservas con alquiler de las unidades del usuario, del último año y las próximas."""
    return [
        ReservaSalida.desde(r)
        for r in await reservas.alquileres_de_mis_unidades(uow, contexto, deps.hoy())
    ]


@router.get("/reservas/devoluciones", response_model=list[ReservaSalida])
async def devoluciones(
    uow: Uow, contexto: Contexto, estado: EstadoDevolucion | None = None
) -> list[ReservaSalida]:
    """Reservas canceladas con devolución (la administración y el consejo)."""
    return [ReservaSalida.desde(r) for r in await reservas.devoluciones(uow, contexto, estado)]


@router.post("/reservas/{reserva_id}/devolucion/pago", response_model=ReservaSalida)
async def pagar_devolucion(
    reserva_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    medio: Annotated[MedioPagoEgreso, Form()],
    fecha: Annotated[date, Form()],
    referencia: Annotated[str, Form(min_length=1, max_length=200)],
    soporte: Annotated[UploadFile | None, File()] = None,
) -> ReservaSalida:
    reserva = await reservas.marcar_devolucion_pagada(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        reserva_id,
        reservas.DatosPagoDevolucion(medio=medio, fecha_pago=fecha, referencia=referencia),
        await _adjunto(soporte, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.ahora_local(),
    )
    return ReservaSalida.desde(reserva)


@router.get("/reservas/{reserva_id}/devolucion/soporte", response_model=DescargaSalida)
async def soporte_devolucion(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await reservas.soporte_devolucion(uow, deps.almacen, contexto, reserva_id)
    return DescargaSalida(url=url)


@router.get("/reservas/pago/llave", response_model=LlaveBreBSalida | None)
async def llave_pago_reservas(uow: Uow, contexto: Contexto) -> LlaveBreBSalida | None:
    """La llave Bre-B del conjunto para pagar el alquiler de una zona, si la tiene habilitada."""
    medios = await reservas_externas.medios_pago(uow, contexto.conjunto_id)
    return LlaveBreBSalida.desde(medios.breb) if medios.breb else None


@router.post("/reservas/{reserva_id}/pago", response_model=ReservaSalida)
async def reportar_pago_reserva(
    reserva_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    comprobante: Annotated[UploadFile, File()],
    referencia: Annotated[str | None, Form(max_length=60)] = None,
) -> ReservaSalida:
    adjunto = await _adjunto(comprobante, deps.archivo_max_bytes)
    if adjunto is None:
        raise DatosInvalidos("COMPROBANTE_REQUERIDO", "Adjunta el comprobante del pago")
    reserva = await reservas.reportar_pago(
        uow,
        deps.almacen,
        deps.notificaciones,
        contexto,
        reserva_id,
        referencia,
        adjunto,
        deps.archivo_max_bytes,
        deps.ahora_local(),
    )
    return ReservaSalida.desde(reserva)


@router.post("/reservas/{reserva_id}/pago/devolucion", response_model=ReservaSalida)
async def devolver_pago_reserva(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: DevolucionPagoEntrada
) -> ReservaSalida:
    reserva = await reservas.devolver_pago(
        uow, deps.notificaciones, contexto, reserva_id, entrada.motivo
    )
    return ReservaSalida.desde(reserva)


@router.get("/reservas/{reserva_id}/pago/comprobante", response_model=DescargaSalida)
async def comprobante_pago_reserva(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    url = await reservas.comprobante_pago(uow, deps.almacen, contexto, reserva_id)
    return DescargaSalida(url=url)


@router.get("/reservas/{reserva_id}", response_model=ReservaSalida)
async def obtener_reserva(reserva_id: UUID, uow: Uow, contexto: Contexto) -> ReservaSalida:
    return ReservaSalida.desde(await reservas.obtener(uow, contexto, reserva_id))


@router.post("/reservas/{reserva_id}/resolucion", response_model=ReservaSalida)
async def resolver_reserva(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ResolucionReservaEntrada
) -> ReservaSalida:
    reserva = await reservas.resolver(
        uow,
        deps.notificaciones,
        contexto,
        reserva_id,
        entrada.aprobar,
        entrada.motivo,
        deps.ahora_local(),
    )
    return ReservaSalida.desde(reserva)


@router.post("/reservas/{reserva_id}/cancelar", response_model=ReservaSalida)
async def cancelar_reserva(
    reserva_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: CancelacionEntrada
) -> ReservaSalida:
    reserva = await reservas.cancelar(
        uow, deps.notificaciones, contexto, reserva_id, entrada.motivo, deps.ahora_local()
    )
    return ReservaSalida.desde(reserva)


# -- comunicados ---------------------------------------------------------------------------


@router.get("/comunicados", response_model=list[ComunicadoSalida])
async def muro(
    uow: Uow, contexto: Contexto, categoria: CategoriaComunicado | None = None
) -> list[ComunicadoSalida]:
    return [ComunicadoSalida.desde(c) for c in await comunicados.listar(uow, contexto, categoria)]


@router.post("/comunicados", response_model=ComunicadoSalida, status_code=201)
async def publicar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    titulo: Annotated[str, Form(min_length=1, max_length=150)],
    contenido: Annotated[str, Form(min_length=1, max_length=40_000)],
    categoria: Annotated[CategoriaComunicado, Form()],
    fijado: Annotated[bool, Form()] = False,
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> ComunicadoSalida:
    comunicado = await comunicados.publicar(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        DatosComunicado(titulo=titulo, contenido=contenido, categoria=categoria, fijado=fijado),
        await _adjunto(adjunto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return ComunicadoSalida.desde(comunicado)


@router.put("/comunicados/{comunicado_id}", response_model=ComunicadoSalida)
async def editar_comunicado(
    comunicado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto, entrada: ComunicadoEntrada
) -> ComunicadoSalida:
    datos = DatosComunicado(
        titulo=entrada.titulo,
        contenido=entrada.contenido,
        categoria=entrada.categoria,
        fijado=entrada.fijado,
    )
    comunicado = await comunicados.editar(uow, contexto, comunicado_id, datos, deps.reloj.ahora())
    return ComunicadoSalida.desde(comunicado)


@router.delete("/comunicados/{comunicado_id}", status_code=204)
async def retirar_comunicado(comunicado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> None:
    await comunicados.retirar(uow, contexto, comunicado_id, deps.reloj.ahora())


@router.get("/comunicados/{comunicado_id}/adjunto", response_model=DescargaSalida)
async def adjunto_comunicado(
    comunicado_id: UUID, uow: Uow, deps: Deps, contexto: Contexto
) -> DescargaSalida:
    return DescargaSalida(url=await comunicados.adjunto(uow, deps.almacen, contexto, comunicado_id))


# -- PQRS ----------------------------------------------------------------------------------


@router.post("/pqrs", response_model=PqrsSalida, status_code=201)
async def radicar(
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    unidad_id: Annotated[UUID, Form(alias="unidadId")],
    tipo: Annotated[TipoPqrs, Form()],
    asunto: Annotated[str, Form(min_length=1, max_length=150)],
    descripcion: Annotated[str, Form(min_length=1, max_length=20_000)],
    evidencia: Annotated[UploadFile | None, File()] = None,
) -> PqrsSalida:
    radicada = await pqrs.radicar(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        unidad_id,
        tipo,
        asunto,
        descripcion,
        await _adjunto(evidencia, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        # Hora local: el año del radicado es el del conjunto, no el de UTC.
        deps.ahora_local(),
    )
    return PqrsSalida.desde(radicada)


@router.get("/pqrs", response_model=list[PqrsSalida])
async def listar_pqrs(
    uow: Uow, contexto: Contexto, estado: EstadoPqrs | None = None
) -> list[PqrsSalida]:
    return [PqrsSalida.desde(p) for p in await pqrs.listar(uow, contexto, estado)]


@router.get("/pqrs/resumen", response_model=ResumenPqrsSalida)
async def resumen_pqrs(uow: Uow, contexto: Contexto) -> ResumenPqrsSalida:
    return ResumenPqrsSalida.desde(await pqrs.resumen(uow, contexto))


@router.get("/pqrs/{pqrs_id}", response_model=DetallePqrsSalida)
async def detalle_pqrs(pqrs_id: UUID, uow: Uow, contexto: Contexto) -> DetallePqrsSalida:
    return DetallePqrsSalida.desde(await pqrs.detalle(uow, contexto, pqrs_id))


@router.post("/pqrs/{pqrs_id}/mensajes", response_model=DetallePqrsSalida)
async def responder_pqrs(
    pqrs_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    mensaje: Annotated[str, Form(min_length=1, max_length=20_000)],
    respuesta_oficial: Annotated[bool, Form(alias="respuestaOficial")] = False,
    adjunto: Annotated[UploadFile | None, File()] = None,
) -> DetallePqrsSalida:
    detalle = await pqrs.responder(
        uow,
        deps.almacen,
        deps.imagenes,
        deps.notificaciones,
        contexto,
        pqrs_id,
        mensaje,
        respuesta_oficial,
        await _adjunto(adjunto, deps.archivo_max_bytes),
        deps.archivo_max_bytes,
        deps.reloj.ahora(),
    )
    return DetallePqrsSalida.desde(detalle)


@router.post("/pqrs/{pqrs_id}/cerrar", response_model=DetallePqrsSalida)
async def cerrar_pqrs(pqrs_id: UUID, uow: Uow, deps: Deps, contexto: Contexto) -> DetallePqrsSalida:
    return DetallePqrsSalida.desde(await pqrs.cerrar(uow, contexto, pqrs_id, deps.reloj.ahora()))


@router.get("/pqrs/{pqrs_id}/evidencia", response_model=DescargaSalida)
async def evidencia_pqrs(
    pqrs_id: UUID,
    uow: Uow,
    deps: Deps,
    contexto: Contexto,
    mensaje_id: Annotated[UUID | None, Query(alias="mensajeId")] = None,
) -> DescargaSalida:
    return DescargaSalida(
        url=await pqrs.evidencia(uow, deps.almacen, contexto, pqrs_id, mensaje_id)
    )
