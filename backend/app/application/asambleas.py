"""Asambleas de copropietarios presenciales, virtuales o mixtas (Fase 15).

Flujo:
    La administración convoca (CONVOCADA) y se avisa a los propietarios. Mientras tanto, cada
    propietario puede dar poder por la app, o la administración registra el poder en papel.
    Desde una hora antes, la administración instala la reunión (EN_CURSO) para registrar
    la llegada: cada propietario o apoderado registra su asistencia desde la app (virtual o
    mixta) o la mesa la registra (presencial o mixta). El quórum se recalcula con cada
    llegada y cada retiro.
    Desde la hora convocada, la administración abre cada votación solo si hay quórum para
    decidir; al abrirla y al cerrarla se guarda el quórum y el total de la copropiedad como
    constancia. Si al cerrarla ya no hay quórum, la votación queda sin quórum al cierre y no
    adopta decisión. Al final la cierra (CERRADA) o, si no hubo quórum, la declara
    SIN_QUORUM y puede convocar la segunda reunión (art. 41), que copia de la primera el
    tipo, el orden del día, el sistema de votación, el límite de poderes, la tolerancia del
    quórum y la retención de los poderes escaneados.

El sistema de votación y el límite de poderes de la primera convocatoria arrancan con los del
reglamento (sección «Reglamento» de la configuración) y se pueden ajustar para cada asamblea.
Al convocarse, cada asamblea guarda además la espera antes de declararla sin quórum y los años
que se conservan las copias escaneadas de los poderes vigentes en el reglamento: un cambio
posterior del reglamento solo aplica a las asambleas que se convoquen después. Vencido el
plazo de impugnación (dos meses desde que se adjunta el acta) la copia solo la descarga la
administración, con auditoría de cada descarga; vencida la retención, una tarea periódica
borra la copia y el documento del apoderado.

La mesa solo registra votos de las asistencias que ella registró en el salón: quien asiste
desde la app vota desde la app. Los votos de la mesa no quedan a nombre de ningún usuario.

Lo que la plataforma no hace: transmitir la reunión (el enlace es de la herramienta de
videollamada que elija el conjunto) ni redactar el acta (se adjunta firmada al cerrar).
"""

import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from app.application import accesos_sensibles
from app.application.archivos import PDF_O_IMAGEN, SOLO_PDF, guardar_archivo, url_de
from app.application.consejo import PersonaCambio, propietarios_activos
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.asambleas import (
    Asamblea,
    AsambleaPorDepurar,
    Asistencia,
    DatosAsamblea,
    NuevaAsamblea,
    NuevaAsistencia,
    NuevaPostulacion,
    NuevaVotacion,
    NuevoPoder,
    NuevoVoto,
    Poder,
    Postulacion,
    Quorum,
    ReglamentoAsambleas,
    Resultado,
    ResultadoEleccion,
    UnidadAsamblea,
    Votacion,
    Voto,
    estado_escaneo,
    fin_plazo_impugnacion,
    normalizar_documento,
    peso_de,
    quorum,
    resultado,
    resultado_eleccion,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    Convocatoria,
    EstadoAsamblea,
    EstadoEscaneoPoder,
    EstadoVotacion,
    MayoriaVotacion,
    ModalidadAsamblea,
    OrigenAsistencia,
    Representacion,
    RetiroAsistencia,
    Rol,
    SistemaVotacion,
    TipoAsamblea,
    TipoResidente,
    TipoVotacion,
)
from app.domain.puertos import (
    AlmacenArchivos,
    AvisoInmediato,
    EventoTiempoReal,
    LimpiadorImagenes,
    UnidadDeTrabajo,
)

# Antelación mínima de la convocatoria a una asamblea ordinaria (Ley 675, art. 39).
DIAS_CONVOCATORIA_ORDINARIA = 15
# Desde cuándo se puede instalar la reunión para registrar la llegada de los asistentes.
MINUTOS_ANTES_DE_INSTALAR = 60
# Con cuánta anticipación se recuerda la asamblea a los propietarios. Si se convocó con menos
# anticipación que esta, no se recuerda: el aviso de la convocatoria es reciente.
HORAS_RECORDATORIO = 24
EVENTO_ASAMBLEA = "ASAMBLEA"
# Recurso con que queda en el control del control la consulta del documento de un poder.
RECURSO_PODER = "PODER_ASAMBLEA"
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
_MAX_PRESENTACION = 500
_MAX_PUESTOS = 15
_MAX_CANDIDATOS = 40
_DOCUMENTO_MIN = 3
_DOCUMENTO_MAX = 20
_log = logging.getLogger(__name__)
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
    # Opciones con que votó cada una de mis unidades (unidad → opciones; una en las
    # votaciones de decisión).
    mis_votos: dict[UUID, tuple[int, ...]]
    # Solo en la elección del consejo.
    eleccion: ResultadoEleccion | None = None


@dataclass(frozen=True, slots=True)
class DetalleAsamblea:
    asamblea: Asamblea
    quorum: Quorum
    es_control: bool
    # Solo la administración sabe si el apoderado tiene cuenta (no se revela a los demás).
    es_admin: bool
    mis_unidades: Sequence[MiUnidad]
    poderes: Sequence[Poder]
    # Historia de llegadas y retiros (solo para la administración y los órganos de control).
    asistencias: Sequence[Asistencia]
    votaciones: Sequence[VotacionConResultado]
    # Votos nominales (solo para la administración y los órganos de control).
    votos: Sequence[Voto]
    segunda_convocatoria_id: UUID | None
    # Estado de la copia escaneada de cada poder en papel (poder → estado).
    escaneos: Mapping[UUID, EstadoEscaneoPoder | None]
    # Desde cuándo las copias escaneadas solo las descarga la administración.
    escaneos_solo_admin_desde: datetime | None
    # Elección del consejo: postulaciones vigentes y si el usuario puede postularse.
    postulaciones: Sequence[Postulacion] = ()
    puede_postularse: bool = False
    mi_postulacion_id: UUID | None = None
    # Propietarios que la mesa puede postular (solo la administración, con postulaciones
    # abiertas).
    elegibles: Sequence[PersonaCambio] = ()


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


async def _apoderados_con_cuenta(uow: UnidadDeTrabajo, asamblea: Asamblea) -> list[Usuario]:
    """Apoderados con poder vigente que tienen cuenta en el conjunto (votan desde la app)."""
    apoderados: list[Usuario] = []
    vistos: set[UUID] = set()
    for poder in await uow.asambleas.poderes(asamblea.id):
        usuario_id = poder.apoderado_usuario_id
        if usuario_id is None or usuario_id in vistos:
            continue
        vistos.add(usuario_id)
        usuario = await uow.usuarios.por_id(usuario_id)
        if usuario is not None and await uow.membresias.activas_en_conjunto(
            usuario_id, asamblea.conjunto_id
        ):
            apoderados.append(usuario)
    return apoderados


async def _avisar_propietarios(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    asamblea: Asamblea,
    tipo: str,
    titulo: str,
    cuerpo: str,
    *,
    con_apoderados: bool = False,
) -> None:
    destinatarios = await _propietarios(uow, asamblea.conjunto_id)
    if con_apoderados:
        destinatarios += await _apoderados_con_cuenta(uow, asamblea)
    await notificaciones.notificar(
        uow,
        asamblea.conjunto_id,
        destinatarios,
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
    """Lo que trae la convocatoria. En una segunda convocatoria el tipo, el orden del día, el
    sistema de votación y el límite de poderes se copian de la primera (no se envían).

    En la primera, si no trae el sistema de votación (``None``) o el límite de poderes
    (``max_poderes_del_reglamento``), se toman del reglamento del conjunto. Un límite enviado
    como ``None`` significa «sin límite» para esta asamblea."""

    tipo: TipoAsamblea | None
    modalidad: ModalidadAsamblea
    titulo: str
    orden_del_dia: Sequence[str] | None
    fecha_hora: datetime
    lugar: str | None
    enlace_reunion: str | None
    sistema_votacion: SistemaVotacion | None
    max_poderes: int | None
    max_poderes_del_reglamento: bool = False


def _de_la_primera(entrada: DatosConvocatoria, previa: Asamblea) -> DatosConvocatoria:
    """La segunda convocatoria es la misma reunión: decide sobre el mismo orden del día, con
    el mismo sistema de votación y el mismo límite de poderes (Ley 675, art. 41)."""
    p = previa.datos
    return replace(
        entrada,
        tipo=p.tipo,
        orden_del_dia=p.orden_del_dia,
        sistema_votacion=p.sistema_votacion,
        max_poderes=p.max_poderes,
        max_poderes_del_reglamento=False,
    )


def _del_reglamento(
    entrada: DatosConvocatoria, reglamento: ReglamentoAsambleas
) -> DatosConvocatoria:
    """La primera convocatoria arranca con el sistema de votación y el límite de poderes del
    reglamento; lo que la administración envía para esta asamblea prevalece."""
    return replace(
        entrada,
        sistema_votacion=entrada.sistema_votacion or reglamento.sistema_votacion,
        max_poderes=reglamento.max_poderes
        if entrada.max_poderes_del_reglamento
        else entrada.max_poderes,
        max_poderes_del_reglamento=False,
    )


async def reglamento(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> ReglamentoAsambleas:
    """Valores del reglamento con que arranca el formulario de la convocatoria."""
    _exigir_admin(contexto)
    return await uow.asambleas.reglamento(contexto.conjunto_id)


def _orden_del_dia(orden: Sequence[str] | None) -> tuple[str, ...]:
    puntos = tuple(
        _texto(p, "Cada punto del orden del día", _MAX_PUNTO)
        for p in orden or ()
        if p and p.strip()
    )
    if not puntos:
        raise DatosInvalidos("ORDEN_DEL_DIA_VACIO", "La convocatoria debe traer el orden del día")
    if len(puntos) > _MAX_PUNTOS:
        raise DatosInvalidos(
            "ORDEN_DEL_DIA_LARGO", f"El orden del día admite máximo {_MAX_PUNTOS} puntos"
        )
    return puntos


def _validar_convocatoria(
    entrada: DatosConvocatoria, convocatoria: Convocatoria, ahora: datetime
) -> DatosAsamblea:
    titulo = _texto(entrada.titulo, "El título", _MAX_TITULO)
    if entrada.tipo is None:
        raise DatosInvalidos("DATO_REQUERIDO", "El tipo de asamblea es obligatorio")
    if entrada.sistema_votacion is None:
        raise DatosInvalidos("DATO_REQUERIDO", "El sistema de votación es obligatorio")
    puntos = _orden_del_dia(entrada.orden_del_dia)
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
        entrada = _de_la_primera(entrada, previa)
        reglas = previa.reglas
    else:
        vigente = await uow.asambleas.reglamento(contexto.conjunto_id)
        entrada = _del_reglamento(entrada, vigente)
        reglas = vigente.reglas
    datos = _validar_convocatoria(entrada, convocatoria, ahora)
    asamblea = await uow.asambleas.crear(
        NuevaAsamblea(
            conjunto_id=contexto.conjunto_id,
            datos=datos,
            reglas=reglas,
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
    """Tarea periódica: recuerda a los propietarios las asambleas de las próximas horas.

    Las asambleas quedan tomadas (``SKIP LOCKED``) y cada una se marca y se avisa en su propio
    punto de guardado: dos ejecuciones simultáneas no recuerdan dos veces, y si el aviso de
    una falla, su marca se deshace y se reintenta en la siguiente ejecución. Las convocadas
    con menos de 24 horas de anticipación no se recuerdan."""
    antelacion = timedelta(hours=HORAS_RECORDATORIO)
    recordadas = 0
    for asamblea in await uow.asambleas.por_recordar(ahora, ahora + antelacion, antelacion):
        try:
            async with uow.punto_de_guardado():
                if not await uow.asambleas.marcar_recordada(asamblea.id, ahora):
                    continue
                await _avisar_propietarios(
                    uow,
                    notificaciones,
                    asamblea,
                    "ASAMBLEA_PROXIMA",
                    f"Recuerda la asamblea: {asamblea.datos.titulo}",
                    f"Es el {_cuando(asamblea)}, {_donde(asamblea.datos)}. Si no puedes "
                    "asistir, todavía puedes dar tu poder desde la app.",
                )
        except Exception:
            _log.exception("No se pudo recordar la asamblea %s", asamblea.id)
            continue
        recordadas += 1
    return recordadas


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
    ve solo aquellas en que tiene un poder. Los demás (arrendatarios, familiares, personal)
    reciben ``403``."""
    asambleas = await uow.asambleas.listar(contexto.conjunto_id)
    if _es_control(contexto) or _unidades_propias(contexto):
        return list(asambleas)
    visibles = []
    for asamblea in asambleas:
        poderes = await uow.asambleas.poderes(asamblea.id)
        if any(p.apoderado_usuario_id == contexto.usuario.id for p in poderes):
            visibles.append(asamblea)
    if not visibles:
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Las asambleas son para los propietarios y sus apoderados"
        )
    return visibles


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID, ahora: datetime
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
        # Una votación cerrada se calcula solo con lo que se guardó al cerrarla.
        presente, total = (
            votacion.pesos_al_cierre(sistema)
            if votacion.estado == EstadoVotacion.CERRADA
            else (actual.peso_presente(sistema), actual.peso_total(sistema))
        )
        mis_votos: dict[UUID, tuple[int, ...]] = {}
        for v in votos:
            if v.votacion_id == votacion.id and v.unidad_id in mis_ids:
                mis_votos[v.unidad_id] = tuple(sorted((*mis_votos.get(v.unidad_id, ()), v.opcion)))
        votaciones.append(
            VotacionConResultado(
                votacion=votacion,
                resultado=resultado(votacion, presente, total),
                mis_votos=mis_votos,
                eleccion=resultado_eleccion(votacion) if votacion.es_eleccion else None,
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
    postulaciones = await uow.asambleas.postulaciones(asamblea.id) if asamblea.elige_consejo else ()
    mia = next((p for p in postulaciones if p.usuario_id == contexto.usuario.id), None)
    abiertas = _postulaciones_abiertas(asamblea, [v.votacion for v in votaciones])
    elegibles: list[PersonaCambio] = []
    if abiertas and contexto.tiene_rol(Rol.ADMIN):
        postulados = {p.usuario_id for p in postulaciones}
        elegibles = sorted(
            (
                p
                for p in (await propietarios_activos(uow, contexto.conjunto_id)).values()
                if p.id not in postulados
            ),
            key=lambda p: p.nombre_completo.lower(),
        )
    return DetalleAsamblea(
        asamblea=asamblea,
        quorum=actual,
        es_control=es_control,
        es_admin=contexto.tiene_rol(Rol.ADMIN),
        mis_unidades=mis_unidades,
        poderes=visibles,
        asistencias=await uow.asambleas.asistencias(asamblea.id) if es_control else (),
        votaciones=votaciones,
        votos=votos if es_control else (),
        segunda_convocatoria_id=segunda.id if segunda else None,
        escaneos={p.id: estado_escaneo(p, asamblea, ahora) for p in visibles},
        escaneos_solo_admin_desde=fin_plazo_impugnacion(asamblea),
        postulaciones=postulaciones,
        puede_postularse=mia is None and contexto.es_propietario and abiertas,
        mi_postulacion_id=mia.id if mia else None,
        elegibles=elegibles,
    )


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
            con_apoderados=True,
        )
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


def _exigir_hora_convocada(asamblea: Asamblea, ahora: datetime, que: str) -> None:
    """Antes de la hora convocada la reunión solo registra la llegada de los asistentes."""
    desde = asamblea.datos.fecha_hora
    if ahora < desde:
        raise Conflicto(
            "ANTES_DE_LA_HORA",
            f"{que} desde las {desde.strftime('%H:%M')} del {desde.strftime('%d/%m/%Y')}; "
            "antes solo se registra la llegada de los asistentes",
        )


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
    _exigir_hora_convocada(asamblea, ahora, "La asamblea se declara sin quórum")
    # La espera que guardó la asamblea al convocarse (no la del reglamento vigente).
    tolerancia = asamblea.reglas.minutos_tolerancia_quorum
    desde = asamblea.datos.fecha_hora + timedelta(minutes=tolerancia)
    if ahora < desde:
        faltan = math.ceil((desde - ahora).total_seconds() / 60)
        raise Conflicto(
            "TOLERANCIA_SIN_QUORUM",
            f"La asamblea se convocó con {tolerancia} minutos de espera después de la hora "
            f"convocada antes de declararla sin quórum; faltan {faltan} minutos",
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
    ahora: datetime,
) -> Asamblea:
    """Adjunta el acta firmada una sola vez: no se reemplaza (lo impide también la base).
    Desde ``ahora`` (su comunicación) corren los dos meses del plazo de impugnación.

    Una corrección del acta se aprueba como un acta nueva en la siguiente asamblea; versionar
    actas dentro de la plataforma queda fuera de esta revisión."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CERRADA)
    if asamblea.acta_archivo_id is not None:
        raise Conflicto("ACTA_YA_ADJUNTA", "La asamblea ya tiene el acta adjunta: no se reemplaza")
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
    if not await uow.asambleas.adjuntar_acta(asamblea.id, archivo.id, ahora):
        raise Conflicto("ACTA_YA_ADJUNTA", "La asamblea ya tiene el acta adjunta: no se reemplaza")
    await _auditar(
        uow,
        contexto,
        "ACTA_ASAMBLEA_ADJUNTA",
        "asamblea",
        asamblea.id,
        {"archivoId": str(archivo.id), "hashSha256": archivo.hash_sha256},
    )
    await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def url_acta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    ahora: datetime,
) -> str:
    informacion = await detalle(uow, contexto, asamblea_id, ahora)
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


@dataclass(frozen=True, slots=True)
class _PoderValidado:
    unidad_id: UUID
    nombre: str
    # Solo letras y números, en mayúsculas.
    documento: str
    cuenta: Usuario | None


def _documento_apoderado(valor: str) -> str:
    """Admite puntos, guiones y espacios al escribirlo; se guarda solo con letras y números,
    como lo agrupa la vigilancia antifraude."""
    if any(not (c.isascii() and (c.isalnum() or c in ".- ")) for c in valor):
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento del apoderado admite de 3 a 20 letras o números"
        )
    documento = normalizar_documento(valor)
    if not _DOCUMENTO_MIN <= len(documento) <= _DOCUMENTO_MAX:
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento del apoderado admite de 3 a 20 letras o números"
        )
    return documento


async def _validar_poder(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    unidad_id: UUID,
    apoderado: Apoderado,
    otorgado_por_id: UUID | None,
) -> _PoderValidado:
    """Todas las reglas del poder, antes de guardar nada (ni el documento escaneado)."""
    if not asamblea.abierta_a_poderes:
        raise Conflicto(
            "PODERES_CERRADOS", "Los poderes se registran antes de que empiece la asamblea"
        )
    unidades = {u.id for u in await uow.asambleas.unidades(contexto.conjunto_id)}
    if unidad_id not in unidades:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe o está inactiva")
    nombre = _texto(apoderado.nombre, "El nombre del apoderado", _MAX_NOMBRE)
    documento = _documento_apoderado(apoderado.documento)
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
    return _PoderValidado(unidad_id=unidad_id, nombre=nombre, documento=documento, cuenta=cuenta)


async def _crear_poder(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    validado: _PoderValidado,
    otorgado_por_id: UUID | None,
    documento_archivo_id: UUID | None,
    ahora: datetime,
) -> Poder:
    poder = await uow.asambleas.crear_poder(
        NuevoPoder(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            unidad_id=validado.unidad_id,
            otorgado_por_id=otorgado_por_id,
            apoderado_usuario_id=validado.cuenta.id if validado.cuenta else None,
            apoderado_nombre=validado.nombre,
            apoderado_documento=validado.documento,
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
        {"asambleaId": str(asamblea.id), "unidadId": str(validado.unidad_id)},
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
    validado = await _validar_poder(
        uow, contexto, asamblea, unidad_id, apoderado, contexto.usuario.id
    )
    return await _crear_poder(uow, contexto, asamblea, validado, contexto.usuario.id, None, ahora)


async def registrar_poder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    apoderado: Apoderado,
    documento: tuple[str, bytes],
    max_bytes: int,
    ahora: datetime,
) -> Poder:
    """La administración registra un poder firmado en papel, con su copia escaneada.

    Se valida todo antes de subir la copia: un poder rechazado no deja documentos con datos
    personales en el almacén."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    validado = await _validar_poder(uow, contexto, asamblea, unidad_id, apoderado, None)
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
        limpiador=limpiador,
    )
    return await _crear_poder(uow, contexto, asamblea, validado, None, archivo.id, ahora)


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


async def revocar_poderes_de_saliente(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    unidad_id: UUID,
    usuario_id: UUID,
    sale_del_conjunto: bool,
    ahora: datetime,
) -> None:
    """Quien deja la unidad ya no representa a nadie ni deja a otro representándola.

    Se revocan los poderes vigentes de asambleas aún no instaladas que otorgó o recibió para la
    unidad y, si sale del conjunto, los que recibió de cualquier unidad: sin cuenta no podría
    entrar, y como cada unidad tiene un solo poder vigente, la unidad quedaría sin quórum sin que
    su propietario lo note. Los de una asamblea en curso no se tocan (la asistencia y los votos
    ya registrados son de la sesión)."""
    revocados = await uow.asambleas.revocar_poderes_de_saliente(
        conjunto_id,
        unidad_id,
        usuario_id,
        como_apoderado_en_todo_el_conjunto=sale_del_conjunto,
        cuando=ahora,
    )
    for poder_id, asamblea_id in revocados:
        await uow.auditoria.registrar(
            EventoAuditoria(
                accion="PODER_REVOCADO",
                entidad="poder_asamblea",
                entidad_id=str(poder_id),
                usuario_id=actor_id,
                conjunto_id=conjunto_id,
                datos={
                    "motivo": "SALIDA_DE_LA_UNIDAD",
                    "usuarioId": str(usuario_id),
                    "asambleaId": str(asamblea_id),
                },
            )
        )
    for asamblea_id in {a for _, a in revocados}:
        await uow.eventos.publicar(
            EventoTiempoReal(
                conjunto_id=conjunto_id,
                tipo=EVENTO_ASAMBLEA,
                roles=frozenset(Rol),
                datos={"asambleaId": str(asamblea_id)},
            )
        )


async def url_poder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    poder_id: UUID,
    ahora: datetime,
) -> str:
    """El documento firmado trae datos personales.

    Mientras corre el plazo de impugnación lo ven la administración y los órganos de control,
    y la consulta de un consejero, auditor o revisor fiscal queda en el control del control.
    Vencido el plazo solo lo descarga la administración y cada descarga queda en la
    auditoría. Vencida la retención del reglamento, la copia ya no existe."""
    if not _es_control(contexto):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración y el control lo ven")
    asamblea = await _asamblea(uow, contexto, asamblea_id)
    poder = await uow.asambleas.poder_por_id(asamblea.id, poder_id)
    estado = estado_escaneo(poder, asamblea, ahora) if poder is not None else None
    if poder is None or estado is None:
        raise NoEncontrado("PODER_SIN_DOCUMENTO", "El poder no tiene documento escaneado")
    if estado == EstadoEscaneoPoder.ELIMINADO or poder.documento_archivo_id is None:
        raise NoEncontrado(
            "ESCANEO_ELIMINADO",
            "La copia escaneada del poder se borró al vencer la retención del reglamento",
        )
    if estado == EstadoEscaneoPoder.SOLO_ADMIN:
        if not contexto.tiene_rol(Rol.ADMIN):
            raise AccesoDenegado(
                "ESCANEO_SOLO_ADMIN",
                "Vencido el plazo de impugnación, la copia del poder solo la descarga la "
                "administración",
            )
        await _auditar(
            uow,
            contexto,
            "PODER_ESCANEO_DESCARGADO",
            "poder_asamblea",
            poder.id,
            {"asambleaId": str(asamblea.id), "unidadId": str(poder.unidad_id)},
        )
    else:
        await accesos_sensibles.registrar(
            uow, contexto, RECURSO_PODER, poder.id, poder.unidad_id, ahora
        )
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
    origen: OrigenAsistencia,
    asistente_documento: str | None = None,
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
            origen=origen,
            asistente_documento=asistente_documento,
        )
    )
    await _auditar(
        uow,
        contexto,
        "ASISTENCIA_REGISTRADA",
        "asistencia_asamblea",
        asistencia.id,
        {"asambleaId": str(asamblea.id), "unidadId": str(unidad.id), "origen": origen.value},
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
            OrigenAsistencia.APP,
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
    # Solo lo que registró desde la app: lo que registró la mesa lo retira la mesa.
    mias = [
        a
        for a in await uow.asambleas.presentes(asamblea.id)
        if a.usuario_id == contexto.usuario.id and a.origen == OrigenAsistencia.APP
    ]
    if not mias:
        raise Conflicto("NO_ESTAS_PRESENTE", "No tienes asistencia registrada")
    for asistencia in mias:
        await uow.asambleas.retirar(asistencia.id, ahora, RetiroAsistencia.ASISTENTE)
        await _auditar(uow, contexto, "ASISTENCIA_RETIRADA", "asistencia_asamblea", asistencia.id)
    await _publicar(uow, asamblea)


async def registrar_asistencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    representacion: Representacion,
    ahora: datetime,
    asistente_documento: str | None = None,
) -> Asistencia:
    """La mesa registra a quien llega en persona: el propietario o el apoderado con poder.

    La asistencia no queda a nombre de ningún usuario (la persona está en el salón, no en la
    app). En segunda convocatoria se pide el documento de quien llega por su unidad, para
    contar personas distintas (art. 41); el del apoderado ya está en el poder."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    if asamblea.datos.modalidad == ModalidadAsamblea.VIRTUAL:
        raise Conflicto(
            "ASAMBLEA_VIRTUAL",
            "En una asamblea virtual cada asistente registra su asistencia desde la app",
        )
    documento = (
        _documento_asistente(asistente_documento)
        if representacion == Representacion.PROPIETARIO and asistente_documento
        else None
    )
    if (
        asamblea.convocatoria == Convocatoria.SEGUNDA
        and representacion == Representacion.PROPIETARIO
        and documento is None
    ):
        raise DatosInvalidos(
            "FALTA_DOCUMENTO_ASISTENTE",
            "En segunda convocatoria indica el documento de quien asiste por la unidad",
        )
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
    asistencia = await _registrar(
        uow,
        contexto,
        asamblea,
        unidad,
        representacion,
        poder,
        None,
        ahora,
        OrigenAsistencia.MESA,
        documento,
    )
    await _publicar(uow, asamblea)
    return asistencia


def _documento_asistente(valor: str) -> str:
    documento = normalizar_documento(valor)
    if not _DOCUMENTO_MIN <= len(documento) <= _DOCUMENTO_MAX:
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO", "El documento del asistente admite de 3 a 20 letras o números"
        )
    return documento


async def retirar_asistencia(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    unidad_id: UUID,
    motivo: str | None,
    ahora: datetime,
) -> None:
    """La mesa registra un retiro. Si la asistencia se hizo desde la app, la mesa la cierra
    solo con un motivo, que queda en la asistencia y en la auditoría."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    presente = next(
        (a for a in await uow.asambleas.presentes(asamblea.id) if a.unidad_id == unidad_id), None
    )
    if presente is None:
        raise NoEncontrado("UNIDAD_NO_PRESENTE", "La unidad no está presente")
    limpio = _opcional(motivo, "El motivo", _MAX_MOTIVO)
    if presente.origen == OrigenAsistencia.APP and limpio is None:
        raise DatosInvalidos(
            "MOTIVO_REQUERIDO",
            f"La unidad {presente.unidad_etiqueta} registró su asistencia desde la app: indica "
            "el motivo para retirarla",
        )
    await uow.asambleas.retirar(presente.id, ahora, RetiroAsistencia.MESA, limpio)
    await _auditar(
        uow,
        contexto,
        "ASISTENCIA_RETIRADA",
        "asistencia_asamblea",
        presente.id,
        {
            "asambleaId": str(asamblea.id),
            "unidadId": str(unidad_id),
            "origen": presente.origen.value,
            "motivo": limpio,
        },
    )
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
    _exigir_hora_convocada(asamblea, ahora, "Las votaciones se abren")
    votacion = await _votacion(uow, asamblea, votacion_id)
    if votacion.estado != EstadoVotacion.PREPARADA:
        raise Conflicto("VOTACION_YA_ABIERTA", "La votación ya se abrió")
    await _sin_votacion_abierta(uow, asamblea)
    actual = quorum(
        await uow.asambleas.presentes(asamblea.id),
        await uow.asambleas.unidades(contexto.conjunto_id),
    )
    if not actual.permite_decidir(asamblea.convocatoria):
        raise Conflicto("SIN_QUORUM", _sin_quorum(asamblea, actual))
    await uow.asambleas.abrir_votacion(votacion.id, ahora, actual)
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


def _sin_quorum(asamblea: Asamblea, actual: Quorum) -> str:
    if asamblea.convocatoria == Convocatoria.SEGUNDA:
        return (
            "La segunda convocatoria exige al menos dos propietarios o apoderados distintos "
            "presentes"
        )
    return (
        f"No hay quórum para decidir: está representado el {actual.porcentaje} % del "
        "coeficiente y se necesita más del 50 %"
    )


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
    # Si al cerrar ya no hay quórum para decidir, la votación no adopta decisión.
    sin_quorum = not actual.permite_decidir(asamblea.convocatoria)
    await uow.asambleas.cerrar_votacion(votacion.id, ahora, actual, sin_quorum)
    await _auditar(
        uow,
        contexto,
        "VOTACION_CERRADA",
        "votacion_asamblea",
        votacion.id,
        {"quorum": str(actual.porcentaje), "sinQuorumAlCierre": sin_quorum},
    )
    await _publicar(uow, asamblea)
    return await _votacion(uow, asamblea, votacion.id)


async def _emitir(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    votacion: Votacion,
    asistencia: Asistencia,
    opciones: Sequence[int],
    usuario_id: UUID | None,
    ahora: datetime,
) -> None:
    """Un voto por opción marcada (en la elección, uno por postulante), con el mismo peso."""
    for opcion in opciones:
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


def _opciones_validas(votacion: Votacion, opciones: Sequence[int]) -> tuple[int, ...]:
    marcadas = tuple(sorted(set(opciones)))
    if not marcadas:
        raise DatosInvalidos("OPCION_REQUERIDA", "Elige una opción")
    if any(not 0 <= o < len(votacion.opciones) for o in marcadas):
        raise DatosInvalidos("OPCION_INVALIDA", "La opción no existe en esta votación")
    if len(marcadas) > votacion.maximo_opciones:
        raise DatosInvalidos(
            "DEMASIADAS_OPCIONES",
            f"Marca hasta {votacion.maximo_opciones} postulantes"
            if votacion.es_eleccion
            else "Elige una sola opción",
        )
    return marcadas


async def _abierta_para_votar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    opciones: Sequence[int],
) -> tuple[Asamblea, Votacion, tuple[int, ...]]:
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.EN_CURSO)
    votacion = await _votacion(uow, asamblea, votacion_id)
    if votacion.estado != EstadoVotacion.ABIERTA:
        raise Conflicto("VOTACION_NO_ABIERTA", "La votación no está abierta")
    return asamblea, votacion, _opciones_validas(votacion, opciones)


async def votar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    votacion_id: UUID,
    opciones: Sequence[int],
    unidad_ids: Sequence[UUID] | None,
    ahora: datetime,
) -> int:
    """Vota por las unidades presentes que el usuario representa y que aún no han votado.

    Con ``unidad_ids`` vota solo por esas (un apoderado puede votar distinto por cada
    unidad). En la elección del consejo marca hasta tantos postulantes como puestos.
    Devuelve por cuántas unidades votó. El voto no se cambia después.
    """
    asamblea, votacion, marcadas = await _abierta_para_votar(
        uow, contexto, asamblea_id, votacion_id, opciones
    )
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
            uow, contexto, asamblea, votacion, asistencia, marcadas, contexto.usuario.id, ahora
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
    opciones: Sequence[int],
    ahora: datetime,
) -> None:
    """La mesa registra el voto de quien está en el salón (por ejemplo, a mano alzada).

    Solo por las asistencias que registró la mesa: quien asiste desde la app vota desde la
    app. El voto no queda a nombre de ningún usuario; ``registrado_por`` dice quién lo anotó.
    """
    _exigir_admin(contexto)
    asamblea, votacion, marcadas = await _abierta_para_votar(
        uow, contexto, asamblea_id, votacion_id, opciones
    )
    presente = next(
        (a for a in await uow.asambleas.presentes(asamblea.id) if a.unidad_id == unidad_id), None
    )
    if presente is None:
        raise Conflicto("UNIDAD_NO_PRESENTE", "La unidad no está presente en la asamblea")
    if presente.origen != OrigenAsistencia.MESA:
        raise Conflicto(
            "ASISTENCIA_DESDE_LA_APP",
            f"La unidad {presente.unidad_etiqueta} asiste desde la app: vota desde la app",
        )
    if unidad_id in await uow.asambleas.unidades_que_votaron(votacion.id):
        raise Conflicto("YA_VOTO", f"La unidad {presente.unidad_etiqueta} ya votó")
    await _emitir(uow, contexto, asamblea, votacion, presente, marcadas, None, ahora)
    await _auditar(
        uow,
        contexto,
        "VOTO_REGISTRADO_POR_MESA",
        "votacion_asamblea",
        votacion.id,
        {"unidadId": str(unidad_id)},
    )
    await _publicar(uow, asamblea)


# -- elección del consejo (Ley 675, art. 53) ------------------------------------------------


def _postulaciones_abiertas(asamblea: Asamblea, votaciones: Sequence[Votacion]) -> bool:
    """Se postula desde que la asamblea elige consejo hasta que se prepara la elección."""
    return (
        asamblea.elige_consejo
        and asamblea.estado in (EstadoAsamblea.CONVOCADA, EstadoAsamblea.EN_CURSO)
        and not any(v.es_eleccion for v in votaciones)
    )


async def _exigir_postulaciones_abiertas(uow: UnidadDeTrabajo, asamblea: Asamblea) -> None:
    if not asamblea.elige_consejo:
        raise Conflicto("NO_ELIGE_CONSEJO", "Esta asamblea no elige consejo")
    _exigir_estado(asamblea, EstadoAsamblea.CONVOCADA, EstadoAsamblea.EN_CURSO)
    if not _postulaciones_abiertas(asamblea, await uow.asambleas.votaciones(asamblea.id)):
        raise Conflicto(
            "POSTULACIONES_CERRADAS", "La elección ya se preparó: no se reciben postulaciones"
        )


async def abrir_postulaciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, asamblea_id: UUID
) -> Asamblea:
    """La asamblea elige consejo: los propietarios pueden postularse desde la app."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    _exigir_estado(asamblea, EstadoAsamblea.CONVOCADA, EstadoAsamblea.EN_CURSO)
    if not asamblea.elige_consejo:
        await uow.asambleas.marcar_elige_consejo(asamblea.id)
        await _auditar(uow, contexto, "ELECCION_CONSEJO_ANUNCIADA", "asamblea", asamblea.id)
        await _publicar(uow, asamblea)
    return await _asamblea(uow, contexto, asamblea.id)


async def _crear_postulacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea: Asamblea,
    usuario_id: UUID,
    presentacion: str | None,
    ahora: datetime,
) -> Postulacion:
    await _exigir_postulaciones_abiertas(uow, asamblea)
    if usuario_id not in await propietarios_activos(uow, contexto.conjunto_id):
        raise Conflicto(
            "NO_ES_PROPIETARIO", "Solo un propietario activo del conjunto se postula al consejo"
        )
    if any(p.usuario_id == usuario_id for p in await uow.asambleas.postulaciones(asamblea.id)):
        raise Conflicto("YA_POSTULADO", "Ya está postulado al consejo en esta asamblea")
    postulacion = await uow.asambleas.postular(
        NuevaPostulacion(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            usuario_id=usuario_id,
            presentacion=_opcional(presentacion, "La presentación", _MAX_PRESENTACION),
            registrada_por_id=contexto.usuario.id,
            postulada_en=ahora,
        )
    )
    await _auditar(
        uow,
        contexto,
        "POSTULACION_CONSEJO",
        "postulacion_consejo",
        postulacion.id,
        {"usuarioId": str(usuario_id)},
    )
    await _publicar(uow, asamblea)
    return postulacion


async def postularme(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    presentacion: str | None,
    ahora: datetime,
) -> Postulacion:
    """Un propietario se postula al consejo que elegirá la asamblea."""
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    return await _crear_postulacion(
        uow, contexto, asamblea, contexto.usuario.id, presentacion, ahora
    )


async def postular(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    usuario_id: UUID,
    presentacion: str | None,
    ahora: datetime,
) -> Postulacion:
    """La mesa registra a quien se postula en el salón o se lo pidió a la administración."""
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    return await _crear_postulacion(uow, contexto, asamblea, usuario_id, presentacion, ahora)


async def retirar_postulacion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    postulacion_id: UUID,
    ahora: datetime,
) -> None:
    """El postulante (o la administración) retira la postulación antes de la elección."""
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    postulacion = next(
        (p for p in await uow.asambleas.postulaciones(asamblea.id) if p.id == postulacion_id),
        None,
    )
    if postulacion is None:
        raise NoEncontrado("POSTULACION_NO_ENCONTRADA", "La postulación no existe")
    if postulacion.usuario_id != contexto.usuario.id:
        _exigir_admin(contexto)
    await _exigir_postulaciones_abiertas(uow, asamblea)
    await uow.asambleas.retirar_postulacion(postulacion.id, ahora)
    await _auditar(uow, contexto, "POSTULACION_RETIRADA", "postulacion_consejo", postulacion.id)
    await _publicar(uow, asamblea)


async def preparar_eleccion(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    asamblea_id: UUID,
    puestos: int,
    ahora: datetime,
) -> Votacion:
    """Cierra las postulaciones y deja lista la elección para abrirla en la reunión.

    Cada postulante es una opción, con sus unidades para distinguir homónimos. Cada unidad
    marcará hasta ``puestos`` postulantes.
    """
    _exigir_admin(contexto)
    asamblea = await _asamblea(uow, contexto, asamblea_id, bloquear=True)
    await _exigir_postulaciones_abiertas(uow, asamblea)
    if not 1 <= puestos <= _MAX_PUESTOS:
        raise DatosInvalidos("PUESTOS_INVALIDOS", f"Se eligen de 1 a {_MAX_PUESTOS} consejeros")
    propietarios = await propietarios_activos(uow, contexto.conjunto_id)
    # Quien dejó de ser propietario después de postularse ya no es elegible.
    postulantes = [
        p for p in await uow.asambleas.postulaciones(asamblea.id) if p.usuario_id in propietarios
    ]
    if len(postulantes) < puestos:
        raise Conflicto(
            "POSTULANTES_INSUFICIENTES",
            f"Hay {len(postulantes)} postulantes para {puestos} puestos: "
            "registra más postulaciones o elige menos puestos",
        )
    if len(postulantes) > _MAX_CANDIDATOS:
        raise Conflicto(
            "DEMASIADOS_POSTULANTES", f"La elección admite hasta {_MAX_CANDIDATOS} postulantes"
        )

    def etiqueta(usuario_id: UUID, nombre: str) -> str:
        unidad = propietarios[usuario_id].unidad
        return f"{nombre} ({unidad})" if unidad else nombre

    votacion = await uow.asambleas.crear_votacion(
        NuevaVotacion(
            conjunto_id=contexto.conjunto_id,
            asamblea_id=asamblea.id,
            enunciado=(
                "Elección del consejo de administración "
                f"({puestos} {'puesto' if puestos == 1 else 'puestos'})"
            ),
            opciones=tuple(
                etiqueta(p.usuario_id, p.nombre_completo)[:_MAX_OPCION] for p in postulantes
            ),
            mayoria=MayoriaVotacion.SIMPLE,
            creada_por_id=contexto.usuario.id,
            creada_en=ahora,
            tipo=TipoVotacion.ELECCION_CONSEJO,
            puestos=puestos,
            candidatos=tuple(p.usuario_id for p in postulantes),
        )
    )
    await _auditar(
        uow,
        contexto,
        "ELECCION_CONSEJO_PREPARADA",
        "votacion_asamblea",
        votacion.id,
        {"puestos": puestos, "postulantes": len(postulantes)},
    )
    await _publicar(uow, asamblea)
    return votacion


# -- retención de los poderes escaneados -----------------------------------------------------


async def _depurar_asamblea(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, asamblea: AsambleaPorDepurar, ahora: datetime
) -> bool:
    archivos = await uow.asambleas.depurar_poderes(asamblea.conjunto_id, asamblea.id, ahora)
    if archivos is None:
        return False
    for llave in await uow.archivos.eliminar(asamblea.conjunto_id, archivos):
        # Si el almacén falla se revierte la asamblea completa y se reintenta en la próxima
        # ronda (borrar un objeto que ya no existe no es un error).
        await almacen.eliminar(llave)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="PODERES_DEPURADOS",
            entidad="asamblea",
            entidad_id=str(asamblea.id),
            usuario_id=None,
            conjunto_id=asamblea.conjunto_id,
            datos={"escaneosBorrados": len(archivos)},
        )
    )
    return True


async def depurar_poderes(uow: UnidadDeTrabajo, almacen: AlmacenArchivos, ahora: datetime) -> int:
    """Tarea periódica: vencidos los años de retención que guardó la asamblea desde su
    fecha, borra las copias escaneadas de los poderes (almacén y fila de ``archivos``) y el
    documento de los apoderados. Se conservan el poder (con el nombre del apoderado), la
    asistencia por poder y los votos: la constancia de que la unidad votó por poder.

    Cada asamblea va en su propio punto de guardado: si una falla, las demás conservan lo
    hecho y la fallida se reintenta en la próxima ejecución."""
    depuradas = 0
    for asamblea in await uow.asambleas.por_depurar(ahora):
        try:
            async with uow.punto_de_guardado():
                if not await _depurar_asamblea(uow, almacen, asamblea, ahora):
                    continue
        except Exception:
            _log.exception("No se pudieron depurar los poderes de la asamblea %s", asamblea.id)
            continue
        depuradas += 1
    return depuradas
