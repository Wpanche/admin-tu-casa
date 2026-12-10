"""Hallazgos de auditoría (sección 6.12).

El auditor del mes y el revisor fiscal registran hallazgos con referencias a lo revisado
(pagos, egresos, movimientos, cobros, turnos de caja, cuentas de cobro). La administración
debe responder dentro del plazo configurado; quien registró el hallazgo (o el auditor o
revisor vigente) decide publicarlo a los propietarios y cerrarlo. Quien lo registró conserva
acceso a sus hallazgos aunque termine su turno. Los propietarios solo ven los publicados;
arrendatarios y familiares no los ven.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.auditores import turno_activo
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    EstadoHallazgo,
    Rol,
    SeveridadHallazgo,
    TipoEvidencia,
    TipoResidente,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo
from app.domain.texto_enriquecido import texto_enriquecido
from app.domain.transparencia import Evidencia, Hallazgo, NuevoHallazgo, RespuestaHallazgo

ROLES_AUTORES = (Rol.AUDITOR, Rol.REVISOR_FISCAL)
ROLES_LECTURA_TOTAL = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
_MAX_TITULO = 150
_MAX_TEXTO = 5000
_MAX_EVIDENCIAS = 50


@dataclass(frozen=True, slots=True)
class DetalleHallazgo:
    hallazgo: Hallazgo
    respuestas: Sequence[RespuestaHallazgo]
    vencido: bool
    puedo_responder: bool
    puedo_gestionar: bool


def _texto(valor: str, campo: str, maximo: int) -> str:
    limpio = valor.strip()
    if not limpio:
        raise DatosInvalidos("DATO_REQUERIDO", f"{campo} es obligatorio")
    if len(limpio) > maximo:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"{campo} admite máximo {maximo} caracteres")
    return limpio


def _es_propietario(contexto: ContextoConjunto) -> bool:
    return any(
        m.rol == Rol.RESIDENT and m.tipo_residente == TipoResidente.PROPIETARIO
        for m in contexto.membresias
    )


def _puede_gestionar(contexto: ContextoConjunto, hallazgo: Hallazgo) -> bool:
    return hallazgo.autor_id == contexto.usuario.id or contexto.tiene_rol(*ROLES_AUTORES)


def _rol_que_responde(contexto: ContextoConjunto, hallazgo: Hallazgo) -> Rol:
    """Rol con que queda la respuesta: el vigente de quien responde. El autor que ya no tiene
    rol de control (terminó su turno) responde con el rol con que registró el hallazgo."""
    for rol in (Rol.ADMIN, Rol.REVISOR_FISCAL, Rol.AUDITOR):
        if contexto.tiene_rol(rol):
            return rol
    return hallazgo.rol_autor


async def _usuarios(uow: UnidadDeTrabajo, conjunto_id: UUID, *roles: Rol) -> list[Usuario]:
    usuarios: list[Usuario] = []
    for rol in roles:
        usuarios.extend(m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=rol))
    return usuarios


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    hallazgo: Hallazgo,
    usuarios: Sequence[Usuario],
    titulo: str,
    cuerpo: str,
) -> None:
    await notificaciones.notificar(
        uow,
        hallazgo.conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="HALLAZGO",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=f"/control/hallazgos/{hallazgo.id}",
            etiqueta=f"hallazgo-{hallazgo.id}",
        ),
    )


async def _auditar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, accion: str, hallazgo_id: UUID
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="hallazgo",
            entidad_id=str(hallazgo_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={},
        )
    )


async def _existe_evidencia(uow: UnidadDeTrabajo, conjunto_id: UUID, e: Evidencia) -> bool:
    encontrado: object
    match e.tipo:
        case TipoEvidencia.PAGO_CUOTA:
            encontrado = await uow.pagos_cuota.por_id(conjunto_id, e.id)
        case TipoEvidencia.EGRESO:
            encontrado = await uow.egresos.por_id(conjunto_id, e.id)
        case TipoEvidencia.MOVIMIENTO_BANCARIO:
            encontrado = await uow.extractos.por_id(conjunto_id, e.id)
        case TipoEvidencia.COBRO_PARQUEADERO:
            encontrado = await uow.cobros.por_id(conjunto_id, e.id)
        case TipoEvidencia.TURNO_CAJA:
            encontrado = await uow.turnos_caja.por_id(conjunto_id, e.id)
        case TipoEvidencia.CUENTA_COBRO:
            encontrado = await uow.cuentas_cobro.por_id(conjunto_id, e.id)
        case TipoEvidencia.SOLICITUD_CONFIGURACION:
            encontrado = await uow.solicitudes.por_id(conjunto_id, e.id)
        case TipoEvidencia.RADICADO:
            encontrado = await uow.radicacion.por_id(conjunto_id, e.id)
        case TipoEvidencia.CONTRATO:
            encontrado = await uow.contratos.por_id(conjunto_id, e.id)
        case TipoEvidencia.ASAMBLEA:
            encontrado = await uow.asambleas.por_id(conjunto_id, e.id)
    return encontrado is not None


async def crear(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    titulo: str,
    descripcion: str,
    severidad: SeveridadHallazgo,
    evidencias: Sequence[Evidencia],
    hoy: date,
    ahora: datetime,
) -> Hallazgo:
    if not contexto.tiene_rol(*ROLES_AUTORES):
        raise AccesoDenegado(
            "SOLO_CONTROL", "Solo el auditor del mes o el revisor fiscal registran hallazgos"
        )
    rol = Rol.AUDITOR if contexto.tiene_rol(Rol.AUDITOR) else Rol.REVISOR_FISCAL
    return await registrar(
        uow, notificaciones, contexto, rol, titulo, descripcion, severidad, evidencias, hoy, ahora
    )


async def registrar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    rol_autor: Rol,
    titulo: str,
    descripcion: str,
    severidad: SeveridadHallazgo,
    evidencias: Sequence[Evidencia],
    hoy: date,
    ahora: datetime,
) -> Hallazgo:
    """Registra el hallazgo con el rol que ya validó quien llama (auditor, revisor fiscal o,
    al convertir una señal de riesgo, el consejo)."""
    conjunto_id = contexto.conjunto_id
    if len(evidencias) > _MAX_EVIDENCIAS:
        raise DatosInvalidos("DEMASIADAS_EVIDENCIAS", f"Máximo {_MAX_EVIDENCIAS} evidencias")
    unicas = tuple(dict.fromkeys(evidencias))
    for evidencia in unicas:
        if not await _existe_evidencia(uow, conjunto_id, evidencia):
            raise DatosInvalidos(
                "EVIDENCIA_INVALIDA", f"No existe el registro {evidencia.tipo} {evidencia.id}"
            )
    turno = (
        turno_activo(await uow.auditores.turnos(conjunto_id, auditor_id=contexto.usuario.id), hoy)
        if rol_autor == Rol.AUDITOR
        else None
    )
    configuracion = await uow.auditores.configuracion(conjunto_id)
    hallazgo = await uow.hallazgos.crear(
        NuevoHallazgo(
            conjunto_id=conjunto_id,
            autor_id=contexto.usuario.id,
            rol_autor=rol_autor,
            turno_id=turno.id if turno else None,
            titulo=_texto(titulo, "El título", _MAX_TITULO),
            descripcion=texto_enriquecido(
                descripcion, "TEXTO_INVALIDO", "La descripción", _MAX_TEXTO
            ),
            evidencias=unicas,
            severidad=severidad,
            fecha_limite_respuesta=hoy + timedelta(days=configuracion.dias_respuesta_hallazgo),
            creado_en=ahora,
        )
    )
    await _auditar(uow, contexto, "HALLAZGO_REGISTRADO", hallazgo.id)
    await _avisar(
        uow,
        notificaciones,
        hallazgo,
        await _usuarios(uow, conjunto_id, Rol.ADMIN, Rol.CONSEJO),
        f"Hallazgo de auditoría H-{hallazgo.numero}",
        f"{hallazgo.titulo}. Respuesta de la administración hasta el "
        f"{hallazgo.fecha_limite_respuesta:%d/%m/%Y}.",
    )
    return hallazgo


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    desde: date | None,
    hasta: date | None,
) -> Sequence[Hallazgo]:
    conjunto_id = contexto.conjunto_id
    if contexto.tiene_rol(*ROLES_LECTURA_TOTAL):
        return await uow.hallazgos.listar(conjunto_id, desde=desde, hasta=hasta)
    propios = await uow.hallazgos.listar(
        conjunto_id, autor_id=contexto.usuario.id, desde=desde, hasta=hasta
    )
    if not _es_propietario(contexto):
        if propios:
            return propios
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes acceso a los hallazgos")
    publicados = await uow.hallazgos.listar(
        conjunto_id, solo_publicados=True, desde=desde, hasta=hasta
    )
    vistos = {h.id for h in publicados}
    return sorted(
        [*publicados, *(h for h in propios if h.id not in vistos)],
        key=lambda h: h.numero,
        reverse=True,
    )


async def _hallazgo_visible(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hallazgo_id: UUID, bloquear: bool = False
) -> Hallazgo:
    hallazgo = await uow.hallazgos.por_id(contexto.conjunto_id, hallazgo_id, bloquear=bloquear)
    if hallazgo is None:
        raise NoEncontrado("HALLAZGO_NO_ENCONTRADO", "El hallazgo no existe")
    visible = (
        contexto.tiene_rol(*ROLES_LECTURA_TOTAL)
        or hallazgo.autor_id == contexto.usuario.id
        or (hallazgo.publicado and _es_propietario(contexto))
    )
    if not visible:
        raise NoEncontrado("HALLAZGO_NO_ENCONTRADO", "El hallazgo no existe")
    return hallazgo


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hallazgo_id: UUID, hoy: date
) -> DetalleHallazgo:
    hallazgo = await _hallazgo_visible(uow, contexto, hallazgo_id)
    abierto = hallazgo.estado != EstadoHallazgo.CERRADO
    participa = contexto.tiene_rol(Rol.ADMIN) or _puede_gestionar(contexto, hallazgo)
    return DetalleHallazgo(
        hallazgo=hallazgo,
        respuestas=await uow.hallazgos.respuestas(hallazgo.id),
        vencido=hallazgo.vencido(hoy),
        puedo_responder=abierto and participa,
        puedo_gestionar=abierto and _puede_gestionar(contexto, hallazgo),
    )


async def responder(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    hallazgo_id: UUID,
    mensaje: str,
    adjunto: tuple[str, bytes] | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> DetalleHallazgo:
    """La administración responde (el hallazgo pasa a RESPONDIDO); quien lo registró, el
    auditor o el revisor pueden replicar sin cambiar su estado."""
    hallazgo = await _hallazgo_visible(uow, contexto, hallazgo_id, bloquear=True)
    es_admin = contexto.tiene_rol(Rol.ADMIN)
    if not es_admin and not _puede_gestionar(contexto, hallazgo):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No puedes responder este hallazgo")
    if hallazgo.estado == EstadoHallazgo.CERRADO:
        raise Conflicto("HALLAZGO_CERRADO", "El hallazgo está cerrado")
    adjunto_id = None
    if adjunto is not None:
        nombre, contenido = adjunto
        archivo = await guardar_archivo(
            uow, almacen, contexto.conjunto_id, contexto.usuario.id, "hallazgos", nombre,
            contenido, PDF_O_IMAGEN, max_bytes,
            limpiador=limpiador,
        )  # fmt: skip
        adjunto_id = archivo.id
    rol = _rol_que_responde(contexto, hallazgo)
    estado = EstadoHallazgo.RESPONDIDO if es_admin else hallazgo.estado
    await uow.hallazgos.responder(
        contexto.conjunto_id,
        hallazgo.id,
        contexto.usuario.id,
        rol,
        texto_enriquecido(mensaje, "TEXTO_INVALIDO", "La respuesta", _MAX_TEXTO),
        adjunto_id,
        ahora,
        estado,
    )
    await _auditar(uow, contexto, "HALLAZGO_RESPONDIDO", hallazgo.id)
    destinatarios = (
        [u for u in [await uow.usuarios.por_id(hallazgo.autor_id)] if u is not None]
        if es_admin
        else await _usuarios(uow, contexto.conjunto_id, Rol.ADMIN)
    )
    await _avisar(
        uow,
        notificaciones,
        hallazgo,
        destinatarios,
        f"Respuesta al hallazgo H-{hallazgo.numero}",
        hallazgo.titulo,
    )
    return await detalle(uow, contexto, hallazgo.id, hoy)


async def _gestionable(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, hallazgo_id: UUID
) -> Hallazgo:
    hallazgo = await _hallazgo_visible(uow, contexto, hallazgo_id, bloquear=True)
    if not _puede_gestionar(contexto, hallazgo):
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Solo quien registró el hallazgo, el auditor o el revisor"
        )
    if hallazgo.estado == EstadoHallazgo.CERRADO:
        raise Conflicto("HALLAZGO_CERRADO", "El hallazgo está cerrado")
    return hallazgo


async def publicar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    hallazgo_id: UUID,
    hoy: date,
    ahora: datetime,
) -> DetalleHallazgo:
    hallazgo = await _gestionable(uow, contexto, hallazgo_id)
    if hallazgo.publicado:
        raise Conflicto("YA_PUBLICADO", "El hallazgo ya está publicado")
    await uow.hallazgos.publicar(contexto.conjunto_id, hallazgo.id, ahora)
    await _auditar(uow, contexto, "HALLAZGO_PUBLICADO", hallazgo.id)
    return await detalle(uow, contexto, hallazgo.id, hoy)


async def cerrar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    hallazgo_id: UUID,
    hoy: date,
    ahora: datetime,
) -> DetalleHallazgo:
    hallazgo = await _gestionable(uow, contexto, hallazgo_id)
    await uow.hallazgos.cerrar(contexto.conjunto_id, hallazgo.id, ahora)
    await _auditar(uow, contexto, "HALLAZGO_CERRADO", hallazgo.id)
    return await detalle(uow, contexto, hallazgo.id, hoy)


async def url_adjunto(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    hallazgo_id: UUID,
    respuesta_id: UUID,
) -> str:
    hallazgo = await _hallazgo_visible(uow, contexto, hallazgo_id)
    respuesta = next(
        (r for r in await uow.hallazgos.respuestas(hallazgo.id) if r.id == respuesta_id), None
    )
    if respuesta is None or respuesta.adjunto_archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "La respuesta no tiene adjunto")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, respuesta.adjunto_archivo_id)
    )
