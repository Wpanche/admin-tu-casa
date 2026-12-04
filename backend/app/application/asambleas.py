"""Asambleas de copropietarios presenciales, virtuales o mixtas (Fase 15).

Flujo:
    La administración convoca (CONVOCADA) y se avisa a los propietarios. Mientras tanto, cada
    propietario puede dar poder por la app, o la administración registra el poder en papel.
    A la hora, la administración instala la reunión (EN_CURSO): cada propietario o apoderado
    registra su asistencia desde la app (virtual o mixta) o la mesa la registra (presencial
    o mixta). El quórum se recalcula con cada llegada y cada retiro.
    La administración abre cada votación solo si hay quórum para decidir; al abrirla y al
    cerrarla se guarda el quórum como constancia. Al final la cierra (CERRADA) o, si no
    hubo quórum, la declara SIN_QUORUM y puede convocar la segunda reunión (art. 41).

Lo que la plataforma no hace: transmitir la reunión (el enlace es de la herramienta de
videollamada que elija el conjunto) ni redactar el acta (se adjunta firmada al cerrar).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, SOLO_PDF, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.asambleas import (
    Asamblea,
    Asistencia,
    DatosAsamblea,
    NuevaAsamblea,
    NuevaAsistencia,
    NuevaVotacion,
    NuevoPoder,
    NuevoVoto,
    Poder,
    Quorum,
    Resultado,
    UnidadAsamblea,
    Votacion,
    Voto,
    peso_de,
    quorum,
    resultado,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    Representacion,
    Rol,
    SistemaVotacion,
    TipoAsamblea,
    TipoResidente,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, EventoTiempoReal, UnidadDeTrabajo

# Antelación mínima de la convocatoria a una asamblea ordinaria (Ley 675, art. 39).
DIAS_CONVOCATORIA_ORDINARIA = 15
# Desde cuándo se puede instalar la reunión para registrar la llegada de los asistentes.
MINUTOS_ANTES_DE_INSTALAR = 60
# Con cuánta anticipación se recuerda la asamblea a los propietarios.
HORAS_RECORDATORIO = 24
EVENTO_ASAMBLEA = "ASAMBLEA"
ROLES_CONTROL = frozenset({Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL})
_MAX_TITULO = 200
_MAX_PUNTO = 300
_MAX_PUNTOS = 40
_MAX_LUGAR = 300
_MAX_ENLACE = 500
_MAX_ENUNCIADO = 500
_MAX_OPCION = 100
_MIN_OPCIONES = 2
_MAX_OPCIONES = 10
_MAX_MOTIVO = 1000
_MAX_NOMBRE = 200
_MAX_PODERES = 100
_DOCUMENTO_MIN = 3
_DOCUMENTO_MAX = 20
_ETIQUETA_TIPO = {
    TipoAsamblea.ORDINARIA: "ordinaria",
    TipoAsamblea.EXTRAORDINARIA: "extraordinaria",
}


@dataclass(frozen=True, slots=True)
class Apoderado:
    nombre: str
    documento: str
    # Si tiene cuenta en tuCasa con este correo, vota desde la app.
    correo: str | None


@dataclass(frozen=True, slots=True)
class MiUnidad:
    """Unidad que el usuario puede representar (o que representa otro con su poder)."""

    unidad: UnidadAsamblea
    representacion: Representacion
    poder_id: UUID | None
    # Poder vigente que el propietario dio a otra persona (la unidad ya no es suya en la
    # asamblea mientras no lo revoque).
    poder_otorgado: Poder | None
    asistencia: Asistencia | None


@dataclass(frozen=True, slots=True)
class VotacionConResultado:
    votacion: Votacion
    resultado: Resultado
    # Opción con que votó cada una de mis unidades (unidad → opción).
    mis_votos: dict[UUID, int]


@dataclass(frozen=True, slots=True)
class DetalleAsamblea:
    asamblea: Asamblea
    quorum: Quorum
    es_control: bool
    mis_unidades: Sequence[MiUnidad]
    poderes: Sequence[Poder]
    # Historia de llegadas y retiros (solo para la administración y los órganos de control).
    asistencias: Sequence[Asistencia]
    votaciones: Sequence[VotacionConResultado]
    # Votos nominales (solo para la administración y los órganos de control).
    votos: Sequence[Voto]
    segunda_convocatoria_id: UUID | None


# -- utilidades ------------------------------------------------------------------------------


def _es_control(contexto: ContextoConjunto) -> bool:
    return not contexto.roles.isdisjoint(ROLES_CONTROL)


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def _texto(valor: str | None, campo: str, maximo: int) -> str:
    limpio = " ".join((valor or "").split())
    if not limpio:
        raise DatosInvalidos("DATO_REQUERIDO", f"{campo} es obligatorio")
    if len(limpio) > maximo:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"{campo} admite máximo {maximo} caracteres")
    return limpio


def _opcional(valor: str | None, campo: str, maximo: int) -> str | None:
    return _texto(valor, campo, maximo) if valor and valor.strip() else None


def _unidades_propias(contexto: ContextoConjunto) -> frozenset[UUID]:
    return frozenset(
        m.unidad_id
        for m in contexto.membresias
        if m.rol == Rol.RESIDENT
        and m.tipo_residente == TipoResidente.PROPIETARIO
        and m.unidad_id is not None
    )


async def _asamblea(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, *, bloquear: bool = False
) -> Asamblea:
    asamblea = await uow.asambleas.por_id(contexto.conjunto_id, asamblea_id, bloquear=bloquear)
    if asamblea is None:
        raise NoEncontrado("ASAMBLEA_NO_ENCONTRADA", "La asamblea no existe")
    return asamblea


def _exigir_estado(asamblea: Asamblea, *estados: EstadoAsamblea) -> None:
    if asamblea.estado not in estados:
        mensajes = {
            EstadoAsamblea.CONVOCADA: "La asamblea todavía no ha empezado",
            EstadoAsamblea.EN_CURSO: "La asamblea ya está en curso",
            EstadoAsamblea.CERRADA: "La asamblea ya se cerró",
            EstadoAsamblea.SIN_QUORUM: "La asamblea se declaró sin quórum",
            EstadoAsamblea.CANCELADA: "La asamblea fue cancelada",
        }
        raise Conflicto("ESTADO_ASAMBLEA", mensajes[asamblea.estado])


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    datos: dict[str, object] | None = None,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos or {},
        )
    )


async def _publicar(uow: UnidadDeTrabajo, asamblea: Asamblea) -> None:
    """Las pantallas abiertas recargan la asamblea; los datos se piden con permisos."""
    await uow.eventos.publicar(
        EventoTiempoReal(
            conjunto_id=asamblea.conjunto_id,
            tipo=EVENTO_ASAMBLEA,
            roles=frozenset(Rol),
            datos={"asambleaId": str(asamblea.id)},
        )
    )


async def _propietarios(uow: UnidadDeTrabajo, conjunto_id: UUID) -> list[Usuario]:
    miembros = await uow.membresias.buscar(
        conjunto_id, rol=Rol.RESIDENT, tipo_residente=TipoResidente.PROPIETARIO
    )
    vistos: dict[UUID, Usuario] = {}
    for miembro in miembros:
        vistos.setdefault(miembro.usuario.id, miembro.usuario)
    return list(vistos.values())


async def _avisar_propietarios(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    asamblea: Asamblea,
    tipo: str,
    titulo: str,
    cuerpo: str,
) -> None:
    await notificaciones.notificar(
        uow,
        asamblea.conjunto_id,
        await _propietarios(uow, asamblea.conjunto_id),
        AvisoInmediato(
            tipo=tipo,
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=f"/asambleas/{asamblea.id}",
            etiqueta=f"asamblea-{asamblea.id}",
        ),
    )


def _cuando(asamblea: Asamblea) -> str:
    return asamblea.datos.fecha_hora.strftime("%d/%m/%Y %H:%M")


def _donde(datos: DatosAsamblea) -> str:
    if datos.modalidad == ModalidadAsamblea.VIRTUAL:
        return "virtual"
    if datos.modalidad == ModalidadAsamblea.PRESENCIAL:
        return f"en {datos.lugar}"
    return f"en {datos.lugar} y virtual"


# -- convocatoria ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosConvocatoria:
    tipo: TipoAsamblea
    modalidad: ModalidadAsamblea
    titulo: str
    orden_del_dia: Sequence[str]
    fecha_hora: datetime
    lugar: str | None
    enlace_reunion: str | None
    sistema_votacion: SistemaVotacion
    max_poderes: int | None


def _validar_convocatoria(
    entrada: DatosConvocatoria, convocatoria: Convocatoria, ahora: datetime
) -> DatosAsamblea:
    titulo = _texto(entrada.titulo, "El título", _MAX_TITULO)
    puntos = tuple(
        _texto(p, "Cada punto del orden del día", _MAX_PUNTO)
        for p in entrada.orden_del_dia
        if p and p.strip()
    )
    if not puntos:
        raise DatosInvalidos("ORDEN_DEL_DIA_VACIO", "La convocatoria debe traer el orden del día")
    if len(puntos) > _MAX_PUNTOS:
        raise DatosInvalidos(
            "ORDEN_DEL_DIA_LARGO", f"El orden del día admite máximo {_MAX_PUNTOS} puntos"
        )
    if entrada.fecha_hora.tzinfo is None:
        raise DatosInvalidos("FECHA_INVALIDA", "La fecha de la asamblea debe traer zona horaria")
    if entrada.fecha_hora <= ahora:
        raise DatosInvalidos("FECHA_PASADA", "La asamblea debe ser en una fecha futura")
    if (
        entrada.tipo == TipoAsamblea.ORDINARIA
        and convocatoria == Convocatoria.PRIMERA
        and entrada.fecha_hora < ahora + timedelta(days=DIAS_CONVOCATORIA_ORDINARIA)
    ):
        raise DatosInvalidos(
            "ANTELACION_INSUFICIENTE",
            "La asamblea ordinaria se convoca con al menos "
            f"{DIAS_CONVOCATORIA_ORDINARIA} días calendario de antelación (Ley 675, art. 39)",
        )
    lugar = _opcional(entrada.lugar, "El lugar", _MAX_LUGAR)
    enlace = (entrada.enlace_reunion or "").strip() or None
    if entrada.modalidad != ModalidadAsamblea.VIRTUAL and lugar is None:
        raise DatosInvalidos("FALTA_LUGAR", "Indica el lugar de la reunión")
    if entrada.modalidad != ModalidadAsamblea.PRESENCIAL:
        if enlace is None:
            raise DatosInvalidos(
                "FALTA_ENLACE", "Indica el enlace de la videollamada para quienes asisten en línea"
            )
        if not enlace.startswith("https://") or len(enlace) > _MAX_ENLACE or " " in enlace:
            raise DatosInvalidos(
                "ENLACE_INVALIDO", "El enlace de la videollamada debe empezar por https://"
            )
    if entrada.modalidad == ModalidadAsamblea.VIRTUAL:
        lugar = None
    if entrada.modalidad == ModalidadAsamblea.PRESENCIAL:
        enlace = None
    if entrada.max_poderes is not None and not 1 <= entrada.max_poderes <= _MAX_PODERES:
        raise DatosInvalidos(
            "MAX_PODERES_INVALIDO", "El máximo de poderes por persona va de 1 a 100"
        )
    return DatosAsamblea(
        tipo=entrada.tipo,
        modalidad=entrada.modalidad,
        titulo=titulo,
        orden_del_dia=puntos,
        fecha_hora=entrada.fecha_hora,
        lugar=lugar,
        enlace_reunion=enlace,
        sistema_votacion=entrada.sistema_votacion,
        max_poderes=entrada.max_poderes,
    )


async def convocar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    entrada: DatosConvocatoria,
    asamblea_previa_id: UUID | None,
    ahora: datetime,
) -> Asamblea:
    _exigir_admin(contexto)
    convocatoria = Convocatoria.PRIMERA
    if asamblea_previa_id is not None:
        previa = await _asamblea(uow, contexto, asamblea_previa_id, bloquear=True)
        if previa.estado != EstadoAsamblea.SIN_QUORUM:
            raise Conflicto(
                "SEGUNDA_CONVOCATORIA_INVALIDA",
                "Solo se convoca a segunda reunión una asamblea declarada sin quórum",
            )
        if previa.convocatoria == Convocatoria.SEGUNDA:
            raise Conflicto(
                "SEGUNDA_CONVOCATORIA_INVALIDA", "Esta asamblea ya era de segunda convocatoria"
            )
        if await uow.asambleas.segunda_de(contexto.conjunto_id, previa.id) is not None:
            raise Conflicto(
                "SEGUNDA_CONVOCATORIA_EXISTE", "Ya se convocó la segunda reunión de esta asamblea"
            )
        convocatoria = Convocatoria.SEGUNDA
    datos = _validar_convocatoria(entrada, convocatoria, ahora)
    asamblea = await uow.asambleas.crear(
        NuevaAsamblea(
            conjunto_id=contexto.conjunto_id,
            datos=datos,
            convocatoria=convocatoria,
            asamblea_previa_id=asamblea_previa_id,
            convocada_por_id=contexto.usuario.id,
            convocada_en=ahora,
        )
    )
    await _auditar(
        uow,
        contexto,
        "ASAMBLEA_CONVOCADA",
        "asamblea",
        asamblea.id,
        {"tipo": datos.tipo.value, "convocatoria": convocatoria.value},
    )
    segunda = " (segunda convocatoria)" if convocatoria == Convocatoria.SEGUNDA else ""
    await _avisar_propietarios(
        uow,
        notificaciones,
        asamblea,
        "ASAMBLEA_CONVOCADA",
        f"Asamblea {_ETIQUETA_TIPO[datos.tipo]}{segunda}: {datos.titulo}",
        f"El {_cuando(asamblea)}, {_donde(datos)}. Revisa el orden del día y, si no puedes "
        "asistir, da tu poder desde la app.",
    )
    await _publicar(uow, asamblea)
    return asamblea


async def cancelar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    motivo: str,
    ahora: datetime,
) -> Asamblea:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CONVOCADA)
    limpio = _texto(motivo, "El motivo", _MAX_MOTIVO)
    await uow.asambleas.terminar(asamblea.id, EstadoAsamblea.CANCELADA, ahora, limpio)
    await _auditar(uow, contexto, "ASAMBLEA_CANCELADA", "asamblea", asamblea.id, {"motivo": limpio})
    await _avisar_propietarios(
        uow,
        notificaciones,
        asamblea,
        "ASAMBLEA_CANCELADA",
        f"Se canceló la asamblea del {_cuando(asamblea)}",
        f"{asamblea.datos.titulo}. Motivo: {limpio}",
    )
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def recordar_asambleas(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, ahora: datetime
) -> int:
    """Tarea periódica: recuerda a los propietarios las asambleas de las próximas horas."""
    proximas = await uow.asambleas.por_recordar(ahora, ahora + timedelta(hours=HORAS_RECORDATORIO))
    for asamblea in proximas:
        await _avisar_propietarios(
            uow,
            notificaciones,
            asamblea,
            "ASAMBLEA_PROXIMA",
            f"Recuerda la asamblea: {asamblea.datos.titulo}",
            f"Es el {_cuando(asamblea)}, {_donde(asamblea.datos)}. Si no puedes asistir, "
            "todavía puedes dar tu poder desde la app.",
        )
        await uow.asambleas.marcar_recordada(asamblea.id, ahora)
    return len(proximas)


# -- consulta --------------------------------------------------------------------------------


def _mis_unidades(
    contexto: ContextoConjunto,
    unidades: Sequence[UnidadAsamblea],
    poderes: Sequence[Poder],
    presentes: Sequence[Asistencia],
) -> list[MiUnidad]:
    por_unidad = {u.id: u for u in unidades}
    presentes_por_unidad = {a.unidad_id: a for a in presentes}
    poder_por_unidad = {p.unidad_id: p for p in poderes}
    propias = _unidades_propias(contexto)
    resultado_: dict[UUID, MiUnidad] = {}
    for unidad_id in sorted(propias, key=str):
        unidad = por_unidad.get(unidad_id)
        if unidad is None:
            continue
        poder = poder_por_unidad.get(unidad_id)
        otorgado = poder if poder and poder.apoderado_usuario_id != contexto.usuario.id else None
        resultado_[unidad_id] = MiUnidad(
            unidad=unidad,
            representacion=Representacion.PROPIETARIO,
            poder_id=None,
            poder_otorgado=otorgado,
            asistencia=presentes_por_unidad.get(unidad_id),
        )
    for poder in poderes:
        if poder.apoderado_usuario_id != contexto.usuario.id:
            continue
        unidad = por_unidad.get(poder.unidad_id)
        if unidad is None:
            continue
        resultado_[poder.unidad_id] = MiUnidad(
            unidad=unidad,
            representacion=Representacion.APODERADO,
            poder_id=poder.id,
            poder_otorgado=None,
            asistencia=presentes_por_unidad.get(poder.unidad_id),
        )
    return sorted(resultado_.values(), key=lambda m: m.unidad.etiqueta)


def _puede_ver(contexto: ContextoConjunto, mis_unidades: Sequence[MiUnidad]) -> bool:
    return _es_control(contexto) or bool(_unidades_propias(contexto)) or bool(mis_unidades)


async def listar(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> list[Asamblea]:
    """Los órganos de control y los propietarios ven todas; un apoderado sin unidad propia
    ve solo aquellas en que tiene un poder."""
    asambleas = await uow.asambleas.listar(contexto.conjunto_id)
    if _es_control(contexto) or _unidades_propias(contexto):
        return list(asambleas)
    visibles = []
    for asamblea in asambleas:
        poderes = await uow.asambleas.poderes(asamblea.id)
        if any(p.apoderado_usuario_id == contexto.usuario.id for p in poderes):
            visibles.append(asamblea)
    return visibles


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID
) -> DetalleAsamblea:
    asamblea = await _asamblea(uow, contexto, asamblea_id)
    unidades = await uow.asambleas.unidades(contexto.conjunto_id)
    poderes = await uow.asambleas.poderes(asamblea.id)
    presentes = await uow.asambleas.presentes(asamblea.id)
    mis_unidades = _mis_unidades(contexto, unidades, poderes, presentes)
    if not _puede_ver(contexto, mis_unidades):
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Las asambleas son para los propietarios y sus apoderados"
        )
    es_control = _es_control(contexto)
    actual = quorum(presentes, unidades)
    sistema = asamblea.datos.sistema_votacion
    votos = await uow.asambleas.votos(asamblea.id)
    mis_ids = {m.unidad.id for m in mis_unidades}
    votaciones = []
    for votacion in await uow.asambleas.votaciones(asamblea.id):
        presente = (
            _peso_guardado(votacion, sistema)
            if votacion.estado == EstadoVotacion.CERRADA
            else actual.peso_presente(sistema)
        )
        votaciones.append(
            VotacionConResultado(
                votacion=votacion,
                resultado=resultado(votacion, presente, actual.peso_total(sistema)),
                mis_votos={
                    v.unidad_id: v.opcion
                    for v in votos
                    if v.votacion_id == votacion.id and v.unidad_id in mis_ids
                },
            )
        )
    visibles = (
        poderes
        if es_control
        else [
            p
            for p in poderes
            if p.unidad_id in mis_ids or p.unidad_id in _unidades_propias(contexto)
        ]
    )
    segunda = await uow.asambleas.segunda_de(contexto.conjunto_id, asamblea.id)
    return DetalleAsamblea(
        asamblea=asamblea,
        quorum=actual,
        es_control=es_control,
        mis_unidades=mis_unidades,
        poderes=visibles,
        asistencias=await uow.asambleas.asistencias(asamblea.id) if es_control else (),
        votaciones=votaciones,
        votos=votos if es_control else (),
        segunda_convocatoria_id=segunda.id if segunda else None,
    )


def _peso_guardado(votacion: Votacion, sistema: SistemaVotacion) -> Decimal:
    """Lo representado al cerrar la votación, en la unidad de su sistema."""
    if sistema == SistemaVotacion.COEFICIENTE:
        return votacion.peso_cierre or Decimal(0)
    return Decimal(votacion.presentes_cierre or 0)


# -- instalación y cierre --------------------------------------------------------------------


async def iniciar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    ahora: datetime,
) -> Asamblea:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CONVOCADA)
    if ahora < asamblea.datos.fecha_hora - timedelta(minutes=MINUTOS_ANTES_DE_INSTALAR):
        raise Conflicto(
            "ASAMBLEA_NO_HA_LLEGADO",
            f"La reunión se instala desde {MINUTOS_ANTES_DE_INSTALAR} minutos antes de la hora "
            "convocada",
        )
    for otra in await uow.asambleas.listar(contexto.conjunto_id):
        if otra.estado == EstadoAsamblea.EN_CURSO:
            raise Conflicto("OTRA_ASAMBLEA_EN_CURSO", f"Ya está en curso «{otra.datos.titulo}»")
    await uow.asambleas.iniciar(asamblea.id, ahora)
    await _auditar(uow, contexto, "ASAMBLEA_INICIADA", "asamblea", asamblea.id)
    if asamblea.datos.modalidad != ModalidadAsamblea.PRESENCIAL:
        await _avisar_propietarios(
            uow,
            notificaciones,
            asamblea,
            "ASAMBLEA_INICIADA",
            f"Empezó la asamblea: {asamblea.datos.titulo}",
            "Entra a la videollamada y registra tu asistencia en la app para que cuente en el "
            "quórum y puedas votar.",
        )
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def _sin_votacion_abierta(uow: UnidadDeTrabajo, asamblea: Asamblea) -> Sequence[Votacion]:
    votaciones = await uow.asambleas.votaciones(asamblea.id)
    if any(v.estado == EstadoVotacion.ABIERTA for v in votaciones):
        raise Conflicto("VOTACION_ABIERTA", "Cierra primero la votación abierta")
    return votaciones


async def cerrar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, ahora: datetime
) -> Asamblea:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    await _sin_votacion_abierta(uow, asamblea)
    await uow.asambleas.retirar_todas(asamblea.id, ahora)
    await uow.asambleas.terminar(asamblea.id, EstadoAsamblea.CERRADA, ahora)
    await _auditar(uow, contexto, "ASAMBLEA_CERRADA", "asamblea", asamblea.id)
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def declarar_sin_quorum(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, ahora: datetime
) -> Asamblea:
    """La reunión no alcanzó el quórum: queda la constancia y se puede convocar la segunda."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    if asamblea.convocatoria == Convocatoria.SEGUNDA:
        raise Conflicto(
            "SEGUNDA_SIN_QUORUM_NO_APLICA",
            "La segunda convocatoria decide con cualquier número plural de propietarios",
        )
    votaciones = await _sin_votacion_abierta(uow, asamblea)
    if any(v.estado == EstadoVotacion.CERRADA for v in votaciones):
        raise Conflicto(
            "ASAMBLEA_CON_DECISIONES", "La asamblea ya tomó decisiones: ciérrala normalmente"
        )
    actual = quorum(
        await uow.asambleas.presentes(asamblea.id),
        await uow.asambleas.unidades(contexto.conjunto_id),
    )
    if actual.deliberatorio:
        raise Conflicto(
            "HAY_QUORUM", f"Hay quórum: está representado el {actual.porcentaje} % del coeficiente"
        )
    await uow.asambleas.retirar_todas(asamblea.id, ahora)
    await uow.asambleas.terminar(asamblea.id, EstadoAsamblea.SIN_QUORUM, ahora)
    await _auditar(
        uow,
        contexto,
        "ASAMBLEA_SIN_QUORUM",
        "asamblea",
        asamblea.id,
        {"porcentaje": str(actual.porcentaje)},
    )
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def adjuntar_acta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    nombre: str,
    contenido: bytes,
    max_bytes: int,
) -> Asamblea:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CERRADA)
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "asambleas",
        nombre,
        contenido,
        SOLO_PDF,
        max_bytes,
    )
    await uow.asambleas.adjuntar_acta(asamblea.id, archivo.id)
    await _auditar(uow, contexto, "ACTA_ASAMBLEA_ADJUNTA", "asamblea", asamblea.id)
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def url_acta(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, asamblea_id: UUID
) -> str:
    informacion = await detalle(uow, contexto, asamblea_id)
    archivo_id = informacion.asamblea.acta_archivo_id
    if archivo_id is None:
        raise NoEncontrado("ACTA_NO_DISPONIBLE", "La asamblea todavía no tiene el acta adjunta")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, archivo_id))


# -- poderes ---------------------------------------------------------------------------------


async def _apoderado_con_cuenta(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, correo: str | None
) -> Usuario | None:
    if not correo or not correo.strip():
        return None
    usuario = await uow.usuarios.por_email(correo.strip())
    if usuario is None or not usuario.activo:
        return None
    # Solo vota desde la app si pertenece al conjunto; si no, la mesa registra sus votos.
    if not await uow.membresias.activas_en_conjunto(usuario.id, contexto.conjunto_id):
        return None
    return usuario


async def _crear_poder(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    unidad_id: UUID,
    apoderado: Apoderado,
    otorgado_por_id: UUID | None,
    documento_archivo_id: UUID | None,
    ahora: datetime,
) -> Poder:
    if not asamblea.abierta_a_poderes:
        raise Conflicto(
            "PODERES_CERRADOS", "Los poderes se registran antes de que empiece la asamblea"
        )
    unidades = {u.id for u in await uow.asambleas.unidades(contexto.conjunto_id)}
    if unidad_id not in unidades:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe o está inactiva")
    nombre = _texto(apoderado.nombre, "El nombre del apoderado", _MAX_NOMBRE)
    documento = "".join(apoderado.documento.split()).upper()
    if not _DOCUMENTO_MIN <= len(documento) <= _DOCUMENTO_MAX or not all(
        c.isalnum() or c == "-" for c in documento
    ):
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento del apoderado admite de 3 a 20 letras o números"
        )
    cuenta = await _apoderado_con_cuenta(uow, contexto, apoderado.correo)
    if cuenta is not None and cuenta.id == otorgado_por_id:
        raise DatosInvalidos("PODER_A_SI_MISMO", "No puedes darte poder a ti mismo")
    if await uow.asambleas.poder_vigente(asamblea.id, unidad_id) is not None:
        raise Conflicto(
            "PODER_YA_OTORGADO",
            "La unidad ya tiene un poder vigente para esta asamblea; revócalo para dar otro",
        )
    maximo = asamblea.datos.max_poderes
    recibidos = await uow.asambleas.contar_poderes_de(
        asamblea.id, cuenta.id if cuenta else None, documento
    )
    if maximo is not None and recibidos >= maximo:
        raise Conflicto(
            "LIMITE_PODERES",
            f"{nombre} ya recibió {recibidos} poderes; el reglamento permite máximo {maximo}",
        )
    poder = await uow.asambleas.crear_poder(
        NuevoPoder(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            unidad_id=unidad_id,
            otorgado_por_id=otorgado_por_id,
            apoderado_usuario_id=cuenta.id if cuenta else None,
            apoderado_nombre=nombre,
            apoderado_documento=documento,
            documento_archivo_id=documento_archivo_id,
            registrado_por_id=contexto.usuario.id,
            registrado_en=ahora,
        )
    )
    await _auditar(
        uow,
        contexto,
        "PODER_REGISTRADO",
        "poder_asamblea",
        poder.id,
        {"asambleaId": str(asamblea.id), "unidadId": str(unidad_id)},
    )
    await _publicar(uow, asamblea)
    return poder


async def otorgar_poder(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    apoderado: Apoderado,
    ahora: datetime,
) -> Poder:
    """El propietario da poder desde la app para una de sus unidades."""
    if unidad_id not in _unidades_propias(contexto):
        raise AccesoDenegado("NO_ES_PROPIETARIO", "Solo el propietario de la unidad da el poder")
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    return await _crear_poder(
        uow, contexto, asamblea, unidad_id, apoderado, contexto.usuario.id, None, ahora
    )


async def registrar_poder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    apoderado: Apoderado,
    documento: tuple[str, bytes],
    max_bytes: int,
    ahora: datetime,
) -> Poder:
    """La administración registra un poder firmado en papel, con su copia escaneada."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    if not asamblea.abierta_a_poderes:
        raise Conflicto(
            "PODERES_CERRADOS", "Los poderes se registran antes de que empiece la asamblea"
        )
    archivo = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "asambleas",
        documento[0],
        documento[1],
        PDF_O_IMAGEN,
        max_bytes,
    )
    return await _crear_poder(
        uow, contexto, asamblea, unidad_id, apoderado, None, archivo.id, ahora
    )


async def revocar_poder(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    poder_id: UUID,
    ahora: datetime,
) -> None:
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    poder = await uow.asambleas.poder_por_id(asamblea.id, poder_id)
    if poder is None or poder.revocado_en is not None:
        raise NoEncontrado("PODER_NO_ENCONTRADO", "El poder no existe o ya fue revocado")
    if not contexto.tiene_rol(Rol.ADMIN) and poder.unidad_id not in _unidades_propias(contexto):
        raise AccesoDenegado(
            "NO_ES_PROPIETARIO", "Solo el propietario de la unidad o la administración lo revoca"
        )
    if not asamblea.abierta_a_poderes:
        raise Conflicto("PODERES_CERRADOS", "Los poderes ya no se pueden revocar")
    await uow.asambleas.revocar_poder(poder.id, ahora)
    await _auditar(uow, contexto, "PODER_REVOCADO", "poder_asamblea", poder.id)
    await _publicar(uow, asamblea)


async def url_poder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    poder_id: UUID,
) -> str:
    if not _es_control(contexto):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración y el control lo ven")
    asamblea = await _asamblea(uow, contexto, asamblea_id)
    poder = await uow.asambleas.poder_por_id(asamblea.id, poder_id)
    if poder is None or poder.documento_archivo_id is None:
        raise NoEncontrado("PODER_SIN_DOCUMENTO", "El poder no tiene documento escaneado")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, poder.documento_archivo_id)
    )


# -- asistencia ------------------------------------------------------------------------------


async def _registrar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    unidad: UnidadAsamblea,
    representacion: Representacion,
    poder: Poder | None,
    usuario_id: UUID | None,
    ahora: datetime,
) -> Asistencia:
    asistencia = await uow.asambleas.registrar_asistencia(
        NuevaAsistencia(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            unidad_id=unidad.id,
            representacion=representacion,
            poder_id=poder.id if poder else None,
            usuario_id=usuario_id,
            coeficiente=unidad.coeficiente,
            registrada_por_id=contexto.usuario.id,
            llegada_en=ahora,
        )
    )
    await _auditar(
        uow,
        contexto,
        "ASISTENCIA_REGISTRADA",
        "asistencia_asamblea",
        asistencia.id,
        {"asambleaId": str(asamblea.id), "unidadId": str(unidad.id)},
    )
    return asistencia


async def registrar_mi_asistencia(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, ahora: datetime
) -> list[Asistencia]:
    """El propietario o apoderado se conecta: quedan presentes todas las unidades que
    representa y que no estaban ya registradas."""
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    if asamblea.datos.modalidad == ModalidadAsamblea.PRESENCIAL:
        raise Conflicto(
            "ASAMBLEA_PRESENCIAL", "En una asamblea presencial la asistencia la registra la mesa"
        )
    unidades = await uow.asambleas.unidades(contexto.conjunto_id)
    poderes = await uow.asambleas.poderes(asamblea.id)
    presentes = await uow.asambleas.presentes(asamblea.id)
    mias = [
        m
        for m in _mis_unidades(contexto, unidades, poderes, presentes)
        if m.poder_otorgado is None and m.asistencia is None
    ]
    if not mias:
        raise Conflicto(
            "SIN_UNIDADES_POR_REGISTRAR",
            "No tienes unidades por registrar: ya están presentes o diste poder por ellas",
        )
    poder_por_id = {p.id: p for p in poderes}
    registradas = [
        await _registrar(
            uow,
            contexto,
            asamblea,
            m.unidad,
            m.representacion,
            poder_por_id.get(m.poder_id) if m.poder_id else None,
            contexto.usuario.id,
            ahora,
        )
        for m in mias
    ]
    await _publicar(uow, asamblea)
    return registradas


async def retirarme(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, ahora: datetime
) -> None:
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    mias = [
        a for a in await uow.asambleas.presentes(asamblea.id) if a.usuario_id == contexto.usuario.id
    ]
    if not mias:
        raise Conflicto("NO_ESTAS_PRESENTE", "No tienes asistencia registrada")
    for asistencia in mias:
        await uow.asambleas.retirar(asistencia.id, ahora)
        await _auditar(uow, contexto, "ASISTENCIA_RETIRADA", "asistencia_asamblea", asistencia.id)
    await _publicar(uow, asamblea)


async def registrar_asistencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    representacion: Representacion,
    ahora: datetime,
) -> Asistencia:
    """La mesa registra a quien llega en persona: el propietario o el apoderado con poder."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    unidad = next(
        (u for u in await uow.asambleas.unidades(contexto.conjunto_id) if u.id == unidad_id), None
    )
    if unidad is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe o está inactiva")
    if any(a.unidad_id == unidad_id for a in await uow.asambleas.presentes(asamblea.id)):
        raise Conflicto("UNIDAD_PRESENTE", f"La unidad {unidad.etiqueta} ya está presente")
    poder = await uow.asambleas.poder_vigente(asamblea.id, unidad_id)
    if representacion == Representacion.APODERADO and poder is None:
        raise Conflicto("SIN_PODER", f"La unidad {unidad.etiqueta} no tiene poder registrado")
    if representacion == Representacion.PROPIETARIO and poder is not None:
        raise Conflicto(
            "PODER_VIGENTE",
            f"La unidad {unidad.etiqueta} la representa {poder.apoderado_nombre} con poder",
        )
    usuario_id = poder.apoderado_usuario_id if poder else None
    asistencia = await _registrar(
        uow, contexto, asamblea, unidad, representacion, poder, usuario_id, ahora
    )
    await _publicar(uow, asamblea)
    return asistencia


async def retirar_asistencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    ahora: datetime,
) -> None:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    presente = next(
        (a for a in await uow.asambleas.presentes(asamblea.id) if a.unidad_id == unidad_id), None
    )
    if presente is None:
        raise NoEncontrado("UNIDAD_NO_PRESENTE", "La unidad no está presente")
    await uow.asambleas.retirar(presente.id, ahora)
    await _auditar(uow, contexto, "ASISTENCIA_RETIRADA", "asistencia_asamblea", presente.id)
    await _publicar(uow, asamblea)


# -- votaciones ------------------------------------------------------------------------------


async def crear_votacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    enunciado: str,
    opciones: Sequence[str],
    mayoria: MayoriaVotacion,
    ahora: datetime,
) -> Votacion:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CONVOCADA, EstadoAsamblea.EN_CURSO)
    limpias = [_texto(o, "Cada opción", _MAX_OPCION) for o in opciones if o and o.strip()]
    if not _MIN_OPCIONES <= len(limpias) <= _MAX_OPCIONES:
        raise DatosInvalidos(
            "OPCIONES_INVALIDAS", f"La votación lleva de {_MIN_OPCIONES} a {_MAX_OPCIONES} opciones"
        )
    if len({o.casefold() for o in limpias}) != len(limpias):
        raise DatosInvalidos("OPCIONES_REPETIDAS", "Las opciones no se pueden repetir")
    votacion = await uow.asambleas.crear_votacion(
        NuevaVotacion(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            enunciado=_texto(enunciado, "La pregunta", _MAX_ENUNCIADO),
            opciones=tuple(limpias),
            mayoria=mayoria,
            creada_por_id=contexto.usuario.id,
            creada_en=ahora,
        )
    )
    await _auditar(uow, contexto, "VOTACION_CREADA", "votacion_asamblea", votacion.id)
    await _publicar(uow, asamblea)
    return votacion


async def _votacion(uow: UnidadDeTrabajo, asamblea: Asamblea, votacion_id: UUID) -> Votacion:
    votacion = await uow.asambleas.votacion(asamblea.id, votacion_id)
    if votacion is None:
        raise NoEncontrado("VOTACION_NO_ENCONTRADA", "La votación no existe")
    return votacion


async def abrir_votacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    ahora: datetime,
) -> Votacion:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    votacion = await _votacion(uow, asamblea, votacion_id)
    if votacion.estado != EstadoVotacion.PREPARADA:
        raise Conflicto("VOTACION_YA_ABIERTA", "La votación ya se abrió")
    await _sin_votacion_abierta(uow, asamblea)
    actual = quorum(
        await uow.asambleas.presentes(asamblea.id),
        await uow.asambleas.unidades(contexto.conjunto_id),
    )
    if not actual.permite_decidir(asamblea.convocatoria):
        if asamblea.convocatoria == Convocatoria.SEGUNDA:
            mensaje = "La segunda convocatoria exige al menos dos unidades representadas"
        else:
            mensaje = (
                f"No hay quórum para decidir: está representado el {actual.porcentaje} % del "
                "coeficiente y se necesita más del 50 %"
            )
        raise Conflicto("SIN_QUORUM", mensaje)
    await uow.asambleas.abrir_votacion(
        votacion.id, ahora, actual.unidades_presentes, actual.coeficiente_presente
    )
    await _auditar(
        uow,
        contexto,
        "VOTACION_ABIERTA",
        "votacion_asamblea",
        votacion.id,
        {"quorum": str(actual.porcentaje)},
    )
    await _publicar(uow, asamblea)
    return await _votacion(uow, asamblea, votacion.id)


async def cerrar_votacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    ahora: datetime,
) -> Votacion:
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    votacion = await _votacion(uow, asamblea, votacion_id)
    if votacion.estado != EstadoVotacion.ABIERTA:
        raise Conflicto("VOTACION_NO_ABIERTA", "La votación no está abierta")
    actual = quorum(
        await uow.asambleas.presentes(asamblea.id),
        await uow.asambleas.unidades(contexto.conjunto_id),
    )
    await uow.asambleas.cerrar_votacion(
        votacion.id, ahora, actual.unidades_presentes, actual.coeficiente_presente
    )
    await _auditar(
        uow,
        contexto,
        "VOTACION_CERRADA",
        "votacion_asamblea",
        votacion.id,
        {"quorum": str(actual.porcentaje)},
    )
    await _publicar(uow, asamblea)
    return await _votacion(uow, asamblea, votacion.id)


async def _emitir(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    votacion: Votacion,
    asistencia: Asistencia,
    opcion: int,
    usuario_id: UUID | None,
    ahora: datetime,
) -> None:
    await uow.asambleas.votar(
        NuevoVoto(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            votacion_id=votacion.id,
            unidad_id=asistencia.unidad_id,
            opcion=opcion,
            peso=peso_de(asamblea.datos.sistema_votacion, asistencia.coeficiente),
            asistencia_id=asistencia.id,
            usuario_id=usuario_id,
            registrado_por_id=contexto.usuario.id,
            emitido_en=ahora,
        )
    )


async def _abierta_para_votar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    opcion: int,
) -> tuple[Asamblea, Votacion]:
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    votacion = await _votacion(uow, asamblea, votacion_id)
    if votacion.estado != EstadoVotacion.ABIERTA:
        raise Conflicto("VOTACION_NO_ABIERTA", "La votación no está abierta")
    if not 0 <= opcion < len(votacion.opciones):
        raise DatosInvalidos("OPCION_INVALIDA", "La opción no existe en esta votación")
    return asamblea, votacion


async def votar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    opcion: int,
    unidad_ids: Sequence[UUID] | None,
    ahora: datetime,
) -> int:
    """Vota por las unidades presentes que el usuario representa y que aún no han votado.

    Con ``unidad_ids`` vota solo por esas (un apoderado puede votar distinto por cada
    unidad). Devuelve cuántos votos registró. El voto no se cambia después.
    """
    asamblea, votacion = await _abierta_para_votar(uow, contexto, asamblea_id, votacion_id, opcion)
    presentes = await uow.asambleas.presentes(asamblea.id)
    mias = {
        m.unidad.id: m.asistencia
        for m in _mis_unidades(
            contexto,
            await uow.asambleas.unidades(contexto.conjunto_id),
            await uow.asambleas.poderes(asamblea.id),
            presentes,
        )
        if m.asistencia is not None and m.poder_otorgado is None
    }
    if not mias:
        raise Conflicto("NO_ESTAS_PRESENTE", "Registra tu asistencia para votar con tus unidades")
    elegidas = set(unidad_ids) if unidad_ids else set(mias)
    if not elegidas <= set(mias):
        raise AccesoDenegado(
            "UNIDAD_AJENA", "Solo votas por las unidades presentes que representas"
        )
    ya = await uow.asambleas.unidades_que_votaron(votacion.id)
    pendientes = [u for u in sorted(elegidas, key=str) if u not in ya]
    if not pendientes:
        raise Conflicto("YA_VOTASTE", "Ya registraste el voto de tus unidades en esta votación")
    for unidad_id in pendientes:
        asistencia = mias[unidad_id]
        if asistencia is None:
            continue
        await _emitir(
            uow, contexto, asamblea, votacion, asistencia, opcion, contexto.usuario.id, ahora
        )
    await _auditar(
        uow,
        contexto,
        "VOTO_EMITIDO",
        "votacion_asamblea",
        votacion.id,
        {"unidades": [str(u) for u in pendientes]},
    )
    await _publicar(uow, asamblea)
    return len(pendientes)


async def registrar_voto(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    unidad_id: UUID,
    opcion: int,
    ahora: datetime,
) -> None:
    """La mesa registra el voto de quien está en el salón (por ejemplo, a mano alzada)."""
    _exigir_admin(contexto)
    asamblea, votacion = await _abierta_para_votar(uow, contexto, asamblea_id, votacion_id, opcion)
    presente = next(
        (a for a in await uow.asambleas.presentes(asamblea.id) if a.unidad_id == unidad_id), None
    )
    if presente is None:
        raise Conflicto("UNIDAD_NO_PRESENTE", "La unidad no está presente en la asamblea")
    if unidad_id in await uow.asambleas.unidades_que_votaron(votacion.id):
        raise Conflicto("YA_VOTO", f"La unidad {presente.unidad_etiqueta} ya votó")
    await _emitir(uow, contexto, asamblea, votacion, presente, opcion, presente.usuario_id, ahora)
    await _auditar(
        uow,
        contexto,
        "VOTO_REGISTRADO_POR_MESA",
        "votacion_asamblea",
        votacion.id,
        {"unidadId": str(unidad_id)},
    )
    await _publicar(uow, asamblea)
