"""Registro de proveedores y licitaciones (README, 6.29).

- El proveedor se registra desde la página pública del conjunto; la administración aprueba
  (crea o reactiva el proveedor) o rechaza con motivo, y se le avisa por correo.
- La administración crea la licitación, la abre con una fecha de cierre e invita a proveedores
  registrados. Cada invitado recibe un enlace sin cuenta para enviar o reemplazar su propuesta.
- Las propuestas son selladas: antes del cierre solo se sabe cuántas llegaron.
- Al adjudicar, elegir una que no es la de menor valor exige motivo; desde el umbral con menos
  propuestas que el mínimo, la justificación la vota el consejo con la regla de los egresos.
- El resultado (a quién, por cuánto y cuántas propuestas hubo) queda en la página pública.
"""

import hashlib
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from email_validator import EmailNotValidError, validate_email

from app.application.archivos import PDF, guardar_archivo, url_de
from app.application.avisos import Avisos, pesos
from app.application.notificaciones import ServicioNotificaciones
from app.application.vitrina import conjunto_publicado
from app.core.errores import (
    AccesoDenegado,
    Conflicto,
    DatosInvalidos,
    DemasiadosIntentos,
    NoEncontrado,
)
from app.domain.comunidad import DatosProveedor
from app.domain.entidades import Conjunto, ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import DecisionVoto, ReglaAprobacion, Rol
from app.domain.licitaciones import (
    LARGO_JUSTIFICACION,
    LARGO_MOTIVO,
    LARGO_MOTIVO_RECHAZO,
    MAX_DIAS_ABIERTA,
    MAX_REGISTROS_PENDIENTES,
    MAX_VERSIONES_PROPUESTA,
    Adjudicacion,
    DatosLicitacion,
    DatosPropuesta,
    DatosRegistro,
    EstadoLicitacion,
    EstadoRegistro,
    Invitacion,
    Licitacion,
    Propuesta,
    RegistroProveedor,
    VotoLicitacion,
    largo,
    requisitos_adjudicacion,
    validar_licitacion,
    validar_propuesta,
    validar_registro,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, UnidadDeTrabajo
from app.domain.puertos_licitaciones import NuevaInvitacion
from app.domain.radicacion import mismo_nit, nit_base
from app.domain.transparencia import Escrutinio, escrutar, regla_para

_LECTORES = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
_MAX_COMENTARIO = 1000
_MAX_CONTACTO = 300


@dataclass(frozen=True, slots=True)
class ArchivoRecibido:
    nombre: str
    contenido: bytes


@dataclass(frozen=True, slots=True)
class ResumenLicitacion:
    licitacion: Licitacion
    invitados: int
    propuestas: int


@dataclass(frozen=True, slots=True)
class DetalleLicitacion:
    licitacion: Licitacion
    invitaciones: tuple[Invitacion, ...]
    # Cuántas llegaron; las propuestas mismas solo después del cierre.
    recibidas: int
    propuestas: tuple[Propuesta, ...]
    cerrada: bool
    min_propuestas: int
    umbral: int
    votos: tuple[VotoLicitacion, ...]
    escrutinio: Escrutinio | None
    puede_editar: bool
    puede_votar: bool


@dataclass(frozen=True, slots=True)
class LicitacionPublica:
    licitacion: Licitacion
    cerrada: bool
    adjudicada_a: str | None
    valor_adjudicado: int | None


@dataclass(frozen=True, slots=True)
class PortalPropuesta:
    conjunto: Conjunto
    licitacion: Licitacion
    invitacion: Invitacion
    propuesta: Propuesta | None
    abierta: bool


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _exigir_lector(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*_LECTORES):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver las licitaciones")


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado(
            "ROL_INSUFICIENTE", "Solo la administración gestiona proveedores y licitaciones"
        )


def _correo(correo: str) -> str:
    try:
        return validate_email(correo.strip(), check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise DatosInvalidos("CORREO_INVALIDO", "El correo no es válido") from error


async def _conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto


async def _usuarios(uow: UnidadDeTrabajo, conjunto_id: UUID, rol: Rol) -> list[Usuario]:
    return [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=rol)]


async def _auditar(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    usuario_id: UUID | None,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=usuario_id,
            conjunto_id=conjunto_id,
            datos=datos,
        )
    )


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    usuarios: Sequence[Usuario],
    titulo: str,
    cuerpo: str,
    ruta: str,
    etiqueta: str,
) -> None:
    await notificaciones.notificar(
        uow,
        conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="LICITACION", titulo=titulo, cuerpo=cuerpo, ruta=ruta, etiqueta=etiqueta
        ),
    )


# -- registro de proveedores (público) --------------------------------------------------------


async def registrar_proveedor(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    direccion_web: str,
    datos: DatosRegistro,
    autoriza: bool,
    rut: ArchivoRecibido,
    camara: ArchivoRecibido | None,
    max_bytes: int,
    ahora: datetime,
) -> RegistroProveedor:
    conjunto, _ = await conjunto_publicado(uow, direccion_web)
    if not autoriza:
        raise DatosInvalidos(
            "AUTORIZACION_REQUERIDA", "Debes autorizar el tratamiento de tus datos de contacto"
        )
    limpios = validar_registro(datos)
    limpios = DatosRegistro(
        nombre=limpios.nombre,
        nit=limpios.nit,
        contacto_nombre=limpios.contacto_nombre,
        correo=_correo(limpios.correo),
        telefono=limpios.telefono,
        servicios=limpios.servicios,
    )
    # Bloquea el conjunto para que dos envíos simultáneos no pasen el cupo ni dupliquen el NIT.
    await uow.conjuntos.bloquear(conjunto.id)
    if await uow.licitaciones.contar_pendientes(conjunto.id) >= MAX_REGISTROS_PENDIENTES:
        raise DemasiadosIntentos(
            "REGISTROS_SATURADOS",
            "El conjunto tiene muchos registros por revisar. Intenta en unos días.",
        )
    if await uow.licitaciones.hay_pendiente(conjunto.id, nit_base(limpios.nit)):
        raise Conflicto(
            "REGISTRO_PENDIENTE", "Ya hay un registro de este NIT pendiente de revisión"
        )
    archivo_rut = await guardar_archivo(
        uow,
        almacen,
        conjunto.id,
        None,
        "proveedores",
        rut.nombre,
        rut.contenido,
        (PDF,),
        max_bytes,
        conservar_original=True,
    )
    archivo_camara = (
        await guardar_archivo(
            uow,
            almacen,
            conjunto.id,
            None,
            "proveedores",
            camara.nombre,
            camara.contenido,
            (PDF,),
            max_bytes,
            conservar_original=True,
        )
        if camara is not None
        else None
    )
    registro = await uow.licitaciones.crear_registro(
        conjunto.id,
        limpios,
        archivo_rut.id,
        archivo_camara.id if archivo_camara else None,
        ahora,
    )
    await _auditar(
        uow,
        conjunto.id,
        None,
        "PROVEEDOR_REGISTRADO",
        "registro_proveedor",
        registro.id,
        {"nit": limpios.nit},
    )
    await _avisar(
        uow,
        notificaciones,
        conjunto.id,
        await _usuarios(uow, conjunto.id, Rol.ADMIN),
        "Nuevo registro de proveedor",
        f"{limpios.nombre} (NIT {limpios.nit}) se registró desde la página pública.",
        "/licitaciones",
        f"registro-proveedor-{registro.id}",
    )
    return registro


async def registros(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[RegistroProveedor]:
    _exigir_lector(contexto)
    return await uow.licitaciones.registros(contexto.conjunto_id)


async def _registro_pendiente(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, registro_id: UUID
) -> RegistroProveedor:
    registro = await uow.licitaciones.registro(contexto.conjunto_id, registro_id, bloquear=True)
    if registro is None:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El registro no existe")
    if registro.estado != EstadoRegistro.PENDIENTE:
        raise Conflicto("REGISTRO_RESUELTO", "Este registro ya se revisó")
    return registro


async def _registro_resuelto(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, registro_id: UUID
) -> RegistroProveedor:
    registro = await uow.licitaciones.registro(contexto.conjunto_id, registro_id)
    if registro is None:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El registro no existe")
    return registro


async def aprobar_registro(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    registro_id: UUID,
    ahora: datetime,
) -> RegistroProveedor:
    """Crea el proveedor o, si el NIT ya existe en el conjunto, lo actualiza y reactiva."""
    _exigir_admin(contexto)
    registro = await _registro_pendiente(uow, contexto, registro_id)
    d = registro.datos
    contacto = f"{d.contacto_nombre} · {d.telefono} · {d.correo}"[:_MAX_CONTACTO]
    existente = next(
        (
            p
            for p in await uow.proveedores.listar(contexto.conjunto_id)
            if mismo_nit(p.datos.nit, d.nit)
        ),
        None,
    )
    datos = DatosProveedor(nombre=d.nombre, nit=d.nit, contacto=contacto, activo=True)
    if existente is None:
        proveedor_id = (await uow.proveedores.crear(contexto.conjunto_id, datos)).id
    else:
        proveedor_id = existente.id
        await uow.proveedores.actualizar(
            contexto.conjunto_id,
            existente.id,
            DatosProveedor(
                nombre=existente.datos.nombre, nit=existente.datos.nit, contacto=contacto
            ),
        )
    await uow.licitaciones.resolver_registro(
        contexto.conjunto_id,
        registro.id,
        EstadoRegistro.APROBADO,
        proveedor_id,
        None,
        contexto.usuario.id,
        ahora,
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "REGISTRO_PROVEEDOR_APROBADO",
        "registro_proveedor",
        registro.id,
        {"proveedor_id": str(proveedor_id), "existente": existente is not None},
    )
    await avisos.registro_proveedor_resuelto(
        uow, await _conjunto(uow, contexto.conjunto_id), d.nombre, d.correo, True, None
    )
    return await _registro_resuelto(uow, contexto, registro.id)


async def rechazar_registro(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    registro_id: UUID,
    motivo: str,
    ahora: datetime,
) -> RegistroProveedor:
    _exigir_admin(contexto)
    registro = await _registro_pendiente(uow, contexto, registro_id)
    texto = largo(motivo, LARGO_MOTIVO_RECHAZO, "MOTIVO_REQUERIDO", "El motivo")
    await uow.licitaciones.resolver_registro(
        contexto.conjunto_id,
        registro.id,
        EstadoRegistro.RECHAZADO,
        None,
        texto,
        contexto.usuario.id,
        ahora,
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "REGISTRO_PROVEEDOR_RECHAZADO",
        "registro_proveedor",
        registro.id,
        {"motivo": texto},
    )
    await avisos.registro_proveedor_resuelto(
        uow,
        await _conjunto(uow, contexto.conjunto_id),
        registro.datos.nombre,
        registro.datos.correo,
        False,
        texto,
    )
    return await _registro_resuelto(uow, contexto, registro.id)


async def url_documento_registro(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    registro_id: UUID,
    camara: bool,
) -> str:
    _exigir_lector(contexto)
    registro = await uow.licitaciones.registro(contexto.conjunto_id, registro_id)
    if registro is None:
        raise NoEncontrado("REGISTRO_NO_ENCONTRADO", "El registro no existe")
    archivo_id = registro.camara_archivo_id if camara else registro.rut_archivo_id
    if archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El registro no trae cámara de comercio")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, archivo_id))


# -- licitaciones (portal) -----------------------------------------------------------------


async def _licitacion(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, licitacion_id: UUID, bloquear: bool = False
) -> Licitacion:
    licitacion = await uow.licitaciones.licitacion(
        contexto.conjunto_id, licitacion_id, bloquear=bloquear
    )
    if licitacion is None:
        raise NoEncontrado("LICITACION_NO_ENCONTRADA", "La licitación no existe")
    return licitacion


async def _validar_categoria(uow: UnidadDeTrabajo, conjunto_id: UUID, categoria_id: UUID) -> None:
    categorias = {c.id: c for c in await uow.egresos.categorias(conjunto_id)}
    categoria = categorias.get(categoria_id)
    if categoria is None or not categoria.datos.activa:
        raise DatosInvalidos("CATEGORIA_INVALIDA", "La categoría no existe o está inactiva")


async def listar(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[ResumenLicitacion]:
    _exigir_lector(contexto)
    resumenes = []
    for licitacion in await uow.licitaciones.listar(contexto.conjunto_id):
        resumenes.append(
            ResumenLicitacion(
                licitacion=licitacion,
                invitados=len(
                    await uow.licitaciones.invitaciones(contexto.conjunto_id, licitacion.id)
                ),
                propuestas=await uow.licitaciones.contar_propuestas(
                    contexto.conjunto_id, licitacion.id
                ),
            )
        )
    return resumenes


async def _convocados(
    uow: UnidadDeTrabajo, licitacion: Licitacion, adjudico: UUID | None, votaron: set[UUID]
) -> set[UUID]:
    """Como en los egresos: los convocados que siguen en el consejo; si ya no queda ninguno y
    nadie votó, el consejo vigente."""
    excluidos = {licitacion.creada_por_id} | ({adjudico} if adjudico else set())
    activos = {
        u.id
        for u in await _usuarios(uow, licitacion.conjunto_id, Rol.CONSEJO)
        if u.id not in excluidos
    }
    convocados = set(licitacion.aprobadores_requeridos) & activos
    if not convocados and not votaron:
        return activos
    return convocados


async def _escrutinio(
    uow: UnidadDeTrabajo, licitacion: Licitacion, adjudico: UUID | None
) -> tuple[Escrutinio, list[VotoLicitacion]]:
    votos = list(await uow.licitaciones.votos(licitacion.id, licitacion.ronda))
    votaron = {v.consejero_id for v in votos}
    habilitados = votaron | await _convocados(uow, licitacion, adjudico, votaron)
    regla = licitacion.regla_aprobacion or ReglaAprobacion.MAYORIA
    return escrutar(regla, votos, habilitados), votos


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, licitacion_id: UUID, ahora: datetime
) -> DetalleLicitacion:
    _exigir_lector(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id)
    configuracion = await uow.egresos.configuracion(contexto.conjunto_id)
    cerrada = licitacion.cerrada(ahora)
    votos: list[VotoLicitacion] = []
    escrutinio: Escrutinio | None = None
    puede_votar = False
    if licitacion.estado == EstadoLicitacion.EN_JUSTIFICACION:
        adjudico = licitacion.resuelta_por_id
        escrutinio, votos = await _escrutinio(uow, licitacion, adjudico)
        votaron = {v.consejero_id for v in votos}
        puede_votar = (
            contexto.tiene_rol(Rol.CONSEJO)
            and contexto.usuario.id not in votaron
            and contexto.usuario.id in await _convocados(uow, licitacion, adjudico, votaron)
        )
    return DetalleLicitacion(
        licitacion=licitacion,
        invitaciones=tuple(
            await uow.licitaciones.invitaciones(contexto.conjunto_id, licitacion.id)
        ),
        recibidas=await uow.licitaciones.contar_propuestas(contexto.conjunto_id, licitacion.id),
        # Selladas hasta el cierre: ni la administración ni el consejo ven valores antes.
        propuestas=(
            tuple(await uow.licitaciones.propuestas(contexto.conjunto_id, licitacion.id))
            if cerrada
            else ()
        ),
        cerrada=cerrada,
        min_propuestas=licitacion.min_propuestas or configuracion.licitacion_min_propuestas,
        umbral=configuracion.umbral_licitacion,
        votos=tuple(votos),
        escrutinio=escrutinio,
        puede_editar=contexto.tiene_rol(Rol.ADMIN),
        puede_votar=puede_votar,
    )


async def crear(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosLicitacion, ahora: datetime
) -> UUID:
    _exigir_admin(contexto)
    limpios = validar_licitacion(datos, ahora)
    await _validar_categoria(uow, contexto.conjunto_id, limpios.categoria_id)
    licitacion_id = await uow.licitaciones.crear(
        contexto.conjunto_id, limpios, contexto.usuario.id, ahora
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "LICITACION_CREADA",
        "licitacion",
        licitacion_id,
        {"titulo": limpios.titulo},
    )
    return licitacion_id


async def actualizar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    datos: DatosLicitacion,
    ahora: datetime,
) -> None:
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if licitacion.estado != EstadoLicitacion.BORRADOR:
        raise Conflicto("LICITACION_ABIERTA", "Solo se edita una licitación en borrador")
    limpios = validar_licitacion(datos, ahora)
    await _validar_categoria(uow, contexto.conjunto_id, limpios.categoria_id)
    await uow.licitaciones.actualizar(contexto.conjunto_id, licitacion.id, limpios, ahora)


async def abrir(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, licitacion_id: UUID, ahora: datetime
) -> None:
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if licitacion.estado != EstadoLicitacion.BORRADOR:
        raise Conflicto("ESTADO_INVALIDO", "La licitación ya se abrió")
    validar_licitacion(licitacion.datos, ahora)
    await uow.licitaciones.abrir(contexto.conjunto_id, licitacion.id, ahora)
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "LICITACION_ABIERTA",
        "licitacion",
        licitacion.id,
        {"cierra_en": licitacion.datos.cierra_en.isoformat()},
    )


async def ampliar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    cierra_en: datetime,
    ahora: datetime,
) -> None:
    """Amplía el plazo antes del cierre. Después no: ya se vieron las propuestas."""
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if not licitacion.recibe_propuestas(ahora):
        raise Conflicto(
            "LICITACION_CERRADA", "Solo se amplía el plazo de una licitación que sigue abierta"
        )
    if cierra_en <= licitacion.datos.cierra_en:
        raise DatosInvalidos("CIERRE_INVALIDO", "La nueva fecha debe ser posterior a la actual")
    if licitacion.abierta_en is not None and (cierra_en - licitacion.abierta_en).days > (
        MAX_DIAS_ABIERTA
    ):
        raise DatosInvalidos(
            "CIERRE_MUY_LEJANO",
            f"Una licitación no puede estar abierta más de {MAX_DIAS_ABIERTA} días",
        )
    await uow.licitaciones.ampliar(contexto.conjunto_id, licitacion.id, cierra_en, ahora)
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "LICITACION_AMPLIADA",
        "licitacion",
        licitacion.id,
        {"antes": licitacion.datos.cierra_en.isoformat(), "ahora": cierra_en.isoformat()},
    )


async def invitar(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    proveedor_id: UUID,
    correo: str,
    zona: ZoneInfo,
    ahora: datetime,
) -> Invitacion:
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if not licitacion.recibe_propuestas(ahora):
        raise Conflicto(
            "LICITACION_NO_ABIERTA", "Solo se invita mientras la licitación está abierta"
        )
    proveedor = await uow.proveedores.por_id(contexto.conjunto_id, proveedor_id)
    if proveedor is None or not proveedor.datos.activo:
        raise DatosInvalidos("PROVEEDOR_INVALIDO", "El proveedor no existe o está inactivo")
    destinatario = _correo(correo)
    token = secrets.token_urlsafe(32)
    invitacion = await uow.licitaciones.invitar(
        NuevaInvitacion(
            conjunto_id=contexto.conjunto_id,
            licitacion_id=licitacion.id,
            proveedor_id=proveedor.id,
            correo=destinatario,
            token_hash=_hash(token),
            creada_por_id=contexto.usuario.id,
            creada_en=ahora,
        )
    )
    if invitacion is None:
        raise Conflicto("YA_INVITADO", "Ese proveedor ya está invitado a esta licitación")
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "PROVEEDOR_INVITADO",
        "licitacion",
        licitacion.id,
        {"proveedor_id": str(proveedor.id), "correo": destinatario},
    )
    cierre = licitacion.datos.cierra_en.astimezone(zona).strftime("%d/%m/%Y a las %H:%M")
    await avisos.invitacion_licitacion(
        uow,
        await _conjunto(uow, contexto.conjunto_id),
        proveedor.datos.nombre,
        destinatario,
        token,
        licitacion.datos.titulo,
        cierre,
    )
    return invitacion


async def terminar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    estado: EstadoLicitacion,
    motivo: str,
    ahora: datetime,
) -> None:
    """Cancela (antes de adjudicar) o declara desierta (después del cierre)."""
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    texto = largo(motivo, LARGO_MOTIVO, "MOTIVO_REQUERIDO", "El motivo")
    if estado == EstadoLicitacion.CANCELADA:
        if licitacion.estado not in (EstadoLicitacion.BORRADOR, EstadoLicitacion.ABIERTA):
            raise Conflicto("ESTADO_INVALIDO", "Esta licitación ya no se puede cancelar")
        # Con las propuestas ya abiertas, cancelar la sacaría de la página sin resultado: después
        # del cierre solo se adjudica o se declara desierta, con su motivo público.
        if licitacion.estado == EstadoLicitacion.ABIERTA and licitacion.cerrada(ahora):
            raise Conflicto(
                "LICITACION_CERRADA",
                "La licitación ya cerró: adjudícala o declárala desierta",
            )
    elif estado == EstadoLicitacion.DESIERTA:
        if licitacion.estado != EstadoLicitacion.ABIERTA or not licitacion.cerrada(ahora):
            raise Conflicto(
                "LICITACION_ABIERTA", "Solo se declara desierta una licitación ya cerrada"
            )
    else:
        raise DatosInvalidos("ESTADO_INVALIDO", "Solo se cancela o se declara desierta")
    await uow.licitaciones.terminar(
        contexto.conjunto_id, licitacion.id, estado, texto, contexto.usuario.id, ahora
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        f"LICITACION_{estado.value}",
        "licitacion",
        licitacion.id,
        {"motivo": texto},
    )


async def adjudicar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    propuesta_id: UUID,
    motivo: str | None,
    justificacion: str | None,
    ahora: datetime,
) -> None:
    _exigir_admin(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if licitacion.estado != EstadoLicitacion.ABIERTA or not licitacion.cerrada(ahora):
        raise Conflicto("LICITACION_ABIERTA", "Solo se adjudica después del cierre")
    propuestas = list(await uow.licitaciones.propuestas(contexto.conjunto_id, licitacion.id))
    elegida = next((p for p in propuestas if p.id == propuesta_id), None)
    if elegida is None:
        raise DatosInvalidos("PROPUESTA_INVALIDA", "La propuesta no es de esta licitación")
    configuracion = await uow.egresos.configuracion(contexto.conjunto_id)
    requisitos = requisitos_adjudicacion(
        elegida,
        propuestas,
        configuracion.licitacion_min_propuestas,
        configuracion.umbral_licitacion,
    )
    texto_motivo = (motivo or "").strip() or None
    if requisitos.motivo and texto_motivo is None:
        raise DatosInvalidos(
            "MOTIVO_REQUERIDO", "Explica por qué no eliges la propuesta de menor valor"
        )
    if texto_motivo is not None:
        texto_motivo = largo(texto_motivo, LARGO_MOTIVO, "MOTIVO_INVALIDO", "El motivo")
    texto_justificacion: str | None = None
    consejeros: list[Usuario] = []
    if requisitos.justificacion:
        if not (justificacion or "").strip():
            raise DatosInvalidos(
                "JUSTIFICACION_REQUERIDA",
                f"Llegaron {len(propuestas)} de {configuracion.licitacion_min_propuestas} "
                "propuestas: justifica la adjudicación para que la vote el consejo",
            )
        texto_justificacion = largo(
            justificacion or "", LARGO_JUSTIFICACION, "JUSTIFICACION_INVALIDA", "La justificación"
        )
        excluidos = {licitacion.creada_por_id, contexto.usuario.id}
        consejeros = [
            c
            for c in await _usuarios(uow, contexto.conjunto_id, Rol.CONSEJO)
            if c.id not in excluidos
        ]
        if not consejeros:
            raise Conflicto("SIN_CONSEJO", "El conjunto no tiene consejeros activos para votar")
    votacion = requisitos.justificacion
    adjudicacion = Adjudicacion(
        propuesta_id=elegida.id,
        motivo_eleccion=texto_motivo,
        justificacion=texto_justificacion,
        propuestas_recibidas=len(propuestas),
        min_propuestas=configuracion.licitacion_min_propuestas,
        regla=regla_para(elegida.datos.valor, configuracion.umbral_unanimidad)
        if votacion
        else None,
        aprobadores=tuple(sorted(c.id for c in consejeros)),
        estado=EstadoLicitacion.EN_JUSTIFICACION if votacion else EstadoLicitacion.ADJUDICADA,
        usuario_id=contexto.usuario.id,
        cuando=ahora,
    )
    await uow.licitaciones.adjudicar(contexto.conjunto_id, licitacion.id, adjudicacion)
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "LICITACION_JUSTIFICACION_ENVIADA" if votacion else "LICITACION_ADJUDICADA",
        "licitacion",
        licitacion.id,
        {
            "propuesta_id": str(elegida.id),
            "proveedor": elegida.proveedor_nombre,
            "valor": elegida.datos.valor,
            "propuestas": len(propuestas),
        },
    )
    if votacion:
        await _avisar(
            uow,
            notificaciones,
            contexto.conjunto_id,
            consejeros,
            f"Licitación por justificar: {licitacion.datos.titulo}",
            f"Se propone adjudicar a {elegida.proveedor_nombre} por "
            f"{pesos(elegida.datos.valor)} con {len(propuestas)} propuesta(s); el mínimo es "
            f"{configuracion.licitacion_min_propuestas}. Tu voto decide.",
            f"/licitaciones/{licitacion.id}",
            f"licitacion-{licitacion.id}",
        )


async def votar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    decision: DecisionVoto,
    comentario: str | None,
    ahora: datetime,
) -> None:
    if not contexto.tiene_rol(Rol.CONSEJO):
        raise AccesoDenegado("SOLO_CONSEJO", "Solo los consejeros votan")
    licitacion = await _licitacion(uow, contexto, licitacion_id, bloquear=True)
    if licitacion.estado != EstadoLicitacion.EN_JUSTIFICACION:
        raise Conflicto("SIN_VOTACION", "La licitación no está en votación")
    adjudico = licitacion.resuelta_por_id
    if contexto.usuario.id in {licitacion.creada_por_id, adjudico}:
        raise AccesoDenegado(
            "VOTO_INTERESADO", "No votas una licitación que creaste o propusiste adjudicar"
        )
    votaron = {
        v.consejero_id for v in await uow.licitaciones.votos(licitacion.id, licitacion.ronda)
    }
    if contexto.usuario.id not in await _convocados(uow, licitacion, adjudico, votaron):
        raise AccesoDenegado("NO_CONVOCADO", "No estabas en el consejo al enviar la justificación")
    texto = (comentario or "").strip() or None
    if texto is not None and len(texto) > _MAX_COMENTARIO:
        raise DatosInvalidos("COMENTARIO_INVALIDO", "El comentario es demasiado largo")
    if decision == DecisionVoto.RECHAZAR and texto is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica por qué rechazas la justificación")
    if not await uow.licitaciones.votar(
        contexto.conjunto_id,
        licitacion.id,
        licitacion.ronda,
        contexto.usuario.id,
        decision,
        texto,
        ahora,
    ):
        raise Conflicto("VOTO_REPETIDO", "Ya votaste esta justificación")
    escrutinio, _ = await _escrutinio(uow, licitacion, adjudico)
    if escrutinio.aprobado is None:
        return
    await uow.licitaciones.resolver_justificacion(
        contexto.conjunto_id, licitacion.id, escrutinio.aprobado, ahora
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        None,
        "LICITACION_ADJUDICADA" if escrutinio.aprobado else "LICITACION_JUSTIFICACION_RECHAZADA",
        "licitacion",
        licitacion.id,
        {"a_favor": escrutinio.a_favor, "en_contra": escrutinio.en_contra},
    )
    resultado = (
        "aprobó la justificación: la licitación quedó adjudicada"
        if escrutinio.aprobado
        else "rechazó la justificación: elige otra propuesta o declárala desierta"
    )
    await _avisar(
        uow,
        notificaciones,
        contexto.conjunto_id,
        await _usuarios(uow, contexto.conjunto_id, Rol.ADMIN),
        f"Licitación {licitacion.datos.titulo}",
        f"El consejo {resultado} ({escrutinio.a_favor} a favor, {escrutinio.en_contra} en contra).",
        f"/licitaciones/{licitacion.id}",
        f"licitacion-{licitacion.id}",
    )


async def url_propuesta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    licitacion_id: UUID,
    propuesta_id: UUID,
    ahora: datetime,
) -> str:
    _exigir_lector(contexto)
    licitacion = await _licitacion(uow, contexto, licitacion_id)
    if not licitacion.cerrada(ahora):
        raise Conflicto("PROPUESTAS_SELLADAS", "Las propuestas se abren después del cierre")
    propuesta = next(
        (
            p
            for p in await uow.licitaciones.propuestas(contexto.conjunto_id, licitacion.id)
            if p.id == propuesta_id
        ),
        None,
    )
    if propuesta is None:
        raise NoEncontrado("PROPUESTA_NO_ENCONTRADA", "La propuesta no existe")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, propuesta.archivo_id)
    )


# -- página del proveedor invitado ----------------------------------------------------------


async def _invitacion(uow: UnidadDeTrabajo, token: str) -> tuple[Invitacion, Licitacion]:
    no_valida = NoEncontrado("INVITACION_NO_VALIDA", "El enlace no existe o ya no es válido")
    invitacion = await uow.licitaciones.invitacion_por_token(_hash(token))
    if invitacion is None:
        raise no_valida
    licitacion = await uow.licitaciones.licitacion(invitacion.conjunto_id, invitacion.licitacion_id)
    if licitacion is None or licitacion.estado == EstadoLicitacion.CANCELADA:
        raise no_valida
    return invitacion, licitacion


async def portal(uow: UnidadDeTrabajo, token: str, ahora: datetime) -> PortalPropuesta:
    invitacion, licitacion = await _invitacion(uow, token)
    return PortalPropuesta(
        conjunto=await _conjunto(uow, invitacion.conjunto_id),
        licitacion=licitacion,
        invitacion=invitacion,
        propuesta=await uow.licitaciones.propuesta_de(invitacion.id),
        abierta=licitacion.recibe_propuestas(ahora),
    )


async def enviar_propuesta(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    token: str,
    datos: DatosPropuesta,
    archivo: ArchivoRecibido,
    max_bytes: int,
    ahora: datetime,
) -> PortalPropuesta:
    invitacion, licitacion = await _invitacion(uow, token)
    licitacion = (
        await uow.licitaciones.licitacion(invitacion.conjunto_id, licitacion.id, bloquear=True)
        or licitacion
    )
    if not licitacion.recibe_propuestas(ahora):
        raise Conflicto("LICITACION_CERRADA", "La licitación ya no recibe propuestas")
    anterior = await uow.licitaciones.propuesta_de(invitacion.id)
    if anterior is not None and anterior.versiones >= MAX_VERSIONES_PROPUESTA:
        raise DemasiadosIntentos(
            "LIMITE_VERSIONES",
            f"Ya reemplazaste la propuesta {MAX_VERSIONES_PROPUESTA} veces",
        )
    limpios = validar_propuesta(datos)
    guardado = await guardar_archivo(
        uow,
        almacen,
        invitacion.conjunto_id,
        None,
        "licitaciones",
        archivo.nombre,
        archivo.contenido,
        (PDF,),
        max_bytes,
        conservar_original=True,
    )
    await uow.licitaciones.guardar_propuesta(invitacion, limpios, guardado.id, ahora)
    await _auditar(
        uow,
        invitacion.conjunto_id,
        None,
        "PROPUESTA_REEMPLAZADA" if anterior else "PROPUESTA_RECIBIDA",
        "licitacion",
        licitacion.id,
        # Sin el valor: la propuesta está sellada hasta el cierre.
        {"proveedor_id": str(invitacion.proveedor_id), "archivo_id": str(guardado.id)},
    )
    if anterior is None:
        recibidas = await uow.licitaciones.contar_propuestas(invitacion.conjunto_id, licitacion.id)
        await _avisar(
            uow,
            notificaciones,
            invitacion.conjunto_id,
            await _usuarios(uow, invitacion.conjunto_id, Rol.ADMIN),
            f"Nueva propuesta: {licitacion.datos.titulo}",
            # Sin el nombre del proveedor: antes del cierre solo se sabe cuántas llegaron.
            f"Llegó una propuesta. Van {recibidas}; se abren al cierre.",
            f"/licitaciones/{licitacion.id}",
            f"licitacion-{licitacion.id}",
        )
    return await portal(uow, token, ahora)


# -- página pública ---------------------------------------------------------------------------


async def publicas(
    uow: UnidadDeTrabajo, conjunto_id: UUID, ahora: datetime
) -> list[LicitacionPublica]:
    resultado = []
    for licitacion in await uow.licitaciones.publicas(conjunto_id):
        adjudicada_a: str | None = None
        valor: int | None = None
        if licitacion.estado == EstadoLicitacion.ADJUDICADA and licitacion.propuesta_id:
            elegida = next(
                (
                    p
                    for p in await uow.licitaciones.propuestas(conjunto_id, licitacion.id)
                    if p.id == licitacion.propuesta_id
                ),
                None,
            )
            if elegida is not None:
                adjudicada_a, valor = elegida.proveedor_nombre, elegida.datos.valor
        resultado.append(
            LicitacionPublica(
                licitacion=licitacion,
                cerrada=licitacion.cerrada(ahora),
                adjudicada_a=adjudicada_a,
                valor_adjudicado=valor,
            )
        )
    return resultado
