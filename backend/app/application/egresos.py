"""Egresos con aprobación del consejo (sección 6.11).

Flujo ordinario:
    BORRADOR (la administración lo registra con la factura o cuenta de cobro del proveedor)
    → PENDIENTE_APROBACION (al enviarlo se fijan la regla y los consejeros que votan)
    → APROBADO o RECHAZADO → PAGADO (con el comprobante y, si lo hay, el débito del extracto).

Regla: si la suma del egreso con los enviados al mismo proveedor en los 30 días anteriores
supera el umbral configurado, deben aprobarlo todos los consejeros (un solo rechazo lo
rechaza); si no, basta la mayoría. La suma evita partir una compra para esquivar el umbral.

Pago urgente: si la configuración lo permite y el valor no supera el tope, la administración
paga primero y el consejo ratifica después (PENDIENTE_RATIFICACION → RATIFICADO o
NO_RATIFICADO). Un egreso no ratificado genera una alerta de control.

Votan los consejeros convocados al enviar que siguen en el consejo; los votos ya emitidos
cuentan aunque quien votó haya salido. Una tarea periódica recuerda a quienes no han votado y
decide las votaciones que quedaron definidas por la salida de un consejero.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from uuid import UUID

from app.application import alertas, presupuesto
from app.application.archivos import PDF_O_IMAGEN, guardar_archivo, url_de
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import MovimientoBancario
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import (
    DecisionVoto,
    EstadoEgreso,
    NaturalezaMovimiento,
    ReglaAprobacion,
    Rol,
    TipoAlertaControl,
)
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, UnidadDeTrabajo
from app.domain.transparencia import (
    CategoriaEgreso,
    DatosEgreso,
    Egreso,
    EnvioEgreso,
    Escrutinio,
    NuevaAlerta,
    NuevoEgreso,
    PagoEgreso,
    VotoEgreso,
    escrutar,
    regla_para,
)

_log = logging.getLogger(__name__)
ROLES_LECTURA = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
DIAS_ACUMULADO = 30
_MAX_DESCRIPCION = 1000
_MAX_COMENTARIO = 1000
_EN_VOTACION = frozenset({EstadoEgreso.PENDIENTE_APROBACION, EstadoEgreso.PENDIENTE_RATIFICACION})
_ANULABLES = frozenset(
    {
        EstadoEgreso.BORRADOR,
        EstadoEgreso.PENDIENTE_APROBACION,
        EstadoEgreso.APROBADO,
        EstadoEgreso.RECHAZADO,
    }
)


@dataclass(frozen=True, slots=True)
class DetalleEgreso:
    egreso: Egreso
    votos: Sequence[VotoEgreso]
    escrutinio: Escrutinio | None
    # Si quien consulta puede votar ahora: consejero convocado que no ha votado.
    puedo_votar: bool


@dataclass(frozen=True, slots=True)
class DatosPago:
    fecha_pago: date
    movimiento_bancario_id: UUID | None
    retenciones: int = 0


# -- utilidades ------------------------------------------------------------------------------


def _exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def _exigir_lectura(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para ver los egresos")


def _texto(valor: str | None, campo: str, maximo: int, obligatorio: bool = True) -> str | None:
    limpio = " ".join((valor or "").split())
    if not limpio:
        if obligatorio:
            raise DatosInvalidos("DATO_REQUERIDO", f"{campo} es obligatorio")
        return None
    if len(limpio) > maximo:
        raise DatosInvalidos("TEXTO_MUY_LARGO", f"{campo} admite máximo {maximo} caracteres")
    return limpio


async def _auditar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    accion: str,
    egreso_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="egreso",
            entidad_id=str(egreso_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )


async def _usuarios(uow: UnidadDeTrabajo, conjunto_id: UUID, rol: Rol) -> list[Usuario]:
    return [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=rol)]


async def _avisar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    egreso: Egreso,
    usuarios: Sequence[Usuario],
    titulo: str,
    cuerpo: str,
) -> None:
    await notificaciones.notificar(
        uow,
        egreso.conjunto_id,
        usuarios,
        AvisoInmediato(
            tipo="EGRESO",
            titulo=titulo,
            cuerpo=cuerpo,
            ruta=f"/egresos/{egreso.id}",
            etiqueta=f"egreso-{egreso.id}",
        ),
    )


def _pesos(valor: int) -> str:
    return f"${valor:,.0f}".replace(",", ".")


def _rotulo(egreso: Egreso) -> str:
    return f"E-{egreso.anio}-{egreso.numero:04d}"


async def _egreso(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, egreso_id: UUID, bloquear: bool = False
) -> Egreso:
    egreso = await uow.egresos.por_id(contexto.conjunto_id, egreso_id, bloquear=bloquear)
    if egreso is None:
        raise NoEncontrado("EGRESO_NO_ENCONTRADO", "El egreso no existe")
    return egreso


async def _guardar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    archivo: tuple[str, bytes],
    max_bytes: int,
) -> UUID:
    nombre, contenido = archivo
    guardado = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        "egresos",
        nombre,
        contenido,
        PDF_O_IMAGEN,
        max_bytes,
        # Soporte contable del egreso: se guarda tal como se recibió.
        conservar_original=True,
    )
    return guardado.id


# -- configuración y categorías --------------------------------------------------------------


async def categorias(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[CategoriaEgreso]:
    _exigir_lectura(contexto)
    return await uow.egresos.categorias(contexto.conjunto_id)


# -- registro y envío ------------------------------------------------------------------------


async def _validar_datos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosEgreso, hoy: date
) -> DatosEgreso:
    conjunto_id = contexto.conjunto_id
    if datos.valor <= 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El valor debe ser mayor que cero")
    if datos.fecha > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha del egreso no puede ser futura")
    categoria = next(
        (c for c in await uow.egresos.categorias(conjunto_id) if c.id == datos.categoria_id),
        None,
    )
    if categoria is None or not categoria.datos.activa:
        raise DatosInvalidos("CATEGORIA_INVALIDA", "La categoría no existe o está inactiva")
    proveedor = await uow.proveedores.por_id(conjunto_id, datos.proveedor_id)
    if proveedor is None or not proveedor.datos.activo:
        raise DatosInvalidos("PROVEEDOR_INVALIDO", "El proveedor no existe o está inactivo")
    if datos.contrato_id is not None:
        contrato = next(
            (c for c in await uow.contratos.listar(conjunto_id) if c.id == datos.contrato_id),
            None,
        )
        if contrato is None or contrato.datos.proveedor_id != datos.proveedor_id:
            raise DatosInvalidos("CONTRATO_INVALIDO", "El contrato no es de ese proveedor")
    return DatosEgreso(
        fecha=datos.fecha,
        categoria_id=datos.categoria_id,
        proveedor_id=datos.proveedor_id,
        contrato_id=datos.contrato_id,
        descripcion=_texto(datos.descripcion, "La descripción", _MAX_DESCRIPCION) or "",
        valor=datos.valor,
        medio_pago=datos.medio_pago,
    )


async def registrar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    datos: DatosEgreso,
    soporte: tuple[str, bytes],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Egreso:
    """La administración registra el egreso en borrador con la factura o cuenta de cobro.
    Si la misma factura ya respalda otro egreso vigente, se alerta al control."""
    _exigir_admin(contexto)
    limpios = await _validar_datos(uow, contexto, datos, hoy)
    soporte_id = await _guardar(uow, almacen, contexto, soporte, max_bytes)
    return await _crear(uow, notificaciones, contexto, limpios, soporte_id, hoy, ahora)


async def registrar_con_soporte(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    datos: DatosEgreso,
    soporte_archivo_id: UUID,
    hoy: date,
    ahora: datetime,
) -> Egreso:
    """Registra el egreso con un soporte ya guardado (el documento radicado por el proveedor)."""
    _exigir_admin(contexto)
    limpios = await _validar_datos(uow, contexto, datos, hoy)
    return await _crear(uow, notificaciones, contexto, limpios, soporte_archivo_id, hoy, ahora)


async def _crear(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    limpios: DatosEgreso,
    soporte_id: UUID,
    hoy: date,
    ahora: datetime,
) -> Egreso:
    egreso = await uow.egresos.crear(
        NuevoEgreso(
            conjunto_id=contexto.conjunto_id,
            datos=limpios,
            soporte_archivo_id=soporte_id,
            registrado_por_id=contexto.usuario.id,
            registrado_en=ahora,
        )
    )
    await _auditar(uow, contexto, "EGRESO_REGISTRADO", egreso.id, {"valor": limpios.valor})
    otros = [
        e
        for e in await uow.egresos.con_soporte(contexto.conjunto_id, egreso.soporte_hash)
        if e.id != egreso.id
    ]
    if otros:
        await alertas.emitir(
            uow,
            notificaciones,
            NuevaAlerta(
                conjunto_id=contexto.conjunto_id,
                tipo=TipoAlertaControl.SOPORTE_DUPLICADO,
                entidad_id=egreso.id,
                descripcion=(
                    f"El egreso {_rotulo(egreso)} usa el mismo soporte que "
                    f"{', '.join(_rotulo(o) for o in otros)}."
                ),
                valor=egreso.datos.valor,
                fecha=hoy,
                creada_en=ahora,
            ),
        )
    return egreso


async def _consejeros(
    uow: UnidadDeTrabajo, conjunto_id: UUID, excluidos: set[UUID]
) -> list[Usuario]:
    """Consejeros que votan el egreso, sin quien lo registró o lo pagó."""
    consejeros = [
        c for c in await _usuarios(uow, conjunto_id, Rol.CONSEJO) if c.id not in excluidos
    ]
    if not consejeros:
        raise Conflicto("SIN_CONSEJO", "El conjunto no tiene consejeros activos para aprobar")
    return consejeros


async def _envio(
    uow: UnidadDeTrabajo,
    egreso: Egreso,
    consejeros: Sequence[Usuario],
    estado: EstadoEgreso,
    motivo_urgencia: str | None,
    ahora: datetime,
) -> EnvioEgreso:
    configuracion = await uow.egresos.configuracion(egreso.conjunto_id)
    # La ventana cubre la fecha del egreso hacia atrás y hacia adelante y, además, todo lo
    # enviado en los últimos días: la fecha la escribe la administración, y una fecha
    # antigua no debe sacar al egreso de la suma por proveedor.
    acumulado = egreso.datos.valor + await uow.egresos.acumulado_proveedor(
        egreso.conjunto_id,
        egreso.datos.proveedor_id,
        egreso.datos.fecha,
        DIAS_ACUMULADO,
        ahora - timedelta(days=DIAS_ACUMULADO),
        egreso.id,
    )
    return EnvioEgreso(
        estado=estado,
        regla=regla_para(acumulado, configuracion.umbral_unanimidad),
        aprobadores=tuple(sorted({c.id for c in consejeros})),
        valor_acumulado=acumulado,
        urgente=motivo_urgencia is not None,
        motivo_urgencia=motivo_urgencia,
        cuando=ahora,
    )


def _texto_regla(envio: EnvioEgreso) -> str:
    return (
        "requiere la aprobación de todos los consejeros"
        if envio.regla == ReglaAprobacion.UNANIMIDAD
        else "se decide por mayoría"
    )


async def enviar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    ahora: datetime,
) -> DetalleEgreso:
    _exigir_admin(contexto)
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.estado != EstadoEgreso.BORRADOR:
        raise Conflicto("ESTADO_INVALIDO", "Solo se envía a aprobación un egreso en borrador")
    consejeros = await _consejeros(uow, egreso.conjunto_id, {egreso.registrado_por_id})
    envio = await _envio(uow, egreso, consejeros, EstadoEgreso.PENDIENTE_APROBACION, None, ahora)
    await uow.egresos.enviar(egreso.conjunto_id, egreso.id, envio)
    await _auditar(
        uow,
        contexto,
        "EGRESO_ENVIADO",
        egreso.id,
        {"regla": str(envio.regla), "acumulado": envio.valor_acumulado},
    )
    await _avisar(
        uow,
        notificaciones,
        egreso,
        consejeros,
        f"Egreso {_rotulo(egreso)} por aprobar",
        f"{egreso.proveedor_nombre}: {_pesos(egreso.datos.valor)}. "
        f"El egreso {_texto_regla(envio)}.",
    )
    return await detalle(uow, contexto, egreso.id)


async def pagar_urgente(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    motivo: str,
    pago: DatosPago,
    comprobante: tuple[str, bytes],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> DetalleEgreso:
    """Pago antes de la aprobación, que el consejo ratifica después."""
    _exigir_admin(contexto)
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.estado != EstadoEgreso.BORRADOR:
        raise Conflicto("ESTADO_INVALIDO", "Solo se paga con urgencia un egreso en borrador")
    configuracion = await uow.egresos.configuracion(egreso.conjunto_id)
    if not configuracion.permite_urgentes:
        raise Conflicto("URGENTES_NO_PERMITIDOS", "El conjunto no permite pagos urgentes")
    if egreso.datos.valor > configuracion.tope_urgente:
        raise Conflicto(
            "SUPERA_TOPE_URGENTE",
            f"Un pago urgente no puede superar {_pesos(configuracion.tope_urgente)}",
        )
    # El tope cubre lo pagado con urgencia al mismo proveedor en la ventana: partir una compra
    # en varios urgentes no lo evade.
    previos = await uow.egresos.urgentes_proveedor(
        egreso.conjunto_id,
        egreso.datos.proveedor_id,
        pago.fecha_pago - timedelta(days=DIAS_ACUMULADO),
        egreso.id,
    )
    if previos and egreso.datos.valor + previos > configuracion.tope_urgente:
        raise Conflicto(
            "SUPERA_TOPE_URGENTE",
            f"Con este pago, los urgentes a {egreso.proveedor_nombre} en {DIAS_ACUMULADO} días "
            f"suman {_pesos(egreso.datos.valor + previos)}; el tope es "
            f"{_pesos(configuracion.tope_urgente)}. Envíalo a aprobación del consejo.",
        )
    motivo_limpio = _texto(motivo, "El motivo de la urgencia", _MAX_DESCRIPCION) or ""
    consejeros = await _consejeros(
        uow, egreso.conjunto_id, {egreso.registrado_por_id, contexto.usuario.id}
    )
    await _registrar_pago(
        uow, almacen, contexto, egreso, EstadoEgreso.BORRADOR, pago, comprobante, max_bytes, hoy,
        ahora,
    )  # fmt: skip
    envio = await _envio(
        uow, egreso, consejeros, EstadoEgreso.PENDIENTE_RATIFICACION, motivo_limpio, ahora
    )
    await uow.egresos.enviar(egreso.conjunto_id, egreso.id, envio)
    await _auditar(
        uow,
        contexto,
        "EGRESO_PAGO_URGENTE",
        egreso.id,
        {"regla": str(envio.regla), "motivo": motivo_limpio},
    )
    await _avisar(
        uow,
        notificaciones,
        egreso,
        consejeros,
        f"Pago urgente {_rotulo(egreso)} por ratificar",
        f"{egreso.proveedor_nombre}: {_pesos(egreso.datos.valor)}. Motivo: {motivo_limpio}",
    )
    await presupuesto.alertar_si_excede(
        uow, notificaciones, egreso.conjunto_id, egreso.id, egreso.datos.categoria_id,
        pago.fecha_pago, ahora,
    )  # fmt: skip
    return await detalle(uow, contexto, egreso.id)


# -- votación --------------------------------------------------------------------------------


def _interesados(egreso: Egreso) -> set[UUID]:
    """Quien registró o pagó el egreso no lo aprueba ni lo ratifica, aunque sea consejero."""
    return {egreso.registrado_por_id} | (
        {egreso.pagado_por_id} if egreso.pagado_por_id is not None else set()
    )


def _sin_interesados(egreso: Egreso, consejeros: Sequence[Usuario]) -> list[Usuario]:
    excluidos = _interesados(egreso)
    return [c for c in consejeros if c.id not in excluidos]


async def _convocados(uow: UnidadDeTrabajo, egreso: Egreso, votaron: set[UUID]) -> set[UUID]:
    """Consejeros que pueden votar el egreso ahora.

    Son los convocados al enviarlo que siguen en el consejo. Si ya no queda ninguno y nadie
    votó (el consejo cambió completo), la votación pasa al consejo vigente: si no, el egreso
    quedaría en votación para siempre.
    """
    activos = {
        u.id
        for u in _sin_interesados(egreso, await _usuarios(uow, egreso.conjunto_id, Rol.CONSEJO))
    }
    convocados = set(egreso.aprobadores_requeridos) & activos
    if not convocados and not votaron:
        return activos
    return convocados


async def _escrutinio(uow: UnidadDeTrabajo, egreso: Egreso) -> tuple[Escrutinio, list[VotoEgreso]]:
    votos = list(await uow.egresos.votos(egreso.id))
    votaron = {v.consejero_id for v in votos}
    habilitados = votaron | await _convocados(uow, egreso, votaron)
    regla = egreso.regla_aprobacion or ReglaAprobacion.MAYORIA
    return escrutar(regla, votos, habilitados), votos


async def _evaluar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    egreso: Egreso,
    hoy: date,
    ahora: datetime,
) -> bool:
    """Cierra la votación si ya está decidida. Devuelve si quedó decidida."""
    if egreso.estado not in _EN_VOTACION:
        return False
    escrutinio, _ = await _escrutinio(uow, egreso)
    if escrutinio.aprobado is None:
        return False
    ratificacion = egreso.estado == EstadoEgreso.PENDIENTE_RATIFICACION
    if ratificacion:
        estado = EstadoEgreso.RATIFICADO if escrutinio.aprobado else EstadoEgreso.NO_RATIFICADO
    else:
        estado = EstadoEgreso.APROBADO if escrutinio.aprobado else EstadoEgreso.RECHAZADO
    await uow.egresos.resolver(egreso.conjunto_id, egreso.id, estado, ahora)
    if estado == EstadoEgreso.RECHAZADO:
        # El documento radicado vuelve a la bandeja: la administración lo devuelve al proveedor
        # con el motivo o lo usa en otro egreso; si no, quedaría «en trámite» para siempre.
        await uow.radicacion.liberar_egreso(egreso.conjunto_id, egreso.id)
    resumen = (
        f"{escrutinio.a_favor} a favor y {escrutinio.en_contra} en contra, de "
        f"{escrutinio.habilitados} consejeros habilitados."
    )
    await _avisar(
        uow,
        notificaciones,
        egreso,
        await _usuarios(uow, egreso.conjunto_id, Rol.ADMIN),
        f"Egreso {_rotulo(egreso)}: {estado.value.replace('_', ' ').lower()}",
        resumen,
    )
    if estado == EstadoEgreso.NO_RATIFICADO:
        await alertas.emitir(
            uow,
            notificaciones,
            NuevaAlerta(
                conjunto_id=egreso.conjunto_id,
                tipo=TipoAlertaControl.EGRESO_NO_RATIFICADO,
                entidad_id=egreso.id,
                descripcion=(
                    f"El consejo no ratificó el pago urgente {_rotulo(egreso)} a "
                    f"{egreso.proveedor_nombre}. {resumen}"
                ),
                valor=egreso.datos.valor,
                fecha=hoy,
                creada_en=ahora,
            ),
        )
    return True


async def votar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    decision: DecisionVoto,
    comentario: str | None,
    hoy: date,
    ahora: datetime,
) -> DetalleEgreso:
    if not contexto.tiene_rol(Rol.CONSEJO):
        raise AccesoDenegado("SOLO_CONSEJO", "Solo los consejeros votan")
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.estado not in _EN_VOTACION:
        raise Conflicto("SIN_VOTACION", "El egreso no está en votación")
    if contexto.usuario.id in _interesados(egreso):
        raise AccesoDenegado(
            "VOTO_INTERESADO", "No puedes votar un egreso que registraste o pagaste"
        )
    votaron = {v.consejero_id for v in await uow.egresos.votos(egreso.id)}
    if contexto.usuario.id not in await _convocados(uow, egreso, votaron):
        raise AccesoDenegado("NO_CONVOCADO", "No estabas en el consejo al enviar este egreso")
    detalle_voto = _texto(comentario, "El comentario", _MAX_COMENTARIO, obligatorio=False)
    if decision == DecisionVoto.RECHAZAR and detalle_voto is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica por qué rechazas el egreso")
    if not await uow.egresos.votar(
        egreso.conjunto_id, egreso.id, contexto.usuario.id, decision, detalle_voto, ahora
    ):
        raise Conflicto("VOTO_REPETIDO", "Ya votaste este egreso")
    await _evaluar(uow, notificaciones, egreso, hoy, ahora)
    return await detalle(uow, contexto, egreso.id)


# -- pago, débitos y anulación ---------------------------------------------------------------


async def _validar_movimiento(
    uow: UnidadDeTrabajo, egreso: Egreso, movimiento_id: UUID, retenciones: int
) -> None:
    movimiento = await uow.extractos.por_id(egreso.conjunto_id, movimiento_id, bloquear=True)
    if movimiento is None:
        raise NoEncontrado("MOVIMIENTO_NO_ENCONTRADO", "El movimiento bancario no existe")
    if movimiento.naturaleza != NaturalezaMovimiento.DEBITO:
        raise Conflicto("MOVIMIENTO_CREDITO", "Un egreso solo se liga a un débito del extracto")
    neto = egreso.datos.valor - retenciones
    if movimiento.valor != neto:
        raise Conflicto(
            "VALOR_NO_COINCIDE",
            f"El débito es de {_pesos(movimiento.valor)} y el egreso, menos retenciones, es de "
            f"{_pesos(neto)}",
        )
    ligado = await uow.egresos.con_movimiento(egreso.conjunto_id, movimiento_id)
    if ligado is not None and ligado.id != egreso.id:
        raise Conflicto("MOVIMIENTO_LIGADO", f"El débito ya está ligado a {_rotulo(ligado)}")


async def _registrar_pago(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    egreso: Egreso,
    estado: EstadoEgreso,
    pago: DatosPago,
    comprobante: tuple[str, bytes],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> None:
    if pago.fecha_pago > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La fecha de pago no puede ser futura")
    if not 0 <= pago.retenciones < egreso.datos.valor:
        raise DatosInvalidos(
            "RETENCIONES_INVALIDAS", "Las retenciones van de cero a menos que el valor del egreso"
        )
    if pago.movimiento_bancario_id is not None:
        await _validar_movimiento(uow, egreso, pago.movimiento_bancario_id, pago.retenciones)
    comprobante_id = await _guardar(uow, almacen, contexto, comprobante, max_bytes)
    await uow.egresos.pagar(
        egreso.conjunto_id,
        egreso.id,
        estado,
        PagoEgreso(
            fecha_pago=pago.fecha_pago,
            comprobante_archivo_id=comprobante_id,
            movimiento_bancario_id=pago.movimiento_bancario_id,
            retenciones=pago.retenciones,
            pagado_por_id=contexto.usuario.id,
            cuando=ahora,
        ),
    )
    if pago.movimiento_bancario_id is not None:
        await uow.extractos.marcar_conciliado(egreso.conjunto_id, pago.movimiento_bancario_id)


async def pagar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    pago: DatosPago,
    comprobante: tuple[str, bytes],
    max_bytes: int,
    hoy: date,
    ahora: datetime,
    zona: tzinfo,
) -> DetalleEgreso:
    _exigir_admin(contexto)
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.estado != EstadoEgreso.APROBADO:
        raise Conflicto("NO_APROBADO", "Solo se paga un egreso aprobado por el consejo")
    # Lo pagado antes de la aprobación es un pago urgente (con tope y ratificación), no uno
    # ordinario: la fecha de pago no puede ser anterior al día en que el consejo aprobó.
    if egreso.resuelto_en is not None:
        aprobado_el = egreso.resuelto_en.astimezone(zona).date()
        if pago.fecha_pago < aprobado_el:
            raise DatosInvalidos(
                "PAGO_ANTES_DE_APROBAR",
                f"El consejo aprobó el egreso el {aprobado_el.isoformat()}; la fecha de pago no "
                "puede ser anterior.",
            )
    await _registrar_pago(
        uow, almacen, contexto, egreso, EstadoEgreso.PAGADO, pago, comprobante, max_bytes, hoy,
        ahora,
    )  # fmt: skip
    await _auditar(
        uow,
        contexto,
        "EGRESO_PAGADO",
        egreso.id,
        {"movimiento": str(pago.movimiento_bancario_id) if pago.movimiento_bancario_id else None},
    )
    await presupuesto.alertar_si_excede(
        uow, notificaciones, egreso.conjunto_id, egreso.id, egreso.datos.categoria_id,
        pago.fecha_pago, ahora,
    )  # fmt: skip
    return await detalle(uow, contexto, egreso.id)


async def ligar_movimiento(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, egreso_id: UUID, movimiento_id: UUID
) -> DetalleEgreso:
    """Liga el débito del extracto a un egreso ya pagado (el extracto llega después)."""
    _exigir_admin(contexto)
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.pagado_en is None or egreso.estado == EstadoEgreso.ANULADO:
        raise Conflicto("NO_PAGADO", "Solo se liga el débito de un egreso pagado")
    if egreso.movimiento_bancario_id is not None:
        raise Conflicto("YA_LIGADO", "El egreso ya tiene su débito ligado")
    await _validar_movimiento(uow, egreso, movimiento_id, egreso.retenciones)
    await uow.egresos.ligar_movimiento(egreso.conjunto_id, egreso.id, movimiento_id)
    await uow.extractos.marcar_conciliado(egreso.conjunto_id, movimiento_id)
    await _auditar(
        uow, contexto, "EGRESO_DEBITO_LIGADO", egreso.id, {"movimiento": str(movimiento_id)}
    )
    return await detalle(uow, contexto, egreso.id)


async def anular(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    motivo: str,
    ahora: datetime,
) -> DetalleEgreso:
    """Un egreso pagado no se anula: el dinero ya salió y queda en el registro."""
    _exigir_admin(contexto)
    egreso = await _egreso(uow, contexto, egreso_id, bloquear=True)
    if egreso.estado not in _ANULABLES:
        raise Conflicto("NO_ANULABLE", "Un egreso pagado o ya anulado no se puede anular")
    motivo_limpio = _texto(motivo, "El motivo", _MAX_DESCRIPCION) or ""
    await uow.egresos.anular(
        egreso.conjunto_id, egreso.id, motivo_limpio, contexto.usuario.id, ahora
    )
    # El documento radicado que lo respaldaba vuelve a la bandeja para devolverlo o reusarlo.
    await uow.radicacion.liberar_egreso(egreso.conjunto_id, egreso.id)
    await _auditar(uow, contexto, "EGRESO_ANULADO", egreso.id, {"motivo": motivo_limpio})
    return await detalle(uow, contexto, egreso.id)


# -- consultas -------------------------------------------------------------------------------


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    estados: frozenset[EstadoEgreso] | None,
    desde: date | None,
    hasta: date | None,
) -> Sequence[Egreso]:
    _exigir_lectura(contexto)
    return await uow.egresos.listar(contexto.conjunto_id, estados=estados, desde=desde, hasta=hasta)


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, egreso_id: UUID
) -> DetalleEgreso:
    _exigir_lectura(contexto)
    egreso = await _egreso(uow, contexto, egreso_id)
    if egreso.estado == EstadoEgreso.BORRADOR:
        return DetalleEgreso(egreso=egreso, votos=(), escrutinio=None, puedo_votar=False)
    escrutinio, votos = await _escrutinio(uow, egreso)
    usuario_id = contexto.usuario.id
    votaron = {v.consejero_id for v in votos}
    puedo_votar = (
        egreso.estado in _EN_VOTACION
        and contexto.tiene_rol(Rol.CONSEJO)
        and usuario_id not in votaron
        and usuario_id in await _convocados(uow, egreso, votaron)
    )
    return DetalleEgreso(egreso=egreso, votos=votos, escrutinio=escrutinio, puedo_votar=puedo_votar)


async def debitos_pendientes(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[MovimientoBancario]:
    """Débitos del extracto que aún no están ligados a un egreso."""
    _exigir_lectura(contexto)
    return await uow.extractos.listar(
        contexto.conjunto_id, solo_pendientes=True, naturaleza=NaturalezaMovimiento.DEBITO
    )


async def url_archivo(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    egreso_id: UUID,
    comprobante: bool,
) -> str:
    _exigir_lectura(contexto)
    egreso = await _egreso(uow, contexto, egreso_id)
    archivo_id = egreso.comprobante_archivo_id if comprobante else egreso.soporte_archivo_id
    if archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "El egreso no tiene comprobante de pago")
    return await url_de(almacen, await uow.archivos.por_id(contexto.conjunto_id, archivo_id))


# -- tarea periódica -------------------------------------------------------------------------


async def _revisar_votacion(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    pendiente: Egreso,
    hoy: date,
    ahora: datetime,
) -> bool:
    """Decide o recuerda la votación de un egreso. Devuelve si envió un recordatorio."""
    egreso = await uow.egresos.por_id(pendiente.conjunto_id, pendiente.id, bloquear=True)
    if egreso is None or await _evaluar(uow, notificaciones, egreso, hoy, ahora):
        return False
    configuracion = await uow.egresos.configuracion(egreso.conjunto_id)
    ultimo = egreso.recordado_en or egreso.enviado_en
    if ultimo is None or ahora - ultimo < timedelta(days=configuracion.dias_recordatorio):
        return False
    votaron = {v.consejero_id for v in await uow.egresos.votos(egreso.id)}
    convocados = await _convocados(uow, egreso, votaron)
    faltan = [
        u
        for u in await _usuarios(uow, egreso.conjunto_id, Rol.CONSEJO)
        if u.id in convocados and u.id not in votaron
    ]
    if not faltan:
        return False
    await _avisar(
        uow,
        notificaciones,
        egreso,
        faltan,
        f"Recordatorio: egreso {_rotulo(egreso)} sin tu voto",
        f"{egreso.proveedor_nombre}: {_pesos(egreso.datos.valor)}.",
    )
    await uow.egresos.marcar_recordado(egreso.id, ahora)
    return True


async def revisar_votaciones(
    uow: UnidadDeTrabajo, notificaciones: ServicioNotificaciones, hoy: date, ahora: datetime
) -> int:
    """Decide las votaciones definidas por la salida de un consejero y recuerda a quienes no
    han votado cada ``dias_recordatorio`` días. Devuelve cuántos recordatorios envió."""
    recordados = 0
    for pendiente in await uow.egresos.en_votacion():
        # Cada egreso en su propio punto de guardado: si uno falla, los demás conservan su
        # decisión y su recordatorio, y la próxima corrida no los vuelve a avisar.
        try:
            async with uow.punto_de_guardado():
                if await _revisar_votacion(uow, notificaciones, pendiente, hoy, ahora):
                    recordados += 1
        except Exception:
            _log.exception("No se pudo revisar la votación del egreso %s", pendiente.id)
    return recordados
