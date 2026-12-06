"""Vehículos y mascotas de cada unidad.

Los registran los residentes de la unidad o la administración; los guardas consultan los
vehículos. Los vehículos solo los registra y edita quien vive en la unidad (o la
administración): el propietario que no reside no los gestiona. Las razas potencialmente
peligrosas exigen póliza de responsabilidad civil. Cada alta, edición y retiro queda auditado.
"""

import re
from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.avisos import Avisos
from app.core.errores import AccesoDenegado, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, DatosMascota, EventoAuditoria, Mascota, Vehiculo
from app.domain.enums import Rol, TipoVehiculo
from app.domain.puertos import (
    AlmacenArchivos,
    LimpiadorImagenes,
    TipoVencimiento,
    UnidadDeTrabajo,
    VencimientoMascota,
)

# Con cuánta anticipación se avisa un vencimiento de vacunas o póliza.
ANTICIPACION_VENCIMIENTO = timedelta(days=15)
_PLACA = re.compile(r"^[A-Z0-9]{3,8}$")


def _puede_editar(contexto: ContextoConjunto, unidad_id: UUID) -> bool:
    return contexto.tiene_rol(Rol.ADMIN) or bool(contexto.residencias(unidad_id))


def _exigir_edicion(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    if not _puede_editar(contexto, unidad_id):
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


def _exigir_habitante(contexto: ContextoConjunto, unidad_id: UUID) -> None:
    """Los vehículos los registra y edita quien vive en la unidad, o la administración."""
    if contexto.tiene_rol(Rol.ADMIN) or contexto.habita(unidad_id):
        return
    raise AccesoDenegado(
        "SOLO_QUIEN_RESIDE", "Solo quien vive en la unidad puede registrar o editar sus vehículos"
    )


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    **datos: object,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=dict(datos),
        )
    )


def _datos_vehiculo(vehiculo: Vehiculo) -> dict[str, object]:
    return {
        "unidadId": str(vehiculo.unidad_id),
        "placa": vehiculo.placa,
        "tipo": str(vehiculo.tipo),
        "marcaColor": vehiculo.marca_color,
    }


def _datos_mascota(mascota: Mascota) -> dict[str, object]:
    datos = mascota.datos
    return {
        "unidadId": str(mascota.unidad_id),
        "nombre": datos.nombre,
        "especie": datos.especie,
        "raza": datos.raza,
        "potencialmentePeligrosa": datos.potencialmente_peligrosa,
        "vacunasVigentesHasta": _iso(datos.vacunas_vigentes_hasta),
        "polizaVence": _iso(datos.poliza_vence),
    }


def _iso(fecha: date | None) -> str | None:
    return fecha.isoformat() if fecha else None


async def _exigir_unidad(uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID) -> None:
    _exigir_edicion(contexto, unidad_id)
    unidad = await uow.unidades.por_id(contexto.conjunto_id, unidad_id)
    if unidad is None or not unidad.activa:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")


def normalizar_placa(placa: str) -> str:
    limpia = re.sub(r"[\s-]", "", placa).upper()
    if not _PLACA.match(limpia):
        raise DatosInvalidos("PLACA_INVALIDA", "La placa debe tener entre 3 y 8 letras o números")
    return limpia


# -- vehículos ---------------------------------------------------------------------------


async def vehiculos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID | None
) -> Sequence[Vehiculo]:
    if contexto.tiene_rol(Rol.ADMIN, Rol.GUARD):
        return await uow.vehiculos.listar(contexto.conjunto_id, unidad_id)
    if unidad_id is None:
        raise DatosInvalidos("UNIDAD_REQUERIDA", "Indica la unidad")
    _exigir_edicion(contexto, unidad_id)
    return await uow.vehiculos.listar(contexto.conjunto_id, unidad_id)


async def _vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID
) -> Vehiculo:
    vehiculo = await uow.vehiculos.por_id(contexto.conjunto_id, vehiculo_id)
    if vehiculo is None or not _puede_editar(contexto, vehiculo.unidad_id):
        raise NoEncontrado("VEHICULO_NO_ENCONTRADO", "El vehículo no existe")
    return vehiculo


async def registrar_vehiculo(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    placa: str,
    tipo: TipoVehiculo,
    marca_color: str | None,
) -> Vehiculo:
    await _exigir_unidad(uow, contexto, unidad_id)
    _exigir_habitante(contexto, unidad_id)
    vehiculo = await uow.vehiculos.crear(
        contexto.conjunto_id,
        unidad_id,
        normalizar_placa(placa),
        tipo,
        marca_color,
        contexto.usuario.id,
    )
    await _auditar(
        uow, contexto, "REGISTRAR_VEHICULO", "vehiculo", vehiculo.id, **_datos_vehiculo(vehiculo)
    )
    return vehiculo


async def actualizar_vehiculo(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    placa: str,
    tipo: TipoVehiculo,
    marca_color: str | None,
) -> Vehiculo:
    anterior = await _vehiculo(uow, contexto, vehiculo_id)
    _exigir_habitante(contexto, anterior.unidad_id)
    vehiculo = await uow.vehiculos.actualizar(
        contexto.conjunto_id, vehiculo_id, normalizar_placa(placa), tipo, marca_color
    )
    await _auditar(
        uow,
        contexto,
        "ACTUALIZAR_VEHICULO",
        "vehiculo",
        vehiculo.id,
        anterior=_datos_vehiculo(anterior),
        nuevo=_datos_vehiculo(vehiculo),
    )
    return vehiculo


async def retirar_vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID
) -> None:
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    await uow.vehiculos.desactivar(contexto.conjunto_id, vehiculo_id)
    await _auditar(
        uow, contexto, "RETIRAR_VEHICULO", "vehiculo", vehiculo.id, **_datos_vehiculo(vehiculo)
    )


# -- mascotas ----------------------------------------------------------------------------


def _validar_mascota(datos: DatosMascota) -> None:
    if datos.potencialmente_peligrosa and datos.poliza_vence is None:
        raise DatosInvalidos(
            "POLIZA_REQUERIDA",
            "Las razas potencialmente peligrosas requieren póliza de responsabilidad civil",
        )


async def mascotas(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID | None
) -> Sequence[Mascota]:
    if contexto.tiene_rol(Rol.ADMIN):
        return await uow.mascotas.listar(contexto.conjunto_id, unidad_id)
    if unidad_id is None:
        raise DatosInvalidos("UNIDAD_REQUERIDA", "Indica la unidad")
    _exigir_edicion(contexto, unidad_id)
    return await uow.mascotas.listar(contexto.conjunto_id, unidad_id)


async def _mascota(uow: UnidadDeTrabajo, contexto: ContextoConjunto, mascota_id: UUID) -> Mascota:
    mascota = await uow.mascotas.por_id(contexto.conjunto_id, mascota_id)
    if mascota is None or not _puede_editar(contexto, mascota.unidad_id):
        raise NoEncontrado("MASCOTA_NO_ENCONTRADA", "La mascota no existe")
    return mascota


async def registrar_mascota(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID, datos: DatosMascota
) -> Mascota:
    await _exigir_unidad(uow, contexto, unidad_id)
    _validar_mascota(datos)
    mascota = await uow.mascotas.crear(contexto.conjunto_id, unidad_id, datos)
    await _auditar(
        uow, contexto, "REGISTRAR_MASCOTA", "mascota", mascota.id, **_datos_mascota(mascota)
    )
    return mascota


async def actualizar_mascota(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, mascota_id: UUID, datos: DatosMascota
) -> Mascota:
    anterior = await _mascota(uow, contexto, mascota_id)
    _validar_mascota(datos)
    mascota = await uow.mascotas.actualizar(contexto.conjunto_id, mascota_id, datos)
    await _auditar(
        uow,
        contexto,
        "ACTUALIZAR_MASCOTA",
        "mascota",
        mascota.id,
        anterior=_datos_mascota(anterior),
        nuevo=_datos_mascota(mascota),
    )
    return mascota


async def adjuntar_a_mascota(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    mascota_id: UUID,
    tipo: TipoVencimiento,
    nombre_archivo: str,
    contenido: bytes,
    max_bytes: int,
) -> Mascota:
    await _mascota(uow, contexto, mascota_id)
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "mascotas",
        nombre_archivo,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        limpiador=limpiador,
    )
    return await uow.mascotas.asignar_archivo(contexto.conjunto_id, mascota_id, tipo, archivo.id)


async def url_adjunto_mascota(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    mascota_id: UUID,
    tipo: TipoVencimiento,
) -> str:
    mascota = await _mascota(uow, contexto, mascota_id)
    return await url_de(almacen, mascota.carne_vacunas if tipo == "VACUNAS" else mascota.poliza)


async def retirar_mascota(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, mascota_id: UUID
) -> None:
    mascota = await _mascota(uow, contexto, mascota_id)
    await uow.mascotas.desactivar(contexto.conjunto_id, mascota_id)
    await _auditar(
        uow, contexto, "RETIRAR_MASCOTA", "mascota", mascota.id, **_datos_mascota(mascota)
    )


async def vencimientos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date
) -> Sequence[VencimientoMascota]:
    return await uow.mascotas.vencimientos(contexto.conjunto_id, hoy + ANTICIPACION_VENCIMIENTO)


async def recordar_vencimientos(uow: UnidadDeTrabajo, avisos: Avisos, hoy: date) -> int:
    """Tarea periódica: avisa a los residentes de la unidad y a la administración."""
    enviados = 0
    for vencimiento in await uow.mascotas.por_recordar(hoy + ANTICIPACION_VENCIMIENTO):
        conjunto = await uow.conjuntos.por_id(vencimiento.conjunto_id)
        if conjunto is None:
            continue
        residentes = await uow.membresias.buscar(
            conjunto.id, rol=Rol.RESIDENT, unidad_id=vencimiento.unidad_id
        )
        administradores = await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN)
        destinatarios = [m.usuario.email for m in (*residentes, *administradores)]
        await avisos.vencimiento_mascota(uow, conjunto, vencimiento, destinatarios, hoy)
        await uow.mascotas.marcar_recordatorio(vencimiento)
        enviados += 1
    return enviados
