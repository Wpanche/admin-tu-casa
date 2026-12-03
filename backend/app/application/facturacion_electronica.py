"""Emisión de facturas electrónicas y notas crédito con el proveedor tecnológico (README, 6.22).

El worker toma un documento en una transacción, lo envía al proveedor sin transacción abierta
(la DIAN tarda unos segundos) y guarda el resultado en otra. Un conjunto envía un documento a
la vez porque el proveedor bloquea los envíos mientras otro está pendiente.

- Aceptada: se guardan el número, el CUFE y los enlaces.
- La DIAN no ha respondido: se reintenta con la misma referencia; el proveedor no duplica.
- Rechazada: se elimina del proveedor (si no, bloquea los demás envíos), se avisa al ADMIN y
  queda visible con el motivo. El ADMIN corrige el adquiriente y la reenvía con otra referencia.
- Sin comunicación, credenciales vencidas o bloqueo: se reintenta con esperas crecientes.

Anular una factura aceptada genera una nota crédito; antes de enviarse, se anula sin más.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from email_validator import EmailNotValidError, validate_email

from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    EstadoFactura,
    EstadoNotaCredito,
    OrigenFactura,
    Rol,
    TipoAdquiriente,
    TipoDocumentoAdquiriente,
)
from app.domain.facturacion_electronica import (
    CORRECCION_ANULACION,
    Adquiriente,
    CuentaFacturacion,
    DocumentoPorEnviar,
    ResultadoEnvio,
    TipoResultado,
    cuerpo_factura,
    cuerpo_nota_credito,
    interpretar,
    normalizar_documento,
    proximo_intento,
    referencia_factura,
    referencia_nota_credito,
)
from app.domain.puertos import AlmacenSecretos, AvisoInmediato, UnidadDeTrabajo
from app.domain.puertos_facturacion import ProveedorFacturacion
from app.domain.transparencia import (
    CierreEnvio,
    ConfiguracionContable,
    FacturaElectronica,
    NotaCredito,
    NuevaNotaCredito,
)

_RUTA = "/contabilidad"
_MOTIVO_MINIMO = 5
_MOTIVO_MAXIMO = 500
_NOMBRE_MAXIMO = 200
_EN_VALIDACION = "La DIAN no ha respondido; se vuelve a consultar"


@dataclass(frozen=True, slots=True)
class TrabajoEnvio:
    """Documento tomado por el worker, con la configuración del conjunto que lo emite."""

    factura: FacturaElectronica
    configuracion: ConfiguracionContable
    nota: NotaCredito | None = None

    @property
    def intentos(self) -> int:
        return self.nota.intentos if self.nota else self.factura.intentos


@dataclass(frozen=True, slots=True)
class ParametrosEnvio:
    minutos_abandono: int
    max_minutos_reintento: int


# -- worker -----------------------------------------------------------------------------------


async def tomar(
    uow: UnidadDeTrabajo, ahora: datetime, minutos_abandono: int
) -> TrabajoEnvio | None:
    """Primero las facturas, luego las notas crédito."""
    libre_desde = ahora - timedelta(minutes=minutos_abandono)
    factura = await uow.contabilidad.tomar_factura(ahora, libre_desde)
    if factura is not None:
        configuracion = await uow.contabilidad.configuracion(factura.conjunto_id)
        return TrabajoEnvio(factura, configuracion)
    tomada = await uow.contabilidad.tomar_nota_credito(ahora, libre_desde)
    if tomada is None:
        return None
    nota, factura = tomada
    configuracion = await uow.contabilidad.configuracion(factura.conjunto_id)
    return TrabajoEnvio(factura, configuracion, nota)


async def cuenta_de(
    secretos: AlmacenSecretos, configuracion: ConfiguracionContable
) -> CuentaFacturacion:
    if configuracion.factus_secreto_ref is None or configuracion.factus_modo is None:
        raise Conflicto("FACTUS_SIN_CREDENCIALES", "El conjunto no tiene credenciales de Factus")
    valores = await secretos.leer(configuracion.factus_secreto_ref)
    return CuentaFacturacion(
        modo=configuracion.factus_modo,
        referencia=configuracion.factus_secreto_ref,
        client_id=valores["clientId"],
        client_secret=valores["clientSecret"],
        usuario=valores["usuario"],
        contrasena=valores["contrasena"],
    )


def documento_de(factura: FacturaElectronica, referencia: str) -> DocumentoPorEnviar:
    return DocumentoPorEnviar(
        referencia=referencia,
        origen=factura.origen,
        descripcion=factura.descripcion,
        adquiriente=Adquiriente.desde_json(factura.adquiriente),
        total=factura.total,
        porcentaje_iva=factura.porcentaje_iva,
        medio_pago=factura.medio_pago,
    )


async def enviar(
    trabajo: TrabajoEnvio, proveedor: ProveedorFacturacion, secretos: AlmacenSecretos
) -> ResultadoEnvio:
    """Envía el documento al proveedor. No lanza por fallas del proveedor ni de Secrets
    Manager: las devuelve como resultado temporal para reintentar."""
    try:
        cuenta = await cuenta_de(secretos, trabajo.configuracion)
    except Exception as error:  # cualquier falla se reintenta más tarde
        return ResultadoEnvio(
            TipoResultado.ERROR_TEMPORAL, f"No se pudieron leer las credenciales: {error}"
        )
    factura, nota, configuracion = trabajo.factura, trabajo.nota, trabajo.configuracion
    if nota is None:
        referencia = factura.referencia or referencia_factura(factura.id, factura.reenvios)
        respuesta = await proveedor.emitir_factura(
            cuenta,
            cuerpo_factura(documento_de(factura, referencia), configuracion.factus_rango_factura),
        )
    else:
        referencia = nota.referencia
        respuesta = await proveedor.emitir_nota_credito(
            cuenta,
            cuerpo_nota_credito(
                documento_de(factura, referencia),
                factura.numero or "",
                nota.codigo_correccion,
                nota.motivo,
                configuracion.factus_rango_nota_credito,
            ),
        )
    resultado = interpretar(respuesta)
    if resultado.tipo in {TipoResultado.RECHAZADO, TipoResultado.BLOQUEADO}:
        # Un documento rechazado o pendiente en el proveedor bloquea los siguientes envíos.
        if nota is None:
            await proveedor.eliminar_factura(cuenta, referencia)
        else:
            await proveedor.eliminar_nota_credito(cuenta, referencia)
    return resultado


def _cierre(
    trabajo: TrabajoEnvio, resultado: ResultadoEnvio, ahora: datetime, max_minutos: int
) -> CierreEnvio:
    intentos = trabajo.intentos + 1
    pendiente = trabajo.nota.estado if trabajo.nota else trabajo.factura.estado
    base = CierreEnvio(
        estado=pendiente, intentos=intentos, ahora=ahora, respuesta=resultado.respuesta()
    )
    match resultado.tipo:
        case TipoResultado.ACEPTADO:
            estado = EstadoNotaCredito.ACEPTADA if trabajo.nota else EstadoFactura.ACEPTADA
            return replace(
                base,
                estado=estado,
                numero=resultado.numero,
                cufe=resultado.cufe,
                url_publica=resultado.url_publica,
                qr_url=resultado.qr_url,
                validada_en=ahora,
            )
        case TipoResultado.RECHAZADO:
            estado = EstadoNotaCredito.RECHAZADA if trabajo.nota else EstadoFactura.RECHAZADA
            return replace(base, estado=estado, ultimo_error=resultado.detalle())
        case TipoResultado.EN_VALIDACION:
            estado = EstadoNotaCredito.ENVIADA if trabajo.nota else EstadoFactura.ENVIADA
            return replace(
                base,
                estado=estado,
                numero=resultado.numero,
                cufe=resultado.cufe,
                ultimo_error=_EN_VALIDACION,
                proximo_intento=proximo_intento(resultado.tipo, intentos, ahora, max_minutos),
            )
        case _:
            return replace(
                base,
                ultimo_error=resultado.detalle(),
                proximo_intento=proximo_intento(resultado.tipo, intentos, ahora, max_minutos),
            )


async def _avisar_admin(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    conjunto_id: UUID,
    aviso: AvisoInmediato,
) -> None:
    miembros = await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    await notificaciones.notificar(uow, conjunto_id, [m.usuario for m in miembros], aviso)


async def cerrar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    trabajo: TrabajoEnvio,
    resultado: ResultadoEnvio,
    ahora: datetime,
    max_minutos: int,
) -> None:
    cierre = _cierre(trabajo, resultado, ahora, max_minutos)
    factura, nota = trabajo.factura, trabajo.nota
    if nota is None:
        await uow.contabilidad.cerrar_factura(factura.id, cierre)
    else:
        await uow.contabilidad.cerrar_nota_credito(nota.id, cierre)
        if cierre.estado == EstadoNotaCredito.ACEPTADA:
            await uow.contabilidad.anular_factura(factura.id, ahora)
    if resultado.tipo != TipoResultado.RECHAZADO:
        return
    if nota is None and factura.nota_credito is not None:
        # Se pidió anularla mientras la DIAN respondía y la rechazó: nunca fue válida.
        await uow.contabilidad.descartar_nota_credito(factura.nota_credito.id)
        await uow.contabilidad.anular_factura(factura.id, ahora)
        return
    documento = "La nota crédito" if nota else "La factura electrónica"
    await _avisar_admin(
        uow,
        notificaciones,
        factura.conjunto_id,
        AvisoInmediato(
            tipo="FACTURA_ELECTRONICA_RECHAZADA",
            titulo=f"{documento} de {factura.descripcion} fue rechazada",
            cuerpo=resultado.detalle()[:300],
            ruta=_RUTA,
            etiqueta=f"factura-{factura.id}",
        ),
    )


# -- acciones del ADMIN -----------------------------------------------------------------------


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Solo el administrador gestiona las facturas")


async def _factura(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, factura_id: UUID
) -> FacturaElectronica:
    factura = await uow.contabilidad.factura(contexto.conjunto_id, factura_id)
    if factura is None:
        raise NoEncontrado("FACTURA_NO_ENCONTRADA", "La factura no existe")
    return factura


@dataclass(frozen=True, slots=True)
class DatosAdquiriente:
    """Datos del adquiriente tal como los escribe el ADMIN, antes de validarlos."""

    tipo: TipoAdquiriente
    tipo_documento: TipoDocumentoAdquiriente | None
    documento: str | None
    nombre: str | None
    correo: str | None


def adquiriente_corregido(datos: DatosAdquiriente) -> Adquiriente:
    """Valida los datos del adquiriente que el ADMIN corrige antes de reenviar."""
    tipo, tipo_documento, documento, nombre, correo = (
        datos.tipo,
        datos.tipo_documento,
        datos.documento,
        datos.nombre,
        datos.correo,
    )
    if tipo == TipoAdquiriente.CONSUMIDOR_FINAL:
        return Adquiriente(tipo)
    nombre = " ".join((nombre or "").split())
    if tipo == TipoAdquiriente.PERSONA_JURIDICA:
        tipo_documento = TipoDocumentoAdquiriente.NIT
    elif tipo_documento is None:
        raise DatosInvalidos("TIPO_DOCUMENTO_REQUERIDO", "Indica el tipo de documento")
    normalizado = normalizar_documento(tipo_documento, documento or "")
    if normalizado is None:
        raise DatosInvalidos(
            "DOCUMENTO_INVALIDO",
            "El número de documento no es válido"
            + (" (revisa el dígito de verificación)" if "-" in (documento or "") else ""),
        )
    if not nombre or len(nombre) > _NOMBRE_MAXIMO:
        raise DatosInvalidos("NOMBRE_REQUERIDO", "Indica el nombre o la razón social")
    limpio: str | None = None
    if correo and correo.strip():
        try:
            limpio = validate_email(correo.strip(), check_deliverability=False).normalized
        except EmailNotValidError as error:
            raise DatosInvalidos("CORREO_INVALIDO", "El correo no es válido") from error
    return Adquiriente(tipo, tipo_documento, normalizado, nombre, limpio)


async def reenviar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    factura_id: UUID,
    datos: DatosAdquiriente,
    ahora: datetime,
) -> FacturaElectronica:
    """Reenvía una factura rechazada con el adquiriente corregido (referencia nueva)."""
    _exigir_admin(contexto)
    adquiriente = adquiriente_corregido(datos)
    factura = await _factura(uow, contexto, factura_id)
    if factura.estado != EstadoFactura.RECHAZADA:
        raise Conflicto("FACTURA_NO_RECHAZADA", "Solo se reenvía una factura rechazada")
    referencia = referencia_factura(factura.id, factura.reenvios + 1)
    await uow.contabilidad.reenviar_factura(factura.id, adquiriente.a_json(), referencia, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="FACTURA_ELECTRONICA_REENVIADA",
            entidad="factura_electronica",
            entidad_id=str(factura.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"referencia": referencia, "tipoAdquiriente": adquiriente.tipo.value},
        )
    )
    return await _factura(uow, contexto, factura_id)


async def reenviar_nota(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, factura_id: UUID, ahora: datetime
) -> FacturaElectronica:
    _exigir_admin(contexto)
    factura = await _factura(uow, contexto, factura_id)
    nota = factura.nota_credito
    if nota is None or nota.estado != EstadoNotaCredito.RECHAZADA:
        raise Conflicto("NOTA_NO_RECHAZADA", "La factura no tiene una nota crédito rechazada")
    referencia = referencia_nota_credito(nota.id, _reenvios(nota.referencia) + 1)
    await uow.contabilidad.reenviar_nota_credito(nota.id, referencia, ahora)
    return await _factura(uow, contexto, factura_id)


def _reenvios(referencia: str) -> int:
    """Número de reenvíos que lleva una referencia (``TC-NC-<id>[-n]``)."""
    partes = referencia.split("-")
    return int(partes[-1]) if len(partes) > 3 and partes[-1].isdigit() else 0  # noqa: PLR2004


def _motivo(motivo: str) -> str:
    limpio = " ".join(motivo.split())
    if not _MOTIVO_MINIMO <= len(limpio) <= _MOTIVO_MAXIMO:
        raise DatosInvalidos(
            "MOTIVO_REQUERIDO", f"Explica el motivo ({_MOTIVO_MINIMO} a {_MOTIVO_MAXIMO} letras)"
        )
    return limpio


async def anular_factura(
    uow: UnidadDeTrabajo,
    factura: FacturaElectronica,
    motivo: str,
    solicitada_por_id: UUID | None,
    ahora: datetime,
) -> None:
    """Anula ante la DIAN con nota crédito si ya fue enviada; si no, la anula sin enviar."""
    match factura.estado:
        case EstadoFactura.PENDIENTE | EstadoFactura.RECHAZADA:
            # Nunca quedó validada en la DIAN (la rechazada ya se eliminó del proveedor).
            await uow.contabilidad.anular_factura(factura.id, ahora)
        case EstadoFactura.ACEPTADA | EstadoFactura.ENVIADA:
            if factura.nota_credito is not None:
                raise Conflicto("NOTA_CREDITO_EXISTENTE", "La factura ya tiene una nota crédito")
            nota_id = uuid4()
            await uow.contabilidad.crear_nota_credito(
                NuevaNotaCredito(
                    id=nota_id,
                    conjunto_id=factura.conjunto_id,
                    factura_id=factura.id,
                    codigo_correccion=CORRECCION_ANULACION,
                    motivo=motivo,
                    referencia=referencia_nota_credito(nota_id, 0),
                    solicitada_por_id=solicitada_por_id,
                    creada_en=ahora,
                )
            )
        case _:
            raise Conflicto("FACTURA_ANULADA", "La factura ya está anulada")


async def anular(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    factura_id: UUID,
    motivo: str,
    ahora: datetime,
) -> FacturaElectronica:
    _exigir_admin(contexto)
    factura = await _factura(uow, contexto, factura_id)
    if factura.estado == EstadoFactura.ENVIADA:
        raise Conflicto(
            "FACTURA_EN_VALIDACION", "Espera la respuesta de la DIAN antes de anular la factura"
        )
    limpio = _motivo(motivo)
    await anular_factura(uow, factura, limpio, contexto.usuario.id, ahora)
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="FACTURA_ELECTRONICA_ANULADA",
            entidad="factura_electronica",
            entidad_id=str(factura.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos={"motivo": limpio, "estado": factura.estado.value},
        )
    )
    return await _factura(uow, contexto, factura_id)


async def anular_por_origen(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    origen: OrigenFactura,
    origen_id: UUID,
    motivo: str,
    ahora: datetime,
) -> None:
    """Anula la factura de un ingreso que se deshizo (por ejemplo, una reserva cancelada)."""
    factura = await uow.contabilidad.factura_de_origen(conjunto_id, origen, origen_id)
    if factura is None or factura.estado == EstadoFactura.ANULADA:
        return
    if factura.nota_credito is not None:
        return
    await anular_factura(uow, factura, _motivo(motivo), None, ahora)
