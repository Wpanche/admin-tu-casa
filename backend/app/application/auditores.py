"""Propietarios auditores (sección 6.12).

Los propietarios se inscriben en una lista de disponibilidad. Cada mes se sortean los auditores
del mes siguiente (desde el día 25; antes de esa fecha se completa el mes en curso):
    - Se descarta a quien tenga un rol de administración, consejo o revisoría, a quien ya no
      sea propietario de la unidad inscrita, a quien sea proveedor del conjunto (su documento
      coincide con el NIT de un proveedor con egresos en el último año), a quien esté
      en mora si así se configura y a quien ya tuvo turno en ese mes.
    - Rotación: primero quien menos turnos ha cumplido, luego quien lleva más tiempo sin
      auditar; nadie audita dos meses seguidos salvo que sea el único candidato.
    - Entre empatados decide el SHA-256 de ``semilla:usuario``. La semilla es aleatoria y queda
      registrada con la lista ordenada de candidatos: cualquiera puede reproducir el orden.

Sin documento de identidad registrado no se puede descartar que sea proveedor: no es elegible
(ni se inscribe). Mientras tenga una inscripción activa o un turno vigente no puede cambiar el
documento (sí registrarlo si no lo tenía). La misma regla se revalida al aceptar.

El sorteado acepta (con el compromiso de confidencialidad) dentro del plazo; si declina o no
responde, se sortea un reemplazo. Al aceptar recibe el rol AUDITOR, de solo lectura, desde el
primer día del mes hasta el fin del plazo de cierre. Si no presenta el informe de cierre a
tiempo el turno queda SIN_CIERRE. Si durante el turno deja de ser propietario de la unidad o
asume un rol de administración, consejo o revisoría, la tarea periódica le retira el turno
(REVOCADO, sin rol AUDITOR) y se sortea un reemplazo si el mes no ha terminado.
"""

import calendar
import logging
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.notificaciones import ServicioNotificaciones
from app.application.reservas import unidad_en_mora
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import periodo_de
from app.domain.entidades import ContextoConjunto, EventoAuditoria, NuevaMembresia, Usuario
from app.domain.enums import (
    ROLES_DE_CONTROL,
    EstadoCompromisoSorteo,
    EstadoTurnoAuditoria,
    EtapaConjunto,
    Rol,
    TipoResidente,
)
from app.domain.puertos import AvisoInmediato, UnidadDeTrabajo
from app.domain.sorteos import coincide, huella
from app.domain.transparencia import (
    Candidato,
    CandidatoOrdenado,
    CompromisoSorteoAuditoria,
    Inscripcion,
    NuevoCompromisoAuditoria,
    NuevoTurno,
    TurnoAuditoria,
    lista_auditores,
    ordenar_candidatos,
)

_log = logging.getLogger(__name__)

DIA_SORTEO = 25
# Un proveedor con egresos en el último año no puede auditar.
DIAS_CONFLICTO = 365
_MAX_INFORME = 5000
_VIGENTES = frozenset({EstadoTurnoAuditoria.ASIGNADO, EstadoTurnoAuditoria.ACEPTADO})
_ROLES_INCOMPATIBLES = (Rol.ADMIN, Rol.CONSEJO, Rol.REVISOR_FISCAL)
# Turnos que no ocupan el cupo del mes: se sortea quien los reemplace.
_LIBERAN_CUPO = frozenset({EstadoTurnoAuditoria.DECLINADO, EstadoTurnoAuditoria.REVOCADO})
_SIN_CUPOS = "Los cupos del mes ya están completos"


@dataclass(frozen=True, slots=True)
class Mes:
    periodo: str
    inicio: date
    fin: date


def mes(periodo: str) -> Mes:
    anio, numero = (int(p) for p in periodo.split("-"))
    ultimo = calendar.monthrange(anio, numero)[1]
    return Mes(periodo, date(anio, numero, 1), date(anio, numero, ultimo))


def periodo_objetivo(hoy: date) -> str:
    """Desde el día del sorteo se prepara el mes siguiente; antes, se completa el actual."""
    if hoy.day < DIA_SORTEO:
        return periodo_de(hoy)
    siguiente = hoy.replace(day=1) + timedelta(days=32)
    return periodo_de(siguiente)


def periodo_anterior(periodo: str) -> str:
    return periodo_de(mes(periodo).inicio - timedelta(days=1))


def _documento(texto: str | None) -> str:
    return "".join(c for c in (texto or "") if c.isdigit())


async def _usuarios(uow: UnidadDeTrabajo, conjunto_id: UUID, *roles: Rol) -> list[Usuario]:
    usuarios: list[Usuario] = []
    for rol in roles:
        usuarios.extend(m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=rol))
    return usuarios


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    usuarios: Sequence[Usuario],
    titulo: str,
    cuerpo: str,
    etiqueta: str,
) -> None:
    await notificaciones.notificar(
        uow,
        conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="AUDITORIA",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta="/control?pestana=auditores",
            etiqueta=etiqueta,
        ),
    )


async def _auditar(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    usuario_id: UUID | None,
    accion: str,
    entidad_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="turno_auditoria",
            entidad_id=str(entidad_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos,
        )
    )


# -- inscripción -----------------------------------------------------------------------------


def _es_propietario(contexto: ContextoConjunto, unidad_id: UUID) -> bool:
    return any(
        m.tipo_residente == TipoResidente.PROPIETARIO for m in contexto.residencias(unidad_id)
    )


async def inscribirse(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID, ahora: datetime
) -> Inscripcion:
    if not _es_propietario(contexto, unidad_id):
        raise AccesoDenegado(
            "SOLO_PROPIETARIOS", "Solo los propietarios de la unidad pueden inscribirse"
        )
    if contexto.tiene_rol(*_ROLES_INCOMPATIBLES):
        raise Conflicto(
            "ROL_INCOMPATIBLE",
            "La administración, el consejo y la revisoría fiscal no pueden ser auditores",
        )
    if not _documento(contexto.usuario.documento_identidad):
        raise DatosInvalidos(
            "DOCUMENTO_REQUERIDO",
            "Registra tu documento de identidad en tu perfil antes de inscribirte",
        )
    inscripcion = await uow.auditores.inscribir(
        contexto.conjunto_id, contexto.usuario.id, unidad_id, ahora
    )
    if inscripcion is None:
        raise Conflicto("YA_INSCRITO", "Ya estás en la lista de disponibilidad")
    return inscripcion


async def retirarse(uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime) -> None:
    # La lista de un compromiso publicado no cambia: retirarse sacaría a alguien de un sorteo
    # cuyo hash ya se conoce. Se espera al sorteo o se anula el compromiso (con motivo).
    if await uow.auditores.compromisos_con_usuario(contexto.conjunto_id, contexto.usuario.id):
        raise Conflicto(
            "COMPROMISO_PUBLICADO",
            "Estás en la lista de un sorteo con compromiso publicado: podrás retirarte cuando "
            "se realice o si la administración o el consejo anulan el compromiso",
        )
    if not await uow.auditores.retirar(contexto.conjunto_id, contexto.usuario.id, ahora):
        raise NoEncontrado("SIN_INSCRIPCION", "No estás en la lista de disponibilidad")


async def inscripciones(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Inscripcion]:
    """La administración y los órganos de control ven la lista; un propietario, la suya."""
    if contexto.tiene_rol(*ROLES_DE_CONTROL):
        return await uow.auditores.inscripciones(contexto.conjunto_id)
    return await uow.auditores.inscripciones(contexto.conjunto_id, usuario_id=contexto.usuario.id)


# -- sorteo ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Filtro:
    """Lo que se consulta una sola vez por conjunto para decidir la elegibilidad."""

    proveedores: set[str]
    excluir_en_mora: bool


async def _filtro(uow: UnidadDeTrabajo, conjunto_id: UUID, hoy: date) -> _Filtro:
    configuracion = await uow.auditores.configuracion(conjunto_id)
    proveedores = await uow.auditores.documentos_proveedores(
        conjunto_id, hoy - timedelta(days=DIAS_CONFLICTO)
    )
    return _Filtro(proveedores, configuracion.excluir_en_mora)


async def motivo_inelegible(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    candidato: Candidato | None,
    filtro: _Filtro,
    hoy: date,
) -> str | None:
    """Regla única de elegibilidad, la misma del sorteo y de la aceptación. ``candidato`` viene
    del repositorio, que ya descarta a quien no es propietario de la unidad o tiene un rol de
    administración, consejo o revisoría (None). Además:

    - Sin documento de identidad no se puede verificar que no sea proveedor: no es elegible.
    - Su documento coincide con el NIT de un proveedor con egresos en el último año.
    - Su unidad está en mora, si el conjunto lo configuró."""
    if candidato is None:
        return "Ya no eres propietario de la unidad o tienes un rol incompatible con la auditoría"
    documento = _documento(candidato.documento)
    if not documento:
        return "Registra tu documento de identidad en tu perfil para poder auditar"
    if documento in filtro.proveedores:
        return "Eres proveedor del conjunto"
    if filtro.excluir_en_mora and await unidad_en_mora(uow, conjunto_id, candidato.unidad_id, hoy):
        return "Tu unidad está en mora"
    return None


async def _elegibles(
    uow: UnidadDeTrabajo, conjunto_id: UUID, periodo: str, hoy: date
) -> list[Candidato]:
    ya_sorteados = {t.auditor_id for t in await uow.auditores.turnos(conjunto_id, periodo=periodo)}
    filtro = await _filtro(uow, conjunto_id, hoy)
    elegibles: list[Candidato] = []
    for candidato in await uow.auditores.candidatos(conjunto_id, hoy):
        if candidato.usuario_id in ya_sorteados:
            continue
        if await motivo_inelegible(uow, conjunto_id, candidato, filtro, hoy) is None:
            elegibles.append(candidato)
    return elegibles


def _registro(ordenados: Sequence[CandidatoOrdenado]) -> list[dict[str, object]]:
    return [
        {
            "usuarioId": str(o.candidato.usuario_id),
            "turnos": o.candidato.turnos,
            "ultimoPeriodo": o.candidato.ultimo_periodo,
            "desempate": o.desempate,
        }
        for o in ordenados
    ]


async def _cupos(uow: UnidadDeTrabajo, conjunto_id: UUID, periodo: str) -> int:
    configuracion = await uow.auditores.configuracion(conjunto_id)
    vigentes = [
        t
        for t in await uow.auditores.turnos(conjunto_id, periodo=periodo)
        if t.estado not in _LIBERAN_CUPO
    ]
    return configuracion.auditores_por_mes - len(vigentes)


async def _auditar_compromiso(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    usuario_id: UUID | None,
    accion: str,
    compromiso: CompromisoSorteoAuditoria,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="compromiso_sorteo_auditoria",
            entidad_id=str(compromiso.id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos,
        )
    )


async def _publicar_compromiso(
    uow: UnidadDeTrabajo, conjunto_id: UUID, periodo: str, hoy: date, ahora: datetime
) -> CompromisoSorteoAuditoria | None:
    """Publica el compromiso del sorteo: la lista de elegibles de hoy y el hash de una semilla
    nueva, que queda en secreto hasta el sorteo."""
    elegibles = await _elegibles(uow, conjunto_id, periodo, hoy)
    if not elegibles:
        return None
    configuracion = await uow.auditores.configuracion(conjunto_id)
    semilla = secrets.token_hex(32)
    lista = lista_auditores(periodo, elegibles)
    compromiso = await uow.auditores.publicar_compromiso(
        NuevoCompromisoAuditoria(
            conjunto_id=conjunto_id,
            periodo=periodo,
            publicado_en=ahora,
            ejecutable_desde=ahora + timedelta(hours=configuracion.horas_compromiso_sorteo),
            hash=huella(semilla, lista),
            semilla=semilla,
            candidatos=tuple(elegibles),
            lista_canonica=lista,
        )
    )
    if compromiso is not None:
        await _auditar_compromiso(
            uow,
            conjunto_id,
            None,
            "COMPROMISO_SORTEO_AUDITORES_PUBLICADO",
            compromiso,
            {
                "periodo": periodo,
                "hash": compromiso.hash,
                "candidatos": len(compromiso.candidatos),
                "ejecutableDesde": compromiso.ejecutable_desde.isoformat(),
            },
        )
    return compromiso


async def _ejecutar_compromiso(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    compromiso: CompromisoSorteoAuditoria,
    cupos: int,
    ahora: datetime,
) -> list[TurnoAuditoria]:
    """Sortea con la semilla y la lista comprometidas: el resultado es el que cualquiera
    obtiene al repetirlo con lo publicado. Quien dejó de ser elegible después del compromiso
    puede salir sorteado; la aceptación y la tarea diaria lo revalidan y sortean un reemplazo."""
    conjunto_id, periodo = compromiso.conjunto_id, compromiso.periodo
    if not coincide(compromiso.hash, compromiso.semilla, compromiso.lista_canonica):
        _log.error("El compromiso de sorteo %s no coincide con su hash", compromiso.id)
        return []
    if not await uow.auditores.marcar_compromiso_ejecutado(compromiso.id, ahora):
        return []
    configuracion = await uow.auditores.configuracion(conjunto_id)
    ordenados = ordenar_candidatos(
        compromiso.candidatos, compromiso.semilla, periodo_anterior(periodo)
    )
    registro = _registro(ordenados)
    del_mes = mes(periodo)
    creados: list[TurnoAuditoria] = []
    for elegido in ordenados[:cupos]:
        turno = await uow.auditores.crear_turno(
            NuevoTurno(
                conjunto_id=conjunto_id,
                periodo=periodo,
                auditor_id=elegido.candidato.usuario_id,
                unidad_id=elegido.candidato.unidad_id,
                semilla=compromiso.semilla,
                candidatos=registro,
                sorteado_en=ahora,
                acepta_antes_de=ahora + timedelta(days=configuracion.dias_aceptar),
                inicio=del_mes.inicio,
                fin=del_mes.fin,
                fin_cierre=del_mes.fin + timedelta(days=configuracion.dias_cierre),
                compromiso_id=compromiso.id,
            )
        )
        await _auditar(
            uow,
            conjunto_id,
            None,
            "AUDITOR_SORTEADO",
            turno.id,
            {"periodo": periodo, "compromisoId": str(compromiso.id)},
        )
        usuario = await uow.usuarios.por_id(turno.auditor_id)
        if usuario is not None:
            await _avisar(
                uow,
                notificaciones,
                conjunto_id,
                [usuario],
                f"Fuiste sorteado como auditor de {periodo}",
                f"Acepta o declina el turno antes del {turno.acepta_antes_de:%d/%m/%Y %H:%M}.",
                f"turno-{turno.id}",
            )
        creados.append(turno)
    await _auditar_compromiso(
        uow,
        conjunto_id,
        None,
        "SORTEO_AUDITORES_EJECUTADO",
        compromiso,
        {
            "antes": {"estado": str(EstadoCompromisoSorteo.PUBLICADO)},
            "despues": {
                "estado": str(EstadoCompromisoSorteo.EJECUTADO),
                "semilla": compromiso.semilla,
                "sorteados": [str(t.auditor_id) for t in creados],
            },
        },
    )
    return creados


async def sortear(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    periodo: str,
    hoy: date,
    ahora: datetime,
) -> list[TurnoAuditoria]:
    """Completa los cupos del mes con un sorteo de compromiso previo. Devuelve los turnos
    creados.

    Si faltan cupos y no hay compromiso publicado, se publica (con los elegibles de hoy) y no
    se sortea todavía. Pasadas las horas configuradas, una corrida posterior ejecuta el
    compromiso con su semilla y su lista, y revela la semilla."""
    cupos = await _cupos(uow, conjunto_id, periodo)
    compromiso = await uow.auditores.compromiso_publicado(conjunto_id, periodo, bloquear=True)
    if cupos <= 0:
        if compromiso is not None and await uow.auditores.anular_compromiso(
            conjunto_id, compromiso.id, None, _SIN_CUPOS, ahora
        ):
            await _auditar_compromiso(
                uow,
                conjunto_id,
                None,
                "COMPROMISO_SORTEO_AUDITORES_ANULADO",
                compromiso,
                _cambio_anulacion(compromiso, _SIN_CUPOS),
            )
        return []
    if compromiso is None:
        await _publicar_compromiso(uow, conjunto_id, periodo, hoy, ahora)
        return []
    if ahora < compromiso.ejecutable_desde:
        return []
    return await _ejecutar_compromiso(uow, notificaciones, compromiso, cupos, ahora)


def _cambio_anulacion(compromiso: CompromisoSorteoAuditoria, motivo: str) -> dict[str, object]:
    return {
        "antes": {"estado": str(EstadoCompromisoSorteo.PUBLICADO), "hash": compromiso.hash},
        "despues": {
            "estado": str(EstadoCompromisoSorteo.ANULADO),
            "motivo": motivo,
            "semilla": compromiso.semilla,
        },
    }


async def anular_compromiso(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    compromiso_id: UUID,
    motivo: str,
    ahora: datetime,
) -> CompromisoSorteoAuditoria:
    """La administración o el consejo anulan un compromiso publicado (por ejemplo, para que
    entre a la lista quien se inscribió después). La siguiente corrida publica uno nuevo."""
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")
    motivo = motivo.strip()
    if not motivo:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la anulación")
    conjunto_id = contexto.conjunto_id
    compromiso = await uow.auditores.compromiso(conjunto_id, compromiso_id, bloquear=True)
    if compromiso is None:
        raise NoEncontrado("COMPROMISO_NO_ENCONTRADO", "El compromiso de sorteo no existe")
    if compromiso.estado != EstadoCompromisoSorteo.PUBLICADO or not (
        await uow.auditores.anular_compromiso(
            conjunto_id, compromiso.id, contexto.usuario.id, motivo, ahora
        )
    ):
        raise Conflicto("COMPROMISO_CERRADO", "El compromiso ya se sorteó o ya está anulado")
    await _auditar_compromiso(
        uow,
        conjunto_id,
        contexto.usuario.id,
        "COMPROMISO_SORTEO_AUDITORES_ANULADO",
        compromiso,
        _cambio_anulacion(compromiso, motivo),
    )
    anulado = await uow.auditores.compromiso(conjunto_id, compromiso.id)
    if anulado is None:
        raise NoEncontrado("COMPROMISO_NO_ENCONTRADO", "El compromiso de sorteo no existe")
    return anulado


@dataclass(frozen=True, slots=True)
class CompromisoVerificado:
    compromiso: CompromisoSorteoAuditoria
    # Con la semilla revelada: si el hash publicado coincide (None mientras sea secreta).
    hash_coincide: bool | None
    # Si al repetir el orden con la semilla salen los mismos sorteados (None sin sorteo).
    reproducido: bool | None


def verificar(
    compromiso: CompromisoSorteoAuditoria, sorteados: set[UUID] | None
) -> CompromisoVerificado:
    hash_coincide: bool | None = None
    reproducido: bool | None = None
    if compromiso.semilla_revelada is not None:
        hash_coincide = compromiso.lista_canonica == lista_auditores(
            compromiso.periodo, compromiso.candidatos
        ) and coincide(compromiso.hash, compromiso.semilla, compromiso.lista_canonica)
    if compromiso.estado == EstadoCompromisoSorteo.EJECUTADO and sorteados:
        orden = ordenar_candidatos(
            compromiso.candidatos, compromiso.semilla, periodo_anterior(compromiso.periodo)
        )
        reproducido = {o.candidato.usuario_id for o in orden[: len(sorteados)]} == sorteados
    return CompromisoVerificado(compromiso, hash_coincide, reproducido)


async def compromisos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, periodo: str | None
) -> list[CompromisoVerificado]:
    """Los órganos de control y los propietarios inscritos ven los compromisos: el hash antes
    del sorteo y, después, la semilla revelada con su verificación."""
    conjunto_id = contexto.conjunto_id
    if not contexto.tiene_rol(*ROLES_DE_CONTROL) and not await uow.auditores.inscripciones(
        conjunto_id, usuario_id=contexto.usuario.id
    ):
        raise AccesoDenegado(
            "SOLO_INSCRITOS", "Los compromisos los consultan los inscritos y los órganos de control"
        )
    sorteados: dict[UUID, set[UUID]] = {}
    for turno in await uow.auditores.turnos(conjunto_id, periodo=periodo):
        if turno.compromiso_id is not None:
            sorteados.setdefault(turno.compromiso_id, set()).add(turno.auditor_id)
    return [
        verificar(c, sorteados.get(c.id))
        for c in await uow.auditores.compromisos(conjunto_id, periodo)
    ]


# -- turno -----------------------------------------------------------------------------------


async def _turno_propio(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, turno_id: UUID
) -> TurnoAuditoria:
    turno = await uow.auditores.turno(contexto.conjunto_id, turno_id, bloquear=True)
    if turno is None:
        raise NoEncontrado("TURNO_NO_ENCONTRADO", "El turno no existe")
    if turno.auditor_id != contexto.usuario.id:
        raise AccesoDenegado("TURNO_AJENO", "El turno es de otra persona")
    return turno


async def aceptar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    turno_id: UUID,
    acepta_confidencialidad: bool,
    hoy: date,
    ahora: datetime,
) -> TurnoAuditoria:
    turno = await _turno_propio(uow, contexto, turno_id)
    if turno.estado != EstadoTurnoAuditoria.ASIGNADO or ahora > turno.acepta_antes_de:
        raise Conflicto("TURNO_NO_DISPONIBLE", "El turno ya no se puede aceptar")
    if not acepta_confidencialidad:
        raise DatosInvalidos(
            "CONFIDENCIALIDAD_REQUERIDA",
            "Para auditar debes aceptar el compromiso de confidencialidad",
        )
    conjunto_id = contexto.conjunto_id
    # Entre el sorteo y la aceptación pudo dejar de ser elegible: se revalida con la misma regla.
    situacion = await uow.auditores.situacion(
        conjunto_id, contexto.usuario.id, turno.unidad_id, hoy
    )
    motivo = await motivo_inelegible(
        uow, conjunto_id, situacion, await _filtro(uow, conjunto_id, hoy), hoy
    )
    if motivo is not None:
        raise Conflicto("AUDITOR_NO_ELEGIBLE", f"Ya no puedes aceptar el turno: {motivo}")
    actual = next(
        (
            m.membresia
            for m in await uow.membresias.buscar(conjunto_id, rol=Rol.AUDITOR)
            if m.usuario.id == contexto.usuario.id
        ),
        None,
    )
    if actual is not None:
        await uow.auditores.extender_membresia(actual.id, turno.fin_cierre)
        membresia_id = actual.id
    else:
        membresia = await uow.membresias.crear(
            NuevaMembresia(
                usuario_id=contexto.usuario.id,
                conjunto_id=conjunto_id,
                rol=Rol.AUDITOR,
                invitado_por_id=None,
                fecha_inicio=turno.inicio,
                fecha_fin=turno.fin_cierre,
            )
        )
        membresia_id = membresia.id
    await uow.auditores.aceptar(turno.id, membresia_id, ahora)
    await _auditar(
        uow,
        conjunto_id,
        contexto.usuario.id,
        "TURNO_AUDITORIA_ACEPTADO",
        turno.id,
        {"confidencialidad": True},
    )
    await _avisar(
        uow,
        notificaciones,
        conjunto_id,
        await _usuarios(uow, conjunto_id, Rol.ADMIN, Rol.CONSEJO),
        f"Auditor de {turno.periodo}",
        f"{contexto.usuario.nombre_completo} aceptó el turno de auditoría de {turno.periodo}.",
        f"turno-{turno.id}",
    )
    return await _recargar(uow, conjunto_id, turno.id)


async def declinar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    turno_id: UUID,
    hoy: date,
    ahora: datetime,
) -> TurnoAuditoria:
    turno = await _turno_propio(uow, contexto, turno_id)
    if turno.estado != EstadoTurnoAuditoria.ASIGNADO:
        raise Conflicto("TURNO_NO_DISPONIBLE", "Solo se declina un turno asignado")
    await uow.auditores.declinar(turno.id, ahora)
    await _auditar(
        uow, contexto.conjunto_id, contexto.usuario.id, "TURNO_AUDITORIA_DECLINADO", turno.id, {}
    )
    await sortear(uow, notificaciones, contexto.conjunto_id, turno.periodo, hoy, ahora)
    return await _recargar(uow, contexto.conjunto_id, turno.id)


async def _terminar_membresia(
    uow: UnidadDeTrabajo, turno: TurnoAuditoria, fecha_fin: date, ahora: datetime
) -> None:
    """Retira el rol AUDITOR salvo que la misma membresía cubra otro turno aceptado."""
    if turno.membresia_id is None:
        return
    otros = [
        t
        for t in await uow.auditores.turnos(turno.conjunto_id, auditor_id=turno.auditor_id)
        if t.id != turno.id
        and t.membresia_id == turno.membresia_id
        and t.estado == EstadoTurnoAuditoria.ACEPTADO
    ]
    if not otros:
        await uow.membresias.terminar(turno.conjunto_id, turno.membresia_id, fecha_fin, ahora)


async def cerrar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    turno_id: UUID,
    informe: str,
    hoy: date,
    ahora: datetime,
) -> TurnoAuditoria:
    turno = await _turno_propio(uow, contexto, turno_id)
    if turno.estado != EstadoTurnoAuditoria.ACEPTADO:
        raise Conflicto("TURNO_NO_ACTIVO", "Solo se cierra un turno aceptado")
    if hoy < turno.inicio:
        raise Conflicto("TURNO_NO_INICIADO", "El turno aún no ha comenzado")
    texto = " ".join(informe.split())
    if not texto or len(texto) > _MAX_INFORME:
        raise DatosInvalidos(
            "INFORME_INVALIDO", f"El informe es obligatorio (máximo {_MAX_INFORME} caracteres)"
        )
    await uow.auditores.cerrar(turno.id, informe.strip(), ahora)
    await _terminar_membresia(uow, turno, max(hoy, turno.inicio), ahora)
    await _auditar(
        uow, contexto.conjunto_id, contexto.usuario.id, "TURNO_AUDITORIA_CERRADO", turno.id, {}
    )
    await _avisar(
        uow,
        notificaciones,
        contexto.conjunto_id,
        await _usuarios(uow, contexto.conjunto_id, Rol.ADMIN, Rol.CONSEJO, Rol.REVISOR_FISCAL),
        f"Informe de auditoría {turno.periodo}",
        f"{contexto.usuario.nombre_completo} presentó el informe de cierre de su turno.",
        f"turno-{turno.id}",
    )
    return await _recargar(uow, contexto.conjunto_id, turno.id)


async def _recargar(uow: UnidadDeTrabajo, conjunto_id: UUID, turno_id: UUID) -> TurnoAuditoria:
    turno = await uow.auditores.turno(conjunto_id, turno_id)
    if turno is None:
        raise NoEncontrado("TURNO_NO_ENCONTRADO", "El turno no existe")
    return turno


async def turnos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, periodo: str | None
) -> Sequence[TurnoAuditoria]:
    """La administración y los órganos de control ven todos los turnos con su sorteo; los
    demás, solo los propios."""
    if contexto.tiene_rol(*ROLES_DE_CONTROL):
        return await uow.auditores.turnos(contexto.conjunto_id, periodo=periodo)
    return await uow.auditores.turnos(
        contexto.conjunto_id, periodo=periodo, auditor_id=contexto.usuario.id
    )


def turno_activo(turnos_usuario: Sequence[TurnoAuditoria], hoy: date) -> TurnoAuditoria | None:
    return next(
        (
            t
            for t in turnos_usuario
            if t.estado == EstadoTurnoAuditoria.ACEPTADO and t.inicio <= hoy <= t.fin_cierre
        ),
        None,
    )


# -- tarea periódica -------------------------------------------------------------------------


async def _vencer(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    turno: TurnoAuditoria,
    hoy: date,
    ahora: datetime,
) -> int:
    if not await uow.auditores.declinar(turno.id, ahora):
        return 0
    await _auditar(uow, turno.conjunto_id, None, "TURNO_AUDITORIA_VENCIDO", turno.id, {})
    return len(await sortear(uow, notificaciones, turno.conjunto_id, turno.periodo, hoy, ahora))


async def _marcar_sin_cierre(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    turno: TurnoAuditoria,
    ahora: datetime,
) -> None:
    if not await uow.auditores.marcar_sin_cierre(turno.id):
        return
    await _terminar_membresia(uow, turno, turno.fin_cierre, ahora)
    await _avisar(
        uow,
        notificaciones,
        turno.conjunto_id,
        await _usuarios(uow, turno.conjunto_id, Rol.CONSEJO),
        f"Turno de auditoría {turno.periodo} sin cierre",
        f"{turno.auditor_nombre} no presentó el informe de cierre a tiempo.",
        f"turno-{turno.id}",
    )


async def _revalidar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    turno: TurnoAuditoria,
    hoy: date,
    ahora: datetime,
) -> int:
    """Quien deja de ser propietario de la unidad del turno o asume un rol de administración,
    consejo o revisoría pierde el turno: si no lo había aceptado se declina y se sortea un
    reemplazo; si ya auditaba, el turno queda REVOCADO y pierde el rol AUDITOR."""
    situacion = await uow.auditores.situacion(
        turno.conjunto_id, turno.auditor_id, turno.unidad_id, hoy
    )
    if situacion is not None:
        return 0
    if turno.estado == EstadoTurnoAuditoria.ASIGNADO:
        if not await uow.auditores.declinar(turno.id, ahora):
            return 0
        await _auditar(uow, turno.conjunto_id, None, "TURNO_AUDITORIA_INELEGIBLE", turno.id, {})
        return len(await sortear(uow, notificaciones, turno.conjunto_id, turno.periodo, hoy, ahora))
    if not await uow.auditores.revocar(turno.id):
        return 0
    await _terminar_membresia(uow, turno, hoy, ahora)
    await _auditar(uow, turno.conjunto_id, None, "TURNO_AUDITORIA_REVOCADO", turno.id, {})
    auditor = await uow.usuarios.por_id(turno.auditor_id)
    await _avisar(
        uow,
        notificaciones,
        turno.conjunto_id,
        [
            *await _usuarios(uow, turno.conjunto_id, Rol.CONSEJO),
            *([auditor] if auditor is not None else []),
        ],
        f"Turno de auditoría {turno.periodo} revocado",
        f"{turno.auditor_nombre} dejó de cumplir las condiciones para auditar "
        "(ya no es propietario de la unidad o asumió un rol incompatible).",
        f"turno-{turno.id}",
    )
    reemplazos = 0
    if hoy <= turno.fin:
        nuevos = await sortear(uow, notificaciones, turno.conjunto_id, turno.periodo, hoy, ahora)
        reemplazos = len(nuevos)
    return reemplazos


async def gestionar_turnos(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Vence los turnos no aceptados (con reemplazo), marca los que no se cerraron a tiempo,
    retira el turno a quien dejó de ser elegible y completa los sorteos del mes objetivo.
    Devuelve cuántos turnos sorteó.

    Cada turno y cada conjunto van en su propio punto de guardado: si uno falla, se registra y
    los demás conservan lo hecho."""
    sorteados = 0
    # La lista se lee sin bloqueo: el sorteado puede aceptar (o el auditor cerrar) mientras la
    # tarea avanza. Las actualizaciones solo aplican si el turno sigue en el estado leído.
    for turno in await uow.auditores.asignados_vencidos(ahora):
        try:
            async with uow.punto_de_guardado():
                sorteados += await _vencer(uow, notificaciones, turno, hoy, ahora)
        except Exception:
            _log.exception("No se pudo vencer el turno de auditoría %s", turno.id)
    for turno in await uow.auditores.aceptados_sin_cierre(hoy):
        try:
            async with uow.punto_de_guardado():
                await _marcar_sin_cierre(uow, notificaciones, turno, ahora)
        except Exception:
            _log.exception("No se pudo marcar sin cierre el turno de auditoría %s", turno.id)
    for turno in await uow.auditores.vigentes(hoy):
        try:
            async with uow.punto_de_guardado():
                sorteados += await _revalidar(uow, notificaciones, turno, hoy, ahora)
        except Exception:
            _log.exception("No se pudo revalidar el turno de auditoría %s", turno.id)
    periodo = periodo_objetivo(hoy)
    for conjunto in await uow.conjuntos.activos():
        if conjunto.etapa != EtapaConjunto.EN_OPERACION:
            continue
        try:
            async with uow.punto_de_guardado():
                nuevos = await sortear(uow, notificaciones, conjunto.id, periodo, hoy, ahora)
            sorteados += len(nuevos)
        except Exception:
            _log.exception("No se pudo sortear los auditores del conjunto %s", conjunto.id)
    return sorteados
