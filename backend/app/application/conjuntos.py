"""Conjuntos residenciales (plataforma) y consulta del conjunto activo."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.application import suscripciones
from app.core.errores import Conflicto, NoEncontrado
from app.domain.entidades import Conjunto, EventoAuditoria, NuevoConjunto, Usuario
from app.domain.enums import Periodicidad
from app.domain.puertos import Reloj, UnidadDeTrabajo
from app.domain.suscripciones import Suscripcion


@dataclass(frozen=True, slots=True)
class DatosConjunto:
    nombre: str
    nit: str
    direccion: str
    ciudad: str
    telefono: str | None
    email_administracion: str | None


@dataclass(frozen=True, slots=True)
class SuscripcionInicial:
    """Lo que el SUPER_ADMIN elige al dar de alta el conjunto: la versión de la tarifa (la
    vigente en la fecha de inicio), la periodicidad y la fecha de inicio."""

    tarifa_id: UUID
    periodicidad: Periodicidad
    fecha_inicio: date


@dataclass(frozen=True, slots=True)
class AltaConjunto:
    conjunto: Conjunto
    suscripcion: Suscripcion


async def crear_conjunto(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    creador: Usuario,
    datos: DatosConjunto,
    inicial: SuscripcionInicial,
    hoy: date,
) -> AltaConjunto:
    """Alta de un conjunto con su suscripción en la misma transacción: no existe un conjunto
    nuevo sin suscripción. La suscripción empieza en prueba con los días de la tarifa elegida
    (o se factura desde el primer día si la tarifa no da prueba). Si la suscripción no se puede
    crear (sin tarifa vigente, tarifa distinta a la vigente, sin datos de facturación, inicio
    pasado), no se crea el conjunto.

    Toma primero el candado de la facturación de suscripciones (orden de la revisión 0028)."""
    await uow.suscripciones.bloquear_facturacion()
    nit = datos.nit.strip()
    if await uow.conjuntos.por_nit(nit) is not None:
        raise Conflicto("NIT_EXISTENTE", "Ya existe un conjunto con ese NIT")
    conjunto = await uow.conjuntos.crear(
        NuevoConjunto(
            nombre=datos.nombre.strip(),
            nit=nit,
            direccion=datos.direccion.strip(),
            ciudad=datos.ciudad.strip(),
            telefono=datos.telefono.strip() if datos.telefono else None,
            email_administracion=datos.email_administracion,
            creado_por_id=creador.id,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="CREAR_CONJUNTO",
            entidad="conjunto",
            entidad_id=str(conjunto.id),
            usuario_id=creador.id,
            conjunto_id=conjunto.id,
            datos={"nombre": conjunto.nombre, "nit": conjunto.nit},
        )
    )
    suscripcion = await suscripciones.crear_suscripcion(
        uow,
        reloj,
        creador,
        conjunto.id,
        inicial.periodicidad,
        inicial.fecha_inicio,
        hoy,
        tarifa_id=inicial.tarifa_id,
    )
    return AltaConjunto(conjunto, suscripcion)


async def listar_conjuntos(uow: UnidadDeTrabajo) -> Sequence[Conjunto]:
    return await uow.conjuntos.listar()


async def obtener_conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto
