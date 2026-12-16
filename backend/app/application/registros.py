"""Vehículos y mascotas de cada unidad.

Los registran los residentes de la unidad o la administración; los guardas consultan los
vehículos. Los vehículos solo los registra y edita quien vive en la unidad (o la
administración): el propietario que no reside no los gestiona. Las razas potencialmente
peligrosas exigen póliza de responsabilidad civil. Cada alta, edición y retiro queda auditado.

Documentos de vehículos (README, 6.32): la administración define qué documentos se piden por
tipo de vehículo; quien vive en la unidad los sube y la administración aprueba el vehículo (o
lo rechaza con motivo). Cambiar la placa, el tipo o los documentos de un vehículo ya revisado
lo devuelve a revisión. Solo los aprobados participan en el sorteo de parqueaderos.
"""

import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from functools import partial
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.avisos import Avisos
from app.application.celdas_asignadas import liberar_celdas_de_vehiculos_retirados
from app.application.notificaciones import ServicioNotificaciones
from app.application.unidades import ROLES_CONTROL, exigir_ficha_de_unidad
from app.core.errores import AccesoDenegado, DatosInvalidos, NoEncontrado
from app.domain.entidades import (
    ContextoConjunto,
    DatosMascota,
    DocumentoVehiculo,
    EventoAuditoria,
    Mascota,
    RequisitoVehiculo,
    Vehiculo,
)
from app.domain.enums import EstadoVehiculo, Rol, TipoVehiculo
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    LimpiadorImagenes,
    TipoVencimiento,
    UnidadDeTrabajo,
    VencimientoMascota,
)

# Con cuánta anticipación se avisa un vencimiento de vacunas o póliza.
ANTICIPACION_VENCIMIENTO = timedelta(days=15)
# Motivo con el que se audita la celda liberada al retirar un vehículo a mano.
MOTIVO_RETIRO_VEHICULO = "RETIRO_DEL_VEHICULO"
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
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    unidad_id: UUID | None,
    estado: EstadoVehiculo | None = None,
) -> Sequence[Vehiculo]:
    if contexto.tiene_rol(Rol.ADMIN, Rol.GUARD):
        return await uow.vehiculos.listar(contexto.conjunto_id, unidad_id, estado)
    if unidad_id is None:
        raise DatosInvalidos("UNIDAD_REQUERIDA", "Indica la unidad")
    # Los órganos de control los consultan en la ficha de la unidad (sin sus documentos).
    exigir_ficha_de_unidad(contexto, unidad_id)
    return await uow.vehiculos.listar(contexto.conjunto_id, unidad_id, estado)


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
    cambio_revisado = (vehiculo.placa, vehiculo.tipo) != (anterior.placa, anterior.tipo)
    if cambio_revisado and vehiculo.estado != EstadoVehiculo.PENDIENTE:
        vehiculo = await _a_revision(uow, contexto, vehiculo)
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
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID, ahora: datetime
) -> None:
    """Da de baja el vehículo: sale del sorteo y, si tenía una celda asignada por sorteo o
    por la administración, la celda queda libre (la asignación cerrada sigue en el
    historial). Un compromiso de sorteo publicado que lo incluya ya no se puede ejecutar."""
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    await uow.vehiculos.desactivar(contexto.conjunto_id, vehiculo_id)
    await _auditar(
        uow, contexto, "RETIRAR_VEHICULO", "vehiculo", vehiculo.id, **_datos_vehiculo(vehiculo)
    )
    await liberar_celdas_de_vehiculos_retirados(
        uow, contexto.usuario.id, contexto.conjunto_id, [vehiculo.id], MOTIVO_RETIRO_VEHICULO, ahora
    )


# -- inscripción al sorteo de parqueaderos ------------------------------------------------

_NOMBRE_PLURAL = {
    TipoVehiculo.CARRO: ("carro", "carros"),
    TipoVehiculo.MOTO: ("moto", "motos"),
    TipoVehiculo.BICICLETA: ("bicicleta", "bicicletas"),
}


async def solicitar_parqueadero(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID, solicita: bool
) -> Vehiculo:
    """Inscribe o retira el vehículo del sorteo de parqueaderos (README, 6.33). La unidad no
    inscribe más vehículos de un tipo que el cupo fijado por la administración y el consejo."""
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    _exigir_habitante(contexto, vehiculo.unidad_id)
    if vehiculo.solicita_parqueadero == solicita:
        return vehiculo
    if solicita:
        configuracion = await uow.configuracion_parqueaderos.obtener(contexto.conjunto_id)
        if not configuracion.habilitado:
            raise DatosInvalidos("SIN_PARQUEADEROS", "El conjunto no tiene parqueaderos")
        cupo = configuracion.cupo_sorteo(vehiculo.tipo)
        singular, plural = _NOMBRE_PLURAL[vehiculo.tipo]
        if cupo == 0:
            raise DatosInvalidos("CUPO_SORTEO", f"El sorteo no incluye parqueaderos para {plural}")
        inscritos = [
            v
            for v in await uow.vehiculos.listar(contexto.conjunto_id, unidad_id=vehiculo.unidad_id)
            if v.solicita_parqueadero and v.tipo == vehiculo.tipo
        ]
        if len(inscritos) >= cupo:
            raise DatosInvalidos(
                "CUPO_SORTEO",
                f"Cada unidad inscribe hasta {cupo} {singular if cupo == 1 else plural} "
                "al sorteo: retira primero otro para inscribir este",
            )
    actualizado = await uow.vehiculos.solicitar_parqueadero(
        contexto.conjunto_id, vehiculo.id, solicita
    )
    await _auditar(
        uow,
        contexto,
        "INSCRIBIR_VEHICULO_SORTEO" if solicita else "RETIRAR_VEHICULO_SORTEO",
        "vehiculo",
        vehiculo.id,
        **_datos_vehiculo(vehiculo),
    )
    return actualizado


# -- documentos y revisión de vehículos ---------------------------------------------------

# Archivos por vehículo: alcanza para frente y reverso de cada documento y alguna renovación.
MAX_DOCUMENTOS_VEHICULO = 20


def _datos_requisito(requisito: RequisitoVehiculo) -> dict[str, object]:
    return {
        "tipoVehiculo": str(requisito.tipo_vehiculo),
        "nombre": requisito.nombre,
        "descripcion": requisito.descripcion,
        "pideVencimiento": requisito.pide_vencimiento,
    }


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("SOLO_ADMINISTRACION", "Solo la administración puede hacer esto")


async def requisitos_vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, tipo: TipoVehiculo | None = None
) -> Sequence[RequisitoVehiculo]:
    return await uow.requisitos_vehiculo.listar(contexto.conjunto_id, tipo)


async def _requisito(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, requisito_id: UUID
) -> RequisitoVehiculo:
    requisito = await uow.requisitos_vehiculo.por_id(contexto.conjunto_id, requisito_id)
    if requisito is None:
        raise NoEncontrado("REQUISITO_NO_ENCONTRADO", "El documento requerido no existe")
    return requisito


async def _exigir_nombre_libre(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    tipo: TipoVehiculo,
    nombre: str,
    excepto: UUID | None = None,
) -> None:
    for otro in await uow.requisitos_vehiculo.listar(contexto.conjunto_id, tipo):
        if otro.id != excepto and otro.nombre.strip().lower() == nombre.strip().lower():
            raise DatosInvalidos(
                "REQUISITO_REPETIDO", "Ya se pide un documento con ese nombre para ese tipo"
            )


async def crear_requisito_vehiculo(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    tipo: TipoVehiculo,
    nombre: str,
    descripcion: str | None,
    pide_vencimiento: bool,
) -> RequisitoVehiculo:
    _exigir_admin(contexto)
    await _exigir_nombre_libre(uow, contexto, tipo, nombre)
    requisito = await uow.requisitos_vehiculo.crear(
        contexto.conjunto_id,
        tipo,
        nombre.strip(),
        descripcion,
        pide_vencimiento,
        contexto.usuario.id,
    )
    await _auditar(
        uow,
        contexto,
        "CREAR_REQUISITO_VEHICULO",
        "requisito_vehiculo",
        requisito.id,
        **_datos_requisito(requisito),
    )
    return requisito


async def actualizar_requisito_vehiculo(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    requisito_id: UUID,
    nombre: str,
    descripcion: str | None,
    pide_vencimiento: bool,
) -> RequisitoVehiculo:
    _exigir_admin(contexto)
    anterior = await _requisito(uow, contexto, requisito_id)
    await _exigir_nombre_libre(uow, contexto, anterior.tipo_vehiculo, nombre, requisito_id)
    requisito = await uow.requisitos_vehiculo.actualizar(
        contexto.conjunto_id, requisito_id, nombre.strip(), descripcion, pide_vencimiento
    )
    await _auditar(
        uow,
        contexto,
        "ACTUALIZAR_REQUISITO_VEHICULO",
        "requisito_vehiculo",
        requisito.id,
        anterior=_datos_requisito(anterior),
        nuevo=_datos_requisito(requisito),
    )
    return requisito


async def retirar_requisito_vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, requisito_id: UUID
) -> None:
    """Deja de pedirse a los vehículos que se revisen en adelante; los documentos ya subidos
    se conservan y las aprobaciones ya dadas no cambian."""
    _exigir_admin(contexto)
    requisito = await _requisito(uow, contexto, requisito_id)
    await uow.requisitos_vehiculo.desactivar(contexto.conjunto_id, requisito_id)
    await _auditar(
        uow,
        contexto,
        "RETIRAR_REQUISITO_VEHICULO",
        "requisito_vehiculo",
        requisito.id,
        **_datos_requisito(requisito),
    )


async def documentos_vehiculo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo_id: UUID
) -> Sequence[DocumentoVehiculo]:
    await _vehiculo(uow, contexto, vehiculo_id)
    return await uow.vehiculos.documentos(contexto.conjunto_id, vehiculo_id)


async def _a_revision(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, vehiculo: Vehiculo
) -> Vehiculo:
    """Un cambio en un vehículo ya revisado lo devuelve a revisión de la administración."""
    actualizado = await uow.vehiculos.revisar(
        contexto.conjunto_id, vehiculo.id, EstadoVehiculo.PENDIENTE, None, None
    )
    await _auditar(
        uow,
        contexto,
        "VEHICULO_A_REVISION",
        "vehiculo",
        vehiculo.id,
        estadoAnterior=str(vehiculo.estado),
    )
    return actualizado


async def subir_documento_vehiculo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    requisito_id: UUID,
    vence_en: date | None,
    nombre_archivo: str,
    contenido: bytes,
    max_bytes: int,
    hoy: date,
) -> DocumentoVehiculo:
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    _exigir_habitante(contexto, vehiculo.unidad_id)
    requisito = await _requisito(uow, contexto, requisito_id)
    if requisito.tipo_vehiculo != vehiculo.tipo:
        raise DatosInvalidos("REQUISITO_OTRO_TIPO", "Ese documento no se pide para este vehículo")
    if requisito.pide_vencimiento:
        if vence_en is None:
            raise DatosInvalidos(
                "VENCIMIENTO_REQUERIDO", f"Indica cuándo vence: {requisito.nombre}"
            )
        if vence_en < hoy:
            raise DatosInvalidos("DOCUMENTO_VENCIDO", f"{requisito.nombre} ya está vencido")
    else:
        vence_en = None
    existentes = await uow.vehiculos.documentos(contexto.conjunto_id, vehiculo_id)
    if len(existentes) >= MAX_DOCUMENTOS_VEHICULO:
        raise DatosInvalidos(
            "DEMASIADOS_DOCUMENTOS",
            f"Un vehículo admite hasta {MAX_DOCUMENTOS_VEHICULO} archivos; quita los que sobren",
        )
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "vehiculos",
        nombre_archivo,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        limpiador=limpiador,
    )
    documento = await uow.vehiculos.agregar_documento(
        contexto.conjunto_id, vehiculo_id, requisito_id, archivo.id, vence_en, contexto.usuario.id
    )
    await _auditar(
        uow,
        contexto,
        "SUBIR_DOCUMENTO_VEHICULO",
        "vehiculo",
        vehiculo_id,
        requisito=requisito.nombre,
        archivo=archivo.nombre,
        venceEn=_iso(vence_en),
    )
    if vehiculo.estado != EstadoVehiculo.PENDIENTE:
        await _a_revision(uow, contexto, vehiculo)
    return documento


async def quitar_documento_vehiculo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    documento_id: UUID,
) -> None:
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    _exigir_habitante(contexto, vehiculo.unidad_id)
    archivo_id = await uow.vehiculos.quitar_documento(
        contexto.conjunto_id, vehiculo_id, documento_id
    )
    if archivo_id is None:
        raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")
    for llave in await uow.archivos.eliminar(contexto.conjunto_id, [archivo_id]):
        uow.al_confirmar(partial(almacen.eliminar, llave))
    await _auditar(
        uow,
        contexto,
        "QUITAR_DOCUMENTO_VEHICULO",
        "vehiculo",
        vehiculo_id,
        documento=str(documento_id),
    )
    if vehiculo.estado != EstadoVehiculo.PENDIENTE:
        await _a_revision(uow, contexto, vehiculo)


async def url_documento_vehiculo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    documento_id: UUID,
) -> str:
    for documento in await documentos_vehiculo(uow, contexto, vehiculo_id):
        if documento.id == documento_id:
            return await url_de(almacen, documento.archivo)
    raise NoEncontrado("DOCUMENTO_NO_ENCONTRADO", "El documento no existe")


def faltantes(
    requisitos: Sequence[RequisitoVehiculo],
    documentos: Sequence[DocumentoVehiculo],
    hoy: date,
) -> list[str]:
    """Los documentos requeridos sin un archivo vigente (los que vencen, con fecha >= hoy)."""
    vigentes = {d.requisito_id for d in documentos if d.vence_en is None or d.vence_en >= hoy}
    return [r.nombre for r in requisitos if r.id not in vigentes]


async def _avisar_revision(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    vehiculo: Vehiculo,
    titulo: str,
    cuerpo: str,
) -> None:
    membresias = await uow.membresias.buscar(vehiculo.conjunto_id, unidad_id=vehiculo.unidad_id)
    await notificaciones.notificar(
        uow,
        vehiculo.conjunto_id,
        [m.usuario for m in membresias],
        AvisoInmediato(
            tipo="REVISION_VEHICULO",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=f"/unidades/{vehiculo.unidad_id}",
            etiqueta=f"vehiculo-{vehiculo.id}",
        ),
    )


async def aprobar_vehiculo(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    hoy: date,
) -> Vehiculo:
    _exigir_admin(contexto)
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    if vehiculo.estado == EstadoVehiculo.APROBADO:
        raise DatosInvalidos("VEHICULO_YA_APROBADO", "El vehículo ya está aprobado")
    requisitos = await uow.requisitos_vehiculo.listar(contexto.conjunto_id, vehiculo.tipo)
    documentos = await uow.vehiculos.documentos(contexto.conjunto_id, vehiculo_id)
    pendientes = faltantes(requisitos, documentos, hoy)
    if pendientes:
        raise DatosInvalidos(
            "DOCUMENTOS_INCOMPLETOS", "Faltan documentos vigentes: " + ", ".join(pendientes)
        )
    aprobado = await uow.vehiculos.revisar(
        contexto.conjunto_id, vehiculo_id, EstadoVehiculo.APROBADO, None, contexto.usuario.id
    )
    await _auditar(uow, contexto, "APROBAR_VEHICULO", "vehiculo", vehiculo_id, placa=vehiculo.placa)
    await _avisar_revision(
        uow,
        notificaciones,
        aprobado,
        "Vehículo aprobado",
        f"La administración aprobó el vehículo {aprobado.placa}.",
    )
    return aprobado


async def rechazar_vehiculo(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    vehiculo_id: UUID,
    motivo: str,
) -> Vehiculo:
    _exigir_admin(contexto)
    vehiculo = await _vehiculo(uow, contexto, vehiculo_id)
    if vehiculo.estado == EstadoVehiculo.RECHAZADO:
        raise DatosInvalidos("VEHICULO_YA_RECHAZADO", "El vehículo ya está rechazado")
    rechazado = await uow.vehiculos.revisar(
        contexto.conjunto_id,
        vehiculo_id,
        EstadoVehiculo.RECHAZADO,
        motivo.strip(),
        contexto.usuario.id,
    )
    await _auditar(
        uow,
        contexto,
        "RECHAZAR_VEHICULO",
        "vehiculo",
        vehiculo_id,
        placa=vehiculo.placa,
        motivo=motivo.strip(),
    )
    await _avisar_revision(
        uow,
        notificaciones,
        rechazado,
        "Vehículo rechazado",
        f"{rechazado.placa}: {motivo.strip()}",
    )
    return rechazado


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
    exigir_ficha_de_unidad(contexto, unidad_id)
    if not contexto.residencias(unidad_id) and contexto.tiene_rol(*ROLES_CONTROL):
        # Los órganos de control ven, en lectura, las mascotas vigentes de la unidad (como la
        # administración); los adjuntos (carné y póliza) siguen sin estar a su alcance.
        return await uow.mascotas.listar(contexto.conjunto_id, unidad_id)
    # El residente ve las registradas desde que ve el historial de la unidad: el arrendatario
    # nuevo no ve las mascotas del ocupante anterior.
    return await uow.mascotas.listar(
        contexto.conjunto_id, unidad_id, contexto.historial_desde(unidad_id)
    )


async def _mascota(uow: UnidadDeTrabajo, contexto: ContextoConjunto, mascota_id: UUID) -> Mascota:
    mascota = await uow.mascotas.por_id(contexto.conjunto_id, mascota_id)
    visible = mascota is not None and (
        contexto.tiene_rol(Rol.ADMIN)
        or (
            bool(contexto.residencias(mascota.unidad_id))
            and (
                mascota.creada_en is None
                or contexto.ve_historial(mascota.unidad_id, mascota.creada_en)
            )
        )
    )
    if mascota is None or not visible:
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
