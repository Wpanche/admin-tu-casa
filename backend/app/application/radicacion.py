"""Radicación de facturas electrónicas y cuentas de cobro de proveedores (Fase 14).

Flujo:
    El proveedor (con su enlace) o la administración radican el documento → RADICADO.
    La administración lo convierte en egreso (que sigue la aprobación del consejo) → EN_EGRESO,
    o lo devuelve con un motivo → DEVUELTO (si lo radicó el proveedor, se le avisa por correo).
    Si el egreso se anula, el documento vuelve a RADICADO.

Factura electrónica: los datos se leen del XML de la DIAN, no se digitan. Se exige que esté
a nombre del NIT del conjunto y que la emita el proveedor (por NIT). Cuenta de cobro (de quien
no está obligado a facturar): se digitan número, fechas, valor y concepto, con el PDF o la
foto del documento firmado.
"""

import hashlib
import secrets
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from email_validator import EmailNotValidError, validate_email

from app.application.archivos import (
    PDF_O_IMAGEN,
    SOLO_PDF,
    SOLO_XML,
    TipoArchivo,
    guardar_archivo,
    url_de,
)
from app.application.avisos import Avisos, pesos
from app.application.egresos import ROLES_LECTURA, registrar_con_soporte
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import (
    AccesoDenegado,
    Conflicto,
    DatosInvalidos,
    DemasiadosIntentos,
    NoEncontrado,
)
from app.domain.entidades import Conjunto, ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    EstadoEgreso,
    EstadoRadicado,
    MedioPagoEgreso,
    OrigenRadicado,
    Rol,
    TipoDocumentoProveedor,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, UnidadDeTrabajo
from app.domain.puertos_radicacion import LectorFacturaElectronica
from app.domain.radicacion import (
    DatosDocumento,
    EnlaceRadicacion,
    NuevoEnlace,
    NuevoRadicado,
    Radicado,
    RadicadoPorVencer,
    mismo_nit,
)
from app.domain.transparencia import DatosEgreso, Egreso

# Vigencia máxima de un enlace de radicación.
MAX_DIAS_ENLACE = 365
# Documentos que un enlace puede radicar en 24 horas (frena el abuso de un enlace filtrado).
MAX_RADICADOS_DIA = 30
# Radicados que el proveedor ve en su página.
MAX_HISTORIAL_PROVEEDOR = 30
_MAX_NUMERO = 50
_MAX_CONCEPTO = 500
_MAX_MOTIVO = 1000
_MAX_DESCRIPCION_EGRESO = 1000
_ETIQUETA_TIPO = {
    TipoDocumentoProveedor.FACTURA_ELECTRONICA: "factura",
    TipoDocumentoProveedor.CUENTA_COBRO: "cuenta de cobro",
}
# Un egreso en estos estados ya tiene el pago registrado.
_PAGADOS = frozenset(
    {
        EstadoEgreso.PAGADO,
        EstadoEgreso.PENDIENTE_RATIFICACION,
        EstadoEgreso.RATIFICADO,
        EstadoEgreso.NO_RATIFICADO,
    }
)


class EstadoParaProveedor(StrEnum):
    """Lo que ve el proveedor: no conoce el flujo interno del consejo."""

    RECIBIDO = "RECIBIDO"
    EN_TRAMITE = "EN_TRAMITE"
    PAGADO = "PAGADO"
    DEVUELTO = "DEVUELTO"


@dataclass(frozen=True, slots=True)
class DocumentoDigitado:
    """Datos de una cuenta de cobro, que no trae XML."""

    numero: str
    fecha_emision: date
    fecha_vencimiento: date | None
    valor: int
    concepto: str


@dataclass(frozen=True, slots=True)
class ArchivosRadicacion:
    # PDF (o imagen, en cuentas de cobro) del documento.
    documento: tuple[str, bytes] | None
    # XML o ZIP de la factura electrónica.
    factura: tuple[str, bytes] | None


@dataclass(frozen=True, slots=True)
class EnlaceCreado:
    enlace: EnlaceRadicacion
    # Se entrega una sola vez: en la base solo queda su hash.
    url: str


@dataclass(frozen=True, slots=True)
class PortalProveedor:
    enlace: EnlaceRadicacion
    radicados: Sequence[Radicado]


@dataclass(frozen=True, slots=True)
class Contexto:
    """Quién radica: la administración (con su usuario) o el proveedor (con su enlace)."""

    conjunto: Conjunto
    usuario_id: UUID | None
    enlace: EnlaceRadicacion | None


def estado_para_proveedor(radicado: Radicado) -> EstadoParaProveedor:
    if radicado.estado == EstadoRadicado.DEVUELTO:
        return EstadoParaProveedor.DEVUELTO
    if radicado.estado == EstadoRadicado.RADICADO:
        return EstadoParaProveedor.RECIBIDO
    if radicado.egreso_estado in _PAGADOS:
        return EstadoParaProveedor.PAGADO
    return EstadoParaProveedor.EN_TRAMITE


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def _exigir_lectura(contexto: ContextoConjunto) -> None:
    if not any(contexto.tiene_rol(r) for r in ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes acceso a los documentos radicados")


def _texto(valor: str | None, campo: str, maximo: int) -> str:
    limpio = " ".join((valor or "").split())
    if not limpio:
        raise DatosInvalidos("DATO_REQUERIDO", f"{campo} es obligatorio")
    if len(limpio) > maximo:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"{campo} admite máximo {maximo} caracteres")
    return limpio


async def _conjunto(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Conjunto:
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    return conjunto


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


# -- radicación ------------------------------------------------------------------------------


async def _proveedor_del_emisor(
    uow: UnidadDeTrabajo, conjunto_id: UUID, nit: str, nombre: str
) -> UUID:
    for proveedor in await uow.proveedores.listar(conjunto_id):
        if proveedor.datos.activo and mismo_nit(proveedor.datos.nit, nit):
            return proveedor.id
    raise DatosInvalidos(
        "PROVEEDOR_NO_REGISTRADO",
        f"{nombre} (NIT {nit}) no está registrado como proveedor activo. Regístralo en "
        "Mantenimientos › Proveedores y vuelve a radicar la factura.",
    )


def _validar_fechas(emision: date, vence: date | None, hoy: date) -> None:
    if emision > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del documento no puede ser futura")
    if vence is not None and vence < emision:
        raise DatosInvalidos(
            "VENCIMIENTO_INVALIDO", "El vencimiento no puede ser anterior a la fecha del documento"
        )


async def _datos_factura(
    uow: UnidadDeTrabajo,
    lector: LectorFacturaElectronica,
    quien: Contexto,
    proveedor_id: UUID | None,
    archivos: ArchivosRadicacion,
    hoy: date,
) -> tuple[UUID, DatosDocumento, bytes, tuple[str, bytes]]:
    if archivos.factura is None:
        raise DatosInvalidos(
            "FALTA_XML", "Adjunta el XML o el ZIP de la factura electrónica que envió la DIAN"
        )
    _, contenido = archivos.factura
    paquete = lector.leer(contenido)
    factura = paquete.factura
    if not mismo_nit(factura.nit_adquiriente, quien.conjunto.nit):
        raise DatosInvalidos(
            "FACTURA_DE_OTRO_ADQUIRIENTE",
            f"La factura está a nombre del NIT {factura.nit_adquiriente}, no del conjunto "
            f"(NIT {quien.conjunto.nit}). Pídele al proveedor que la expida a nombre del conjunto.",
        )
    if quien.enlace is not None:
        if not factura.validada_dian:
            raise DatosInvalidos(
                "FACTURA_SIN_VALIDACION_DIAN",
                "Sube el XML (o el ZIP) que llegó en el correo de la factura: trae la validación "
                "de la DIAN. El XML de la factura suelto no se acepta por este enlace.",
            )
        if not mismo_nit(factura.nit_emisor, quien.enlace.proveedor_nit):
            raise DatosInvalidos(
                "FACTURA_DE_OTRO_EMISOR",
                f"La factura la emitió el NIT {factura.nit_emisor}; este enlace es para "
                f"{quien.enlace.proveedor_nombre}.",
            )
        emisor_id = quien.enlace.proveedor_id
    else:
        emisor_id = await _proveedor_del_emisor(
            uow, quien.conjunto.id, factura.nit_emisor, factura.nombre_emisor
        )
        if proveedor_id is not None and proveedor_id != emisor_id:
            raise DatosInvalidos(
                "PROVEEDOR_NO_COINCIDE",
                f"La factura la emitió {factura.nombre_emisor} (NIT {factura.nit_emisor}), "
                "no el proveedor elegido.",
            )
    _validar_fechas(factura.fecha_emision, factura.fecha_vencimiento, hoy)
    if archivos.documento is not None:
        pdf = archivos.documento
    elif paquete.pdf is not None:
        pdf = (f"{factura.numero}.pdf", paquete.pdf)
    else:
        raise DatosInvalidos(
            "FALTA_PDF", "Adjunta el PDF de la factura (o sube el ZIP que trae el XML y el PDF)"
        )
    datos = DatosDocumento(
        tipo=TipoDocumentoProveedor.FACTURA_ELECTRONICA,
        numero=factura.numero,
        fecha_emision=factura.fecha_emision,
        fecha_vencimiento=factura.fecha_vencimiento,
        valor=factura.valor,
        iva=factura.iva,
        cufe=factura.cufe,
        concepto=factura.concepto,
    )
    return emisor_id, datos, paquete.xml, pdf


async def _datos_cuenta_cobro(
    uow: UnidadDeTrabajo,
    quien: Contexto,
    proveedor_id: UUID | None,
    archivos: ArchivosRadicacion,
    digitado: DocumentoDigitado | None,
    hoy: date,
) -> tuple[UUID, DatosDocumento, tuple[str, bytes]]:
    if digitado is None:
        raise DatosInvalidos("DATO_REQUERIDO", "Faltan los datos de la cuenta de cobro")
    if archivos.documento is None:
        raise DatosInvalidos("FALTA_PDF", "Adjunta la cuenta de cobro firmada (PDF o foto)")
    if quien.enlace is not None:
        emisor_id = quien.enlace.proveedor_id
    else:
        if proveedor_id is None:
            raise DatosInvalidos("DATO_REQUERIDO", "Elige el proveedor de la cuenta de cobro")
        proveedor = await uow.proveedores.por_id(quien.conjunto.id, proveedor_id)
        if proveedor is None or not proveedor.datos.activo:
            raise DatosInvalidos("PROVEEDOR_INVALIDO", "El proveedor no existe o está inactivo")
        emisor_id = proveedor.id
    if digitado.valor <= 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El valor debe ser mayor que cero")
    _validar_fechas(digitado.fecha_emision, digitado.fecha_vencimiento, hoy)
    datos = DatosDocumento(
        tipo=TipoDocumentoProveedor.CUENTA_COBRO,
        numero=_texto(digitado.numero, "El número", _MAX_NUMERO),
        fecha_emision=digitado.fecha_emision,
        fecha_vencimiento=digitado.fecha_vencimiento,
        valor=digitado.valor,
        iva=0,
        cufe=None,
        concepto=_texto(digitado.concepto, "El concepto", _MAX_CONCEPTO),
    )
    return emisor_id, datos, archivos.documento


async def _radicar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    lector: LectorFacturaElectronica,
    quien: Contexto,
    tipo: TipoDocumentoProveedor,
    proveedor_id: UUID | None,
    archivos: ArchivosRadicacion,
    digitado: DocumentoDigitado | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Radicado:
    conjunto_id = quien.conjunto.id
    xml: bytes | None = None
    permitidos: tuple[TipoArchivo, ...]
    if tipo == TipoDocumentoProveedor.FACTURA_ELECTRONICA:
        emisor_id, datos, xml, documento = await _datos_factura(
            uow, lector, quien, proveedor_id, archivos, hoy
        )
        permitidos = SOLO_PDF
    else:
        emisor_id, datos, documento = await _datos_cuenta_cobro(
            uow, quien, proveedor_id, archivos, digitado, hoy
        )
        permitidos = PDF_O_IMAGEN
    repetido = await uow.radicacion.vigente_igual(conjunto_id, emisor_id, datos.numero, datos.cufe)
    if repetido is not None:
        raise Conflicto(
            "DOCUMENTO_YA_RADICADO",
            f"El documento {repetido.datos.numero} ya está radicado como {repetido.rotulo}",
        )
    guardado = await guardar_archivo(
        uow,
        almacen,
        conjunto_id,
        quien.usuario_id,
        "radicacion",
        documento[0],
        documento[1],
        permitidos,
        max_bytes,
        # Documento del proveedor (factura o cuenta de cobro): se guarda tal como se recibió.
        conservar_original=True,
    )
    xml_id: UUID | None = None
    if xml is not None:
        xml_id = (
            await guardar_archivo(
                uow,
                almacen,
                conjunto_id,
                quien.usuario_id,
                "radicacion",
                f"{datos.numero}.xml",
                xml,
                SOLO_XML,
                max_bytes,
            )
        ).id
    radicado = await uow.radicacion.crear(
        NuevoRadicado(
            conjunto_id=conjunto_id,
            proveedor_id=emisor_id,
            datos=datos,
            documento_archivo_id=guardado.id,
            xml_archivo_id=xml_id,
            origen=(OrigenRadicado.PROVEEDOR if quien.enlace else OrigenRadicado.ADMINISTRACION),
            radicado_por_id=quien.usuario_id,
            enlace_id=quien.enlace.id if quien.enlace else None,
            radicado_en=ahora,
        )
    )
    await _auditar(
        uow,
        conjunto_id,
        quien.usuario_id,
        "DOCUMENTO_RADICADO",
        "radicado",
        radicado.id,
        {"tipo": tipo.value, "numero": datos.numero, "valor": datos.valor},
    )
    return radicado


async def radicar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    lector: LectorFacturaElectronica,
    contexto: ContextoConjunto,
    tipo: TipoDocumentoProveedor,
    proveedor_id: UUID | None,
    archivos: ArchivosRadicacion,
    digitado: DocumentoDigitado | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Radicado:
    """La administración radica un documento que le llegó por otro medio (correo, físico)."""
    _exigir_admin(contexto)
    quien = Contexto(await _conjunto(uow, contexto.conjunto_id), contexto.usuario.id, None)
    return await _radicar(
        uow, almacen, lector, quien, tipo, proveedor_id, archivos, digitado, max_bytes, hoy, ahora
    )


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estados: frozenset[EstadoRadicado] | None
) -> Sequence[Radicado]:
    _exigir_lectura(contexto)
    return await uow.radicacion.listar(contexto.conjunto_id, estados)


async def _radicado(
    uow: UnidadDeTrabajo, conjunto_id: UUID, radicado_id: UUID, bloquear: bool = False
) -> Radicado:
    radicado = await uow.radicacion.por_id(conjunto_id, radicado_id, bloquear=bloquear)
    if radicado is None:
        raise NoEncontrado("RADICADO_NO_ENCONTRADO", "El documento radicado no existe")
    return radicado


async def url_archivo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    radicado_id: UUID,
    xml: bool,
) -> str:
    _exigir_lectura(contexto)
    radicado = await _radicado(uow, contexto.conjunto_id, radicado_id)
    archivo_id = radicado.xml_archivo_id if xml else radicado.documento_archivo_id
    if archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El documento no tiene XML")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, archivo_id))


def _exigir_pendiente(radicado: Radicado) -> None:
    if radicado.estado != EstadoRadicado.RADICADO:
        raise Conflicto("RADICADO_RESUELTO", "El documento ya se convirtió en egreso o se devolvió")


async def crear_egreso(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    radicado_id: UUID,
    categoria_id: UUID,
    medio_pago: MedioPagoEgreso,
    descripcion: str | None,
    contrato_id: UUID | None,
    hoy: date,
    ahora: datetime,
) -> tuple[Radicado, Egreso]:
    """El egreso toma del documento el proveedor, la fecha, el valor y el soporte; queda en
    borrador para enviarlo al consejo como cualquier otro."""
    _exigir_admin(contexto)
    radicado = await _radicado(uow, contexto.conjunto_id, radicado_id, bloquear=True)
    _exigir_pendiente(radicado)
    datos = radicado.datos
    texto = " ".join((descripcion or "").split()) or (
        f"{datos.concepto} ({_ETIQUETA_TIPO[datos.tipo]} {datos.numero})"
    )
    egreso = await registrar_con_soporte(
        uow,
        notificaciones,
        contexto,
        DatosEgreso(
            fecha=datos.fecha_emision,
            categoria_id=categoria_id,
            proveedor_id=radicado.proveedor_id,
            contrato_id=contrato_id,
            descripcion=texto[:_MAX_DESCRIPCION_EGRESO],
            valor=datos.valor,
            medio_pago=medio_pago,
        ),
        radicado.documento_archivo_id,
        hoy,
        ahora,
    )
    await uow.radicacion.marcar_en_egreso(
        contexto.conjunto_id, radicado.id, egreso.id, contexto.usuario.id, ahora
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "RADICADO_A_EGRESO",
        "radicado",
        radicado.id,
        {"egreso": str(egreso.id)},
    )
    return await _radicado(uow, contexto.conjunto_id, radicado.id), egreso


async def devolver(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    radicado_id: UUID,
    motivo: str,
    ahora: datetime,
) -> Radicado:
    _exigir_admin(contexto)
    radicado = await _radicado(uow, contexto.conjunto_id, radicado_id, bloquear=True)
    _exigir_pendiente(radicado)
    limpio = _texto(motivo, "El motivo", _MAX_MOTIVO)
    await uow.radicacion.devolver(
        contexto.conjunto_id, radicado.id, limpio, contexto.usuario.id, ahora
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "RADICADO_DEVUELTO",
        "radicado",
        radicado.id,
        {"motivo": limpio},
    )
    if radicado.enlace_correo:
        await avisos.radicado_devuelto(
            uow,
            await _conjunto(uow, contexto.conjunto_id),
            radicado.enlace_correo,
            f"{_ETIQUETA_TIPO[radicado.datos.tipo]} {radicado.datos.numero}",
            limpio,
        )
    return await _radicado(uow, contexto.conjunto_id, radicado.id)


# -- enlaces de los proveedores --------------------------------------------------------------


def _correo(correo: str | None) -> str | None:
    if correo is None or not correo.strip():
        return None
    try:
        return validate_email(correo.strip(), check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise DatosInvalidos("CORREO_INVALIDO", "El correo no es válido") from error


async def crear_enlace(
    uow: UnidadDeTrabajo,
    avisos: Avisos,
    contexto: ContextoConjunto,
    proveedor_id: UUID,
    correo: str | None,
    dias: int,
    ahora: datetime,
) -> EnlaceCreado:
    """Crea (o renueva) el enlace del proveedor. El anterior deja de funcionar."""
    _exigir_admin(contexto)
    if not 1 <= dias <= MAX_DIAS_ENLACE:
        raise DatosInvalidos(
            "VIGENCIA_INVALIDA", f"La vigencia debe estar entre 1 y {MAX_DIAS_ENLACE} días"
        )
    proveedor = await uow.proveedores.por_id(contexto.conjunto_id, proveedor_id)
    if proveedor is None or not proveedor.datos.activo:
        raise DatosInvalidos("PROVEEDOR_INVALIDO", "El proveedor no existe o está inactivo")
    destinatario = _correo(correo)
    token = secrets.token_urlsafe(32)
    enlace = await uow.radicacion.crear_enlace(
        NuevoEnlace(
            conjunto_id=contexto.conjunto_id,
            proveedor_id=proveedor.id,
            token_hash=_hash(token),
            correo=destinatario,
            creado_por_id=contexto.usuario.id,
            creado_en=ahora,
            vence_en=ahora + timedelta(days=dias),
        )
    )
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "ENLACE_RADICACION_CREADO",
        "proveedor",
        proveedor.id,
        {"dias": dias, "correo": destinatario},
    )
    if destinatario is not None:
        await avisos.enlace_radicacion(
            uow,
            await _conjunto(uow, contexto.conjunto_id),
            proveedor.datos.nombre,
            destinatario,
            token,
            enlace.vence_en,
        )
    return EnlaceCreado(enlace=enlace, url=avisos.enlace_de_radicacion(token))


async def enlaces(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, ahora: datetime
) -> Sequence[EnlaceRadicacion]:
    _exigir_admin(contexto)
    return await uow.radicacion.enlaces(contexto.conjunto_id, ahora)


async def revocar_enlace(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, enlace_id: UUID, ahora: datetime
) -> None:
    _exigir_admin(contexto)
    if not await uow.radicacion.revocar_enlace(contexto.conjunto_id, enlace_id, ahora):
        raise NoEncontrado("ENLACE_NO_ENCONTRADO", "El enlace no existe o ya estaba revocado")
    await _auditar(
        uow,
        contexto.conjunto_id,
        contexto.usuario.id,
        "ENLACE_RADICACION_REVOCADO",
        "enlace_radicacion",
        enlace_id,
        {},
    )


# -- página pública del proveedor ------------------------------------------------------------


async def _enlace_vigente(uow: UnidadDeTrabajo, token: str, ahora: datetime) -> EnlaceRadicacion:
    enlace = await uow.radicacion.enlace_por_token(_hash(token))
    if enlace is None or not enlace.vigente(ahora):
        raise NoEncontrado("ENLACE_NO_VALIDO", "El enlace no existe o ya no está vigente")
    return enlace


async def portal(uow: UnidadDeTrabajo, token: str, ahora: datetime) -> PortalProveedor:
    enlace = await _enlace_vigente(uow, token, ahora)
    return PortalProveedor(
        enlace=enlace,
        radicados=await uow.radicacion.de_enlace(enlace.id, MAX_HISTORIAL_PROVEEDOR),
    )


async def radicar_como_proveedor(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    lector: LectorFacturaElectronica,
    notificaciones: ServicioNotificaciones,
    token: str,
    tipo: TipoDocumentoProveedor,
    archivos: ArchivosRadicacion,
    digitado: DocumentoDigitado | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Radicado:
    enlace = await _enlace_vigente(uow, token, ahora)
    if await uow.radicacion.contar_de_enlace(enlace.id, ahora - timedelta(days=1)) >= (
        MAX_RADICADOS_DIA
    ):
        raise DemasiadosIntentos(
            "LIMITE_RADICACION",
            f"Este enlace ya radicó {MAX_RADICADOS_DIA} documentos en 24 horas. Intenta mañana.",
        )
    quien = Contexto(await _conjunto(uow, enlace.conjunto_id), None, enlace)
    radicado = await _radicar(
        uow, almacen, lector, quien, tipo, None, archivos, digitado, max_bytes, hoy, ahora
    )
    administradores = [
        m.usuario for m in await uow.membresias.buscar(enlace.conjunto_id, rol=Rol.ADMIN)
    ]
    await notificaciones.notificar(
        uow,
        enlace.conjunto_id,
        administradores,
        AvisoInmediato(
            tipo="DOCUMENTO_RADICADO",
            titulo=f"{enlace.proveedor_nombre} radicó un documento",
            cuerpo=(
                f"{_ETIQUETA_TIPO[tipo].capitalize()} {radicado.datos.numero} por "
                f"{pesos(radicado.datos.valor)} ({radicado.rotulo})."
            ),
            ruta="/radicacion",
            etiqueta=f"radicado-{radicado.id}",
        ),
    )
    return radicado


# -- tarea periódica -------------------------------------------------------------------------


async def avisar_vencimientos(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Avisa a la administración, una sola vez por documento, de lo que está por vencer sin
    convertirse en egreso. Devuelve cuántos documentos avisó."""
    por_conjunto: defaultdict[UUID, list[RadicadoPorVencer]] = defaultdict(list)
    for pendiente in await uow.radicacion.por_vencer(hoy):
        por_conjunto[pendiente.conjunto_id].append(pendiente)
    avisados = 0
    for conjunto_id, pendientes in por_conjunto.items():
        administradores = [
            m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
        ]
        detalle = "; ".join(
            f"{p.proveedor_nombre} {p.numero_documento} por {pesos(p.valor)}, "
            f"{'venció' if p.fecha_vencimiento < hoy else 'vence'} el "
            f"{p.fecha_vencimiento.strftime('%d/%m/%Y')}"
            for p in pendientes
        )
        await notificaciones.notificar(
            uow,
            conjunto_id,
            administradores,
            AvisoInmediato(
                tipo="DOCUMENTOS_POR_VENCER",
                titulo=(
                    "Un documento radicado está por vencer"
                    if len(pendientes) == 1
                    else f"{len(pendientes)} documentos radicados están por vencer"
                ),
                cuerpo=f"Sin egreso todavía: {detalle}.",
                ruta="/radicacion",
                etiqueta=f"por-vencer-{conjunto_id}",
            ),
        )
        await uow.radicacion.marcar_avisados([p.radicado_id for p in pendientes], ahora)
        avisados += len(pendientes)
    return avisados
