"""Política de tratamiento de datos personales (Ley 1581 de 2012)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, ServicioNoDisponible
from app.domain.entidades import EventoAuditoria, NuevaPoliticaDatos, PoliticaDatos, Usuario
from app.domain.puertos import Reloj, UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class EstadoConsentimiento:
    politica: PoliticaDatos | None
    aceptada: bool


async def estado_consentimiento(
    uow: UnidadDeTrabajo, reloj: Reloj, usuario: Usuario
) -> EstadoConsentimiento:
    politica = await uow.politicas.vigente(reloj.ahora())
    if politica is None:
        return EstadoConsentimiento(politica=None, aceptada=False)
    return EstadoConsentimiento(
        politica=politica, aceptada=await uow.politicas.acepto(usuario.id, politica.id)
    )


async def exigir_consentimiento(uow: UnidadDeTrabajo, reloj: Reloj, usuario: Usuario) -> None:
    estado = await estado_consentimiento(uow, reloj, usuario)
    if estado.politica is None:
        raise ServicioNoDisponible(
            "POLITICA_DATOS_NO_PUBLICADA",
            "La plataforma aún no tiene publicada la política de tratamiento de datos",
        )
    if not estado.aceptada:
        raise AccesoDenegado(
            "HABEAS_DATA_REQUERIDO", "Debes aceptar la política de tratamiento de datos"
        )


async def aceptar_politica(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    usuario: Usuario,
    politica_id: UUID,
    ip: str | None,
    user_agent: str | None,
) -> None:
    vigente = await uow.politicas.vigente(reloj.ahora())
    if vigente is None or vigente.id != politica_id:
        raise Conflicto(
            "POLITICA_NO_VIGENTE", "Solo se puede aceptar la versión vigente de la política"
        )
    await uow.politicas.registrar_aceptacion(usuario.id, politica_id, ip, user_agent)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ACEPTAR_POLITICA_DATOS",
            entidad="politica_datos",
            entidad_id=str(politica_id),
            usuario_id=usuario.id,
            datos={"version": vigente.version},
        )
    )


async def publicar_politica(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    zona_horaria: ZoneInfo,
    publicador: Usuario,
    version: str,
    texto: str,
    vigente_desde: date | None,
) -> PoliticaDatos:
    """Publica una versión que rige desde el inicio de ``vigente_desde`` en la hora local;
    vacío o el día de hoy = desde este momento."""
    version, texto = version.strip(), texto.strip()
    if not version or not texto:
        raise DatosInvalidos("POLITICA_INCOMPLETA", "La versión y el texto son obligatorios")
    ahora = reloj.ahora()
    hoy = ahora.astimezone(zona_horaria).date()
    dia = vigente_desde or hoy
    inicio = ahora if dia == hoy else datetime.combine(dia, time.min, tzinfo=zona_horaria)
    if dia < hoy:
        raise DatosInvalidos(
            "VIGENCIA_PASADA", "La vigencia de una política no puede empezar en el pasado"
        )
    if any(p.version == version for p in await uow.politicas.listar()):
        raise Conflicto("VERSION_EXISTENTE", "Ya existe una política con esa versión")
    politica = await uow.politicas.publicar(
        NuevaPoliticaDatos(
            version=version, texto=texto, vigente_desde=inicio, publicada_por_id=publicador.id
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PUBLICAR_POLITICA_DATOS",
            entidad="politica_datos",
            entidad_id=str(politica.id),
            usuario_id=publicador.id,
            datos={"version": version, "vigenteDesde": inicio.isoformat()},
        )
    )
    return politica


async def listar_politicas(uow: UnidadDeTrabajo) -> Sequence[PoliticaDatos]:
    return await uow.politicas.listar()
