"""Cambio del consejo de administración propuesto por la administración (Ley 675, art. 53).

- La administración registra lo que eligió la asamblea: el acta, quiénes entran (propietarios
  activos), quiénes salen y hasta cuándo va el periodo.
- El primer consejo lo valida tuCasa contra el acta. Los cambios siguientes los aprueba el
  consejo vigente por mayoría de sus miembros; los que salen también votan.
- tuCasa puede resolver cualquier cambio pendiente si el consejo no responde.
- Al aprobarse, los que salen dejan el consejo (sus votos pendientes en solicitudes de
  configuración dejan de contarse) y los que entran quedan registrados con el acta.
- Cuando vence el periodo, la administración recibe un aviso para registrar el nuevo consejo.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from app.application import organos
from app.application.archivos import SOLO_PDF, guardar_archivo, url_de
from app.application.avisos import Avisos
from app.application.configuracion.motor import MotorConfiguracion
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.asambleas import resultado_eleccion
from app.domain.consejo import (
    CambioConsejo,
    EstadoCambioConsejo,
    NuevoCambioConsejo,
    RevisorCambioConsejo,
    VotoCambioConsejo,
    mayoria,
    resultado_votacion,
)
from app.domain.entidades import (
    Conjunto,
    ContextoConjunto,
    EventoAuditoria,
    MiembroConjunto,
    Usuario,
)
from app.domain.enums import (
    CategoriaDocumento,
    EstadoAsamblea,
    EstadoVotacion,
    Rol,
    TipoResidente,
)
from app.domain.puertos import AlmacenArchivos, ProveedorIdentidad, UnidadDeTrabajo

CorreosSuperAdmin = Callable[[], Awaitable[Sequence[str]]]

# Un periodo de consejo no pasa de cinco años (suele ser de uno o dos).
MAX_DIAS_PERIODO = 5 * 366
MAX_PERSONAS = 30
LARGO_MOTIVO = (3, 500)
HISTORIAL = 5
# Elecciones recientes que la administración puede usar para registrar el cambio.
ELECCIONES_RECIENTES = 3


@dataclass(frozen=True, slots=True)
class PersonaCambio:
    id: UUID
    """Usuario (entrantes) o membresía CONSEJO (salientes)."""
    nombre_completo: str
    unidad: str | None


@dataclass(frozen=True, slots=True)
class EleccionConsejo:
    """Resultado de la elección del consejo en una asamblea cerrada."""

    votacion_id: UUID
    asamblea_id: UUID
    asamblea_titulo: str
    fecha: datetime
    puestos: int
    # Usuarios elegidos, de más a menos votos.
    elegidos: tuple[PersonaCambio, ...]
    # Empatados en el último puesto que no caben todos: la asamblea desempató en el salón.
    empatados: tuple[PersonaCambio, ...]
    sin_quorum: bool


@dataclass(frozen=True, slots=True)
class DetalleCambio:
    cambio: CambioConsejo
    conjunto_nombre: str
    entrantes: tuple[PersonaCambio, ...]
    salientes: tuple[PersonaCambio, ...]
    consejeros_vigentes: int
    eleccion: EleccionConsejo | None = None

    @property
    def votos_necesarios(self) -> int:
        return mayoria(self.consejeros_vigentes)


@dataclass(frozen=True, slots=True)
class VistaConsejo:
    miembros: Sequence[MiembroConjunto]
    # Propietarios activos que no son consejeros (solo para la administración).
    candidatos: Sequence[PersonaCambio]
    periodo_hasta: date | None
    vencido: bool
    pendiente: DetalleCambio | None
    historial: Sequence[DetalleCambio]
    puede_votar: bool
    ya_voto: bool
    # Elecciones recientes en asamblea (solo para la administración).
    elecciones: Sequence[EleccionConsejo] = ()


# -- utilidades ------------------------------------------------------------------------------


async def _auditar(
    uow: UnidadDeTrabajo,
    actor_id: UUID | None,
    conjunto_id: UUID,
    accion: str,
    cambio_id: UUID,
    **datos: object,
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="cambio_consejo",
            entidad_id=str(cambio_id),
            usuario_id=actor_id,
            conjunto_id=conjunto_id,
            datos=dict(datos),
        )
    )


async def _conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto


async def _consejeros(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Sequence[MiembroConjunto]:
    return await uow.membresias.buscar(conjunto_id, rol=Rol.CONSEJO)


async def propietarios_activos(
    uow: UnidadDeTrabajo, conjunto_id: UUID
) -> dict[UUID, PersonaCambio]:
    """Propietarios activos por usuario, con todas sus unidades."""
    unidades: dict[UUID, list[str]] = {}
    nombres: dict[UUID, str] = {}
    for m in await uow.membresias.buscar(
        conjunto_id, rol=Rol.RESIDENT, tipo_residente=TipoResidente.PROPIETARIO
    ):
        nombres[m.usuario.id] = m.usuario.nombre_completo
        if m.unidad_etiqueta:
            unidades.setdefault(m.usuario.id, []).append(m.unidad_etiqueta)
    return {
        usuario_id: PersonaCambio(
            usuario_id, nombre, ", ".join(sorted(unidades.get(usuario_id, []))) or None
        )
        for usuario_id, nombre in nombres.items()
    }


async def _eleccion(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    votacion_id: UUID,
    propietarios: dict[UUID, PersonaCambio] | None = None,
) -> EleccionConsejo | None:
    """La elección cerrada de una asamblea cerrada, con sus elegidos."""
    asamblea_id = await uow.asambleas.asamblea_de_votacion(conjunto_id, votacion_id)
    if asamblea_id is None:
        return None
    asamblea = await uow.asambleas.por_id(conjunto_id, asamblea_id)
    votacion = await uow.asambleas.votacion(asamblea_id, votacion_id)
    if (
        asamblea is None
        or votacion is None
        or not votacion.es_eleccion
        or votacion.estado != EstadoVotacion.CERRADA
    ):
        return None
    if propietarios is None:
        propietarios = await propietarios_activos(uow, conjunto_id)
    resultado = resultado_eleccion(votacion)

    def persona(opcion: int) -> PersonaCambio:
        usuario_id = votacion.candidatos[opcion]
        return propietarios.get(usuario_id) or PersonaCambio(
            usuario_id, votacion.opciones[opcion], None
        )

    return EleccionConsejo(
        votacion_id=votacion.id,
        asamblea_id=asamblea.id,
        asamblea_titulo=asamblea.datos.titulo,
        fecha=asamblea.datos.fecha_hora,
        puestos=votacion.puestos or 0,
        elegidos=tuple(persona(i) for i in resultado.elegidos),
        empatados=tuple(persona(i) for i in resultado.empatados),
        sin_quorum=votacion.sin_quorum_al_cierre,
    )


async def _elecciones_recientes(
    uow: UnidadDeTrabajo, conjunto_id: UUID, propietarios: dict[UUID, PersonaCambio]
) -> list[EleccionConsejo]:
    asambleas = sorted(
        (
            a
            for a in await uow.asambleas.listar(conjunto_id)
            if a.elige_consejo and a.estado == EstadoAsamblea.CERRADA
        ),
        key=lambda a: a.datos.fecha_hora,
        reverse=True,
    )
    elecciones: list[EleccionConsejo] = []
    for asamblea in asambleas:
        for votacion in await uow.asambleas.votaciones(asamblea.id):
            if votacion.es_eleccion:
                eleccion = await _eleccion(uow, conjunto_id, votacion.id, propietarios)
                if eleccion is not None:
                    elecciones.append(eleccion)
        if len(elecciones) >= ELECCIONES_RECIENTES:
            break
    return elecciones[:ELECCIONES_RECIENTES]


async def _detalle(
    uow: UnidadDeTrabajo, cambio: CambioConsejo, conjunto: Conjunto | None = None
) -> DetalleCambio:
    conjunto = conjunto or await _conjunto(uow, cambio.conjunto_id)
    propietarios = await propietarios_activos(uow, cambio.conjunto_id)
    entrantes = []
    for usuario_id in cambio.entrantes:
        persona = propietarios.get(usuario_id)
        if persona is None:
            usuario = await uow.usuarios.por_id(usuario_id)
            persona = PersonaCambio(
                usuario_id, usuario.nombre_completo if usuario else "Persona retirada", None
            )
        entrantes.append(persona)
    salientes = []
    for membresia_id in cambio.salientes:
        miembro = await uow.membresias.miembro(cambio.conjunto_id, membresia_id)
        nombre = miembro.usuario.nombre_completo if miembro else "Consejero retirado"
        unidad = propietarios.get(miembro.usuario.id) if miembro else None
        salientes.append(PersonaCambio(membresia_id, nombre, unidad.unidad if unidad else None))
    return DetalleCambio(
        cambio=cambio,
        conjunto_nombre=conjunto.nombre,
        entrantes=tuple(entrantes),
        salientes=tuple(salientes),
        consejeros_vigentes=len(await _consejeros(uow, cambio.conjunto_id)),
        eleccion=await _eleccion(uow, cambio.conjunto_id, cambio.eleccion_id, propietarios)
        if cambio.eleccion_id
        else None,
    )


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Solo la administración registra los cambios del consejo"
        )


def _nombres(personas: Sequence[PersonaCambio]) -> list[str]:
    return [p.nombre_completo for p in personas]


# -- consulta --------------------------------------------------------------------------------


async def consultar(uow: UnidadDeTrabajo, contexto: ContextoConjunto, hoy: date) -> VistaConsejo:
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Solo la administración y el consejo ven esta sección"
        )
    conjunto = await _conjunto(uow, contexto.conjunto_id)
    miembros = await _consejeros(uow, contexto.conjunto_id)
    candidatos: Sequence[PersonaCambio] = []
    elecciones: Sequence[EleccionConsejo] = []
    if contexto.tiene_rol(Rol.ADMIN):
        en_consejo = {m.usuario.id for m in miembros}
        propietarios = await propietarios_activos(uow, contexto.conjunto_id)
        candidatos = sorted(
            (p for p in propietarios.values() if p.id not in en_consejo),
            key=lambda p: p.nombre_completo.lower(),
        )
        elecciones = await _elecciones_recientes(uow, contexto.conjunto_id, propietarios)
    ultimo = await uow.cambios_consejo.ultimo_aprobado(contexto.conjunto_id)
    pendiente = await uow.cambios_consejo.pendiente(contexto.conjunto_id)
    recientes = await uow.cambios_consejo.de_conjunto(contexto.conjunto_id, HISTORIAL + 1)
    es_consejero = any(m.usuario.id == contexto.usuario.id for m in miembros)
    return VistaConsejo(
        miembros=miembros,
        candidatos=candidatos,
        periodo_hasta=ultimo.periodo_hasta if ultimo else None,
        vencido=ultimo is not None and ultimo.periodo_hasta < hoy,
        pendiente=await _detalle(uow, pendiente, conjunto) if pendiente else None,
        historial=[
            await _detalle(uow, c, conjunto)
            for c in recientes
            if c.estado != EstadoCambioConsejo.PENDIENTE
        ][:HISTORIAL],
        puede_votar=pendiente is not None
        and pendiente.revisa == RevisorCambioConsejo.CONSEJO
        and es_consejero,
        ya_voto=pendiente is not None
        and any(v.usuario_id == contexto.usuario.id for v in pendiente.votos),
        elecciones=elecciones,
    )


async def url_acta(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID, cambio_id: UUID
) -> str:
    cambio = await uow.cambios_consejo.por_id(cambio_id)
    if cambio is None or cambio.conjunto_id != conjunto_id:
        raise NoEncontrado("CAMBIO_NO_ENCONTRADO", "El cambio de consejo no existe")
    acta = await uow.documentos.por_id(conjunto_id, cambio.acta_documento_id)
    return await url_de(almacen, acta.archivo if acta else None)


async def url_acta_conjunto(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, cambio_id: UUID
) -> str:
    if not contexto.tiene_rol(Rol.ADMIN, Rol.CONSEJO):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo la administración y el consejo ven el acta")
    return await url_acta(uow, almacen, contexto.conjunto_id, cambio_id)


async def url_acta_plataforma(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, cambio_id: UUID
) -> str:
    cambio = await uow.cambios_consejo.por_id(cambio_id)
    if cambio is None:
        raise NoEncontrado("CAMBIO_NO_ENCONTRADO", "El cambio de consejo no existe")
    return await url_acta(uow, almacen, cambio.conjunto_id, cambio_id)


async def pendientes_plataforma(uow: UnidadDeTrabajo) -> Sequence[DetalleCambio]:
    return [await _detalle(uow, c) for c in await uow.cambios_consejo.pendientes()]


# -- proponer y cancelar ---------------------------------------------------------------------


def _validar_fechas(fecha_asamblea: date, periodo_hasta: date, hoy: date) -> None:
    if fecha_asamblea > hoy:
        raise DatosInvalidos("FECHA_ASAMBLEA_FUTURA", "La asamblea ya debe haberse celebrado")
    if periodo_hasta <= hoy:
        raise DatosInvalidos(
            "PERIODO_VENCIDO", "El periodo del consejo debe terminar después de hoy"
        )
    if (periodo_hasta - fecha_asamblea).days > MAX_DIAS_PERIODO:
        raise DatosInvalidos("PERIODO_LARGO", "El periodo del consejo no puede pasar de 5 años")


async def proponer(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    avisos: Avisos,
    correos_super_admin: CorreosSuperAdmin,
    contexto: ContextoConjunto,
    acta: tuple[str, bytes],
    fecha_asamblea: date,
    periodo_hasta: date,
    entrantes: Sequence[UUID],
    salientes: Sequence[UUID],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
    eleccion_id: UUID | None = None,
) -> DetalleCambio:
    """La administración registra el consejo que eligió la asamblea, con el acta.

    Con ``eleccion_id`` cita la elección hecha en tuCasa: el consejo saliente (o tuCasa) ve
    su resultado al aprobar el cambio.
    """
    _exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    _validar_fechas(fecha_asamblea, periodo_hasta, hoy)
    if eleccion_id is not None and await _eleccion(uow, conjunto_id, eleccion_id) is None:
        raise NoEncontrado(
            "ELECCION_NO_ENCONTRADA", "La elección no existe o todavía no se ha cerrado"
        )
    entran = tuple(dict.fromkeys(entrantes))
    salen = tuple(dict.fromkeys(salientes))
    if not entran and not salen:
        raise DatosInvalidos("CAMBIO_VACIO", "Indica quiénes entran o salen del consejo")
    if len(entran) + len(salen) > MAX_PERSONAS:
        raise DatosInvalidos("CAMBIO_GRANDE", f"Un cambio admite hasta {MAX_PERSONAS} personas")
    if await uow.cambios_consejo.pendiente(conjunto_id) is not None:
        raise Conflicto(
            "CAMBIO_PENDIENTE",
            "Ya hay un cambio de consejo por aprobar: espera su resultado o cancélalo",
        )
    consejeros = await _consejeros(uow, conjunto_id)
    membresias_consejo = {m.membresia.id for m in consejeros}
    usuarios_consejo = {m.usuario.id for m in consejeros}
    propietarios = await propietarios_activos(uow, conjunto_id)
    for usuario_id in entran:
        if usuario_id not in propietarios:
            raise Conflicto(
                "NO_ES_PROPIETARIO", "Solo un propietario activo del conjunto puede ser consejero"
            )
        if usuario_id in usuarios_consejo:
            raise Conflicto(
                "YA_ES_CONSEJERO",
                f"{propietarios[usuario_id].nombre_completo} ya hace parte del consejo",
            )
    for membresia_id in salen:
        if membresia_id not in membresias_consejo:
            raise NoEncontrado("CONSEJERO_NO_ENCONTRADO", "Quien sale no está en el consejo")
    if len(consejeros) - len(salen) + len(entran) < 1:
        raise Conflicto("CONSEJO_VACIO", "El conjunto no puede quedar sin consejo")

    nombre, contenido = acta
    archivo = await guardar_archivo(
        uow,
        almacen,
        conjunto_id,
        contexto.usuario.id,
        "actas",
        nombre,
        contenido,
        SOLO_PDF,
        max_bytes,
    )
    documento = await uow.documentos.crear(
        conjunto_id,
        f"Acta de elección del consejo ({fecha_asamblea.strftime('%d/%m/%Y')})",
        CategoriaDocumento.ACTA_ASAMBLEA,
        archivo.id,
        True,
        contexto.usuario.id,
    )
    revisa = RevisorCambioConsejo.CONSEJO if consejeros else RevisorCambioConsejo.PLATAFORMA
    cambio = await uow.cambios_consejo.crear(
        NuevoCambioConsejo(
            conjunto_id=conjunto_id,
            acta_documento_id=documento.id,
            fecha_asamblea=fecha_asamblea,
            periodo_hasta=periodo_hasta,
            entrantes=entran,
            salientes=salen,
            revisa=revisa,
            propuesto_por_id=contexto.usuario.id,
            propuesto_en=ahora,
            eleccion_id=eleccion_id,
        )
    )
    await _auditar(
        uow,
        contexto.usuario.id,
        conjunto_id,
        "PROPONER_CAMBIO_CONSEJO",
        cambio.id,
        entrantes=[str(u) for u in entran],
        salientes=[str(m) for m in salen],
        revisa=str(revisa),
    )
    conjunto = await _conjunto(uow, conjunto_id)
    detalle = await _detalle(uow, cambio, conjunto)
    destinatarios = (
        [m.usuario.email for m in consejeros]
        if revisa == RevisorCambioConsejo.CONSEJO
        else list(await correos_super_admin())
    )
    await avisos.cambio_consejo_propuesto(
        uow,
        conjunto,
        destinatarios,
        revisa == RevisorCambioConsejo.CONSEJO,
        fecha_asamblea,
        _nombres(detalle.entrantes),
        _nombres(detalle.salientes),
        detalle.votos_necesarios,
    )
    return detalle


async def cancelar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, cambio_id: UUID, ahora: datetime
) -> None:
    _exigir_admin(contexto)
    cambio = await uow.cambios_consejo.por_id(cambio_id, bloquear=True)
    if cambio is None or cambio.conjunto_id != contexto.conjunto_id:
        raise NoEncontrado("CAMBIO_NO_ENCONTRADO", "El cambio de consejo no existe")
    if cambio.estado != EstadoCambioConsejo.PENDIENTE:
        raise Conflicto("CAMBIO_RESUELTO", "El cambio de consejo ya se resolvió")
    await uow.cambios_consejo.resolver(
        cambio.id, EstadoCambioConsejo.CANCELADO, contexto.usuario.id, ahora
    )
    await _auditar(
        uow, contexto.usuario.id, contexto.conjunto_id, "CANCELAR_CAMBIO_CONSEJO", cambio.id
    )


# -- resolver --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Servicios:
    identidad: ProveedorIdentidad
    motor: MotorConfiguracion
    avisos: Avisos


async def _aplicar(
    uow: UnidadDeTrabajo,
    servicios: Servicios,
    actor: Usuario,
    cambio: CambioConsejo,
    hoy: date,
    ahora: datetime,
) -> None:
    """Salen los que salen y entran los que entran, con el acta del cambio."""
    propietarios = await propietarios_activos(uow, cambio.conjunto_id)
    for usuario_id in cambio.entrantes:
        if usuario_id not in propietarios:
            raise Conflicto(
                "NO_ES_PROPIETARIO",
                "Alguien que entra ya no es propietario del conjunto: la administración debe "
                "cancelar este cambio y registrarlo de nuevo",
            )
    for membresia_id in cambio.salientes:
        await organos.retirar(
            uow,
            servicios.identidad,
            servicios.motor,
            actor,
            cambio.conjunto_id,
            membresia_id,
            hoy,
            ahora,
        )
    for usuario_id in cambio.entrantes:
        if not await uow.membresias.existe_activa(usuario_id, cambio.conjunto_id, Rol.CONSEJO):
            await organos.registrar_consejero(
                uow, actor, cambio.conjunto_id, usuario_id, cambio.acta_documento_id
            )


async def _cerrar(
    uow: UnidadDeTrabajo,
    servicios: Servicios,
    actor: Usuario,
    cambio: CambioConsejo,
    estado: EstadoCambioConsejo,
    motivo: str | None,
    hoy: date,
    ahora: datetime,
) -> None:
    detalle = await _detalle(uow, cambio)
    # Los avisos van también a quienes salen, aunque al aprobarse dejen el consejo.
    destinatarios = [
        m.usuario.email
        for m in (
            *await uow.membresias.buscar(cambio.conjunto_id, rol=Rol.ADMIN),
            *await _consejeros(uow, cambio.conjunto_id),
        )
    ]
    for membresia_id in cambio.salientes:
        miembro = await uow.membresias.miembro(cambio.conjunto_id, membresia_id)
        if miembro is not None:
            destinatarios.append(miembro.usuario.email)
    if estado == EstadoCambioConsejo.APROBADO:
        await _aplicar(uow, servicios, actor, cambio, hoy, ahora)
        for usuario_id in cambio.entrantes:
            usuario = await uow.usuarios.por_id(usuario_id)
            if usuario is not None:
                destinatarios.append(usuario.email)
    await uow.cambios_consejo.resolver(cambio.id, estado, actor.id, ahora, motivo)
    await _auditar(
        uow,
        actor.id,
        cambio.conjunto_id,
        "APROBAR_CAMBIO_CONSEJO"
        if estado == EstadoCambioConsejo.APROBADO
        else "RECHAZAR_CAMBIO_CONSEJO",
        cambio.id,
        motivo=motivo,
    )
    conjunto = await _conjunto(uow, cambio.conjunto_id)
    await servicios.avisos.cambio_consejo_resuelto(
        uow,
        conjunto,
        destinatarios,
        estado == EstadoCambioConsejo.APROBADO,
        _nombres(detalle.entrantes),
        _nombres(detalle.salientes),
        cambio.periodo_hasta,
        motivo,
    )


def _motivo(texto: str | None, obligatorio: bool) -> str | None:
    limpio = " ".join((texto or "").split()) or None
    if limpio is None:
        if obligatorio:
            raise DatosInvalidos("MOTIVO_REQUERIDO", "Explica por qué se rechaza el cambio")
        return None
    if not LARGO_MOTIVO[0] <= len(limpio) <= LARGO_MOTIVO[1]:
        raise DatosInvalidos(
            "MOTIVO_INVALIDO",
            f"El motivo debe tener entre {LARGO_MOTIVO[0]} y {LARGO_MOTIVO[1]} letras",
        )
    return limpio


async def votar(
    uow: UnidadDeTrabajo,
    servicios: Servicios,
    contexto: ContextoConjunto,
    cambio_id: UUID,
    voto: VotoCambioConsejo,
    comentario: str | None,
    hoy: date,
    ahora: datetime,
) -> EstadoCambioConsejo:
    """Un consejero vigente vota; con la mayoría del consejo, el cambio se aplica o se rechaza."""
    cambio = await uow.cambios_consejo.por_id(cambio_id, bloquear=True)
    if cambio is None or cambio.conjunto_id != contexto.conjunto_id:
        raise NoEncontrado("CAMBIO_NO_ENCONTRADO", "El cambio de consejo no existe")
    if cambio.estado != EstadoCambioConsejo.PENDIENTE:
        raise Conflicto("CAMBIO_RESUELTO", "El cambio de consejo ya se resolvió")
    if cambio.revisa != RevisorCambioConsejo.CONSEJO:
        raise Conflicto("LO_REVISA_TUCASA", "Este cambio lo revisa tuCasa")
    consejeros = await _consejeros(uow, contexto.conjunto_id)
    if not any(m.usuario.id == contexto.usuario.id for m in consejeros):
        raise AccesoDenegado("NO_ES_CONSEJERO", "Solo el consejo vigente vota este cambio")
    if any(v.usuario_id == contexto.usuario.id for v in cambio.votos):
        raise Conflicto("YA_VOTO", "Ya votaste este cambio")
    nota = _motivo(comentario, voto == VotoCambioConsejo.RECHAZADO)
    await uow.cambios_consejo.votar(cambio.id, contexto.usuario.id, voto, nota, ahora)
    await _auditar(
        uow,
        contexto.usuario.id,
        contexto.conjunto_id,
        "VOTAR_CAMBIO_CONSEJO",
        cambio.id,
        voto=str(voto),
    )
    votos = [*(v.voto for v in cambio.votos), voto]
    resultado = resultado_votacion(
        len(consejeros),
        votos.count(VotoCambioConsejo.APROBADO),
        votos.count(VotoCambioConsejo.RECHAZADO),
    )
    if resultado != EstadoCambioConsejo.PENDIENTE:
        motivos = [v.comentario for v in cambio.votos if v.comentario]
        if nota:
            motivos.append(nota)
        motivo = (
            None
            if resultado == EstadoCambioConsejo.APROBADO
            else ("El consejo lo rechazó: " + " / ".join(motivos))[: LARGO_MOTIVO[1]]
        )
        await _cerrar(uow, servicios, contexto.usuario, cambio, resultado, motivo, hoy, ahora)
    return resultado


async def resolver_plataforma(
    uow: UnidadDeTrabajo,
    servicios: Servicios,
    super_admin: Usuario,
    cambio_id: UUID,
    aprobar: bool,
    motivo: str | None,
    hoy: date,
    ahora: datetime,
) -> None:
    """tuCasa valida el primer consejo, o resuelve un cambio que el consejo no respondió."""
    cambio = await uow.cambios_consejo.por_id(cambio_id, bloquear=True)
    if cambio is None:
        raise NoEncontrado("CAMBIO_NO_ENCONTRADO", "El cambio de consejo no existe")
    if cambio.estado != EstadoCambioConsejo.PENDIENTE:
        raise Conflicto("CAMBIO_RESUELTO", "El cambio de consejo ya se resolvió")
    nota = _motivo(motivo, not aprobar)
    await _cerrar(
        uow,
        servicios,
        super_admin,
        cambio,
        EstadoCambioConsejo.APROBADO if aprobar else EstadoCambioConsejo.RECHAZADO,
        nota,
        hoy,
        ahora,
    )


# -- tarea diaria ----------------------------------------------------------------------------


async def avisar_periodos_vencidos(
    uow: UnidadDeTrabajo, avisos: Avisos, hoy: date, ahora: datetime
) -> int:
    """Avisa una vez a la administración cuando vence el periodo del consejo."""
    enviados = 0
    for cambio in await uow.cambios_consejo.periodos_vencidos(hoy):
        conjunto = await uow.conjuntos.por_id(cambio.conjunto_id)
        if conjunto is None or not conjunto.activo:
            continue
        administradores = await uow.membresias.buscar(conjunto.id, rol=Rol.ADMIN)
        await avisos.periodo_consejo_vencido(
            uow, conjunto, [m.usuario.email for m in administradores], cambio.periodo_hasta
        )
        await uow.cambios_consejo.marcar_vencimiento_avisado(cambio.id, ahora)
        enviados += 1
    return enviados
