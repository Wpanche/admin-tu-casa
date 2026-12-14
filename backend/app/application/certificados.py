"""Paz y salvo y certificado de deuda (README, sección 6.4).

El residente los solicita; el ADMIN (con MFA) los aprueba y quedan firmados con su nombre,
una fecha de corte, una vigencia y un código público de verificación (QR). Si después se
aprueba un pago con fecha igual o anterior al corte, el certificado se anula y se avisa.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from app.application.avisos import Avisos
from app.application.cartera import (
    certificado_visible,
    exigir_acceso_cartera,
    exigir_admin,
    inicio_visible,
    periodo_visible_desde,
    publicar_cambio,
    unidades_con_finanzas,
)
from app.application.documentos_pdf import codigo_verificacion
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import CertificadoCartera
from app.domain.entidades import ContextoConjunto, EventoAuditoria
from app.domain.enums import (
    ROLES_DE_CONTROL,
    EstadoCertificado,
    Rol,
    TipoCertificado,
    TipoDocumentoGenerado,
)
from app.domain.puertos import AvisoInmediato, Reloj, UnidadDeTrabajo

_NOMBRE = {
    TipoCertificado.PAZ_Y_SALVO: "paz y salvo",
    TipoCertificado.CERTIFICADO_DEUDA: "certificado de deuda",
}

_DOCUMENTO = {
    TipoCertificado.PAZ_Y_SALVO: TipoDocumentoGenerado.PAZ_Y_SALVO,
    TipoCertificado.CERTIFICADO_DEUDA: TipoDocumentoGenerado.CERTIFICADO_DEUDA,
}


async def _saldo(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> int:
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, unidad_id)
    return sum(c.saldo_pendiente for c in cuentas)


async def _por_facturar(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> int:
    """Cargos que la unidad ya debe pero que entran en la próxima cuenta de cobro: parqueadero
    de visitantes cargado a la unidad y multas de convivencia en firme."""
    cargos = await uow.cuentas_cobro.cargos_parqueadero_pendientes(conjunto_id)
    multas = await uow.convivencia.multas_pendientes(conjunto_id)
    return sum(c.valor for c in cargos if c.unidad_id == unidad_id) + sum(
        m.valor for m in multas if m.unidad_id == unidad_id
    )


async def _exigir_paz_y_salvo(uow: UnidadDeTrabajo, conjunto_id: UUID, unidad_id: UUID) -> None:
    if await _saldo(uow, conjunto_id, unidad_id) > 0:
        raise Conflicto(
            "UNIDAD_CON_SALDO",
            "La unidad tiene saldo pendiente; puedes solicitar un certificado de deuda",
        )
    if await _por_facturar(uow, conjunto_id, unidad_id) > 0:
        raise Conflicto(
            "UNIDAD_CON_CARGOS_POR_FACTURAR",
            "La unidad tiene multas o cargos de parqueadero que entran en la próxima cuenta de "
            "cobro; no se puede emitir paz y salvo hasta pagarlos",
        )


async def _exigir_paz_y_salvo_del_arriendo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, unidad_id: UUID
) -> None:
    """El arrendatario no ve las deudas anteriores a su arriendo; si la unidad no tiene paz y
    salvo solo por ellas, se le explica en vez de decirle que tiene un saldo que no ve."""
    desde = await periodo_visible_desde(uow, contexto, unidad_id)
    if desde is None:
        return
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(contexto.conjunto_id, unidad_id)
    visibles = sum(c.saldo_pendiente for c in cuentas if c.periodo >= desde)
    anteriores = sum(c.saldo_pendiente for c in cuentas if c.periodo < desde)
    if visibles == 0 and anteriores > 0:
        raise Conflicto(
            "DEUDA_ANTERIOR_AL_ARRIENDO",
            "Estás al día desde el inicio de tu arriendo, pero la unidad tiene deudas anteriores "
            "a él y no puede recibir paz y salvo. Esas deudas le corresponden al propietario: "
            "pídele que se ponga al día o consulta con la administración",
        )


async def solicitar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    unidad_id: UUID,
    tipo: TipoCertificado,
) -> CertificadoCartera:
    """Solicitan la administración o quien ve las finanzas de la unidad. El consejo, el
    auditor y el revisor fiscal leen los certificados, pero no los piden: no son de su unidad
    y la solicitud llega a la administración como si fueran sus dueños."""
    conjunto_id = contexto.conjunto_id
    if not contexto.tiene_rol(Rol.ADMIN) and unidad_id not in unidades_con_finanzas(contexto):
        if contexto.tiene_rol(*ROLES_DE_CONTROL):
            raise AccesoDenegado(
                "ROL_INSUFICIENTE",
                "Los certificados los solicitan la administración o los residentes de la unidad",
            )
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    if await uow.unidades.por_id(conjunto_id, unidad_id) is None:
        raise NoEncontrado("UNIDAD_NO_ENCONTRADA", "La unidad no existe")
    if tipo == TipoCertificado.PAZ_Y_SALVO:
        if not contexto.tiene_rol(Rol.ADMIN):
            await _exigir_paz_y_salvo_del_arriendo(uow, contexto, unidad_id)
        await _exigir_paz_y_salvo(uow, conjunto_id, unidad_id)
    pendientes = await uow.certificados.listar(
        conjunto_id, frozenset({unidad_id}), EstadoCertificado.SOLICITADO
    )
    if any(c.tipo == tipo for c in pendientes):
        raise Conflicto("SOLICITUD_PENDIENTE", "Ya hay una solicitud pendiente de este tipo")
    certificado = await uow.certificados.crear(
        conjunto_id, unidad_id, tipo, contexto.usuario.id, reloj.ahora()
    )
    await notificaciones.notificar_rol(
        uow,
        conjunto_id,
        Rol.ADMIN,
        AvisoInmediato(
            tipo="CERTIFICADO_SOLICITADO",
            titulo=f"Solicitud de {_NOMBRE[tipo]}",
            cuerpo=f"{certificado.unidad_etiqueta} · {contexto.usuario.nombre_completo}",
            ruta="/admin/cartera?pestana=certificados",
            etiqueta=f"certificado-{certificado.id}",
        ),
    )
    await publicar_cambio(uow, conjunto_id, {unidad_id})
    return certificado


async def _pendiente(
    uow: UnidadDeTrabajo, conjunto_id: UUID, certificado_id: UUID
) -> CertificadoCartera:
    certificado = await uow.certificados.por_id(conjunto_id, certificado_id, bloquear=True)
    if certificado is None:
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "El certificado no existe")
    if certificado.estado != EstadoCertificado.SOLICITADO:
        raise Conflicto("CERTIFICADO_YA_RESUELTO", "La solicitud ya fue resuelta")
    return certificado


async def aprobar(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    hoy: date,
    contexto: ContextoConjunto,
    certificado_id: UUID,
) -> CertificadoCartera:
    """Emite el certificado con corte a hoy y la foto de la cartera a esa fecha."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    certificado = await _pendiente(uow, conjunto_id, certificado_id)
    cuentas = await uow.cuentas_cobro.con_saldo_de_unidad(conjunto_id, certificado.unidad_id)
    saldo = sum(c.saldo_pendiente for c in cuentas)
    if certificado.tipo == TipoCertificado.PAZ_Y_SALVO:
        await _exigir_paz_y_salvo(uow, conjunto_id, certificado.unidad_id)
    configuracion = await uow.configuracion_cartera.obtener(conjunto_id)
    datos: dict[str, object] = {
        "referencia": await uow.cuentas_cobro.referencia_de(conjunto_id, certificado.unidad_id),
        "saldoCapital": sum(c.saldo_capital for c in cuentas),
        "saldoInteres": sum(c.saldo_interes for c in cuentas),
        "saldoTotal": saldo,
        "cuentas": [
            {
                "periodo": c.periodo,
                "vencimiento": c.fecha_vencimiento.isoformat(),
                "capital": c.saldo_capital,
                "interes": c.saldo_interes,
                "saldo": c.saldo_pendiente,
            }
            for c in cuentas
        ],
    }
    ahora = reloj.ahora()
    codigo = codigo_verificacion()
    await uow.certificados.emitir(
        conjunto_id,
        certificado.id,
        hoy,
        datos,
        contexto.usuario.id,
        codigo,
        hoy + timedelta(days=configuracion.vigencia_certificado_dias),
        ahora,
    )
    await uow.documentos_generados.encolar_trabajo(
        conjunto_id, _DOCUMENTO[certificado.tipo], certificado.id, True, ahora
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="EMITIR_CERTIFICADO",
            entidad="certificado_cartera",
            entidad_id=str(certificado.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"tipo": certificado.tipo.value, "fechaCorte": hoy.isoformat(), "codigo": codigo},
        )
    )
    await publicar_cambio(uow, conjunto_id, {certificado.unidad_id})
    return await _recargar(uow, conjunto_id, certificado.id)


async def rechazar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, certificado_id: UUID, motivo: str
) -> CertificadoCartera:
    exigir_admin(contexto)
    limpio = motivo.strip()
    if not limpio:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo del rechazo")
    certificado = await _pendiente(uow, contexto.conjunto_id, certificado_id)
    await uow.certificados.rechazar(
        contexto.conjunto_id, certificado.id, limpio, contexto.usuario.id
    )
    await publicar_cambio(uow, contexto.conjunto_id, {certificado.unidad_id})
    return await _recargar(uow, contexto.conjunto_id, certificado.id)


async def anular(
    uow: UnidadDeTrabajo,
    reloj: Reloj,
    avisos: Avisos,
    contexto: ContextoConjunto,
    certificado_id: UUID,
    motivo: str,
) -> CertificadoCartera:
    exigir_admin(contexto)
    limpio = motivo.strip()
    if not limpio:
        raise DatosInvalidos("MOTIVO_REQUERIDO", "Indica el motivo de la anulación")
    conjunto_id = contexto.conjunto_id
    certificado = await uow.certificados.por_id(conjunto_id, certificado_id, bloquear=True)
    if certificado is None:
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "El certificado no existe")
    if certificado.estado != EstadoCertificado.EMITIDO:
        raise Conflicto("CERTIFICADO_NO_EMITIDO", "Solo se anulan certificados emitidos")
    await uow.certificados.anular(conjunto_id, certificado.id, limpio, reloj.ahora())
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="ANULAR_CERTIFICADO",
            entidad="certificado_cartera",
            entidad_id=str(certificado.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"motivo": limpio},
        )
    )
    anulado = await _recargar(uow, conjunto_id, certificado.id)
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    usuario = await uow.usuarios.por_id(certificado.solicitado_por_id)
    if conjunto is not None and usuario is not None:
        await avisos.certificado_anulado(uow, conjunto, anulado, usuario.email)
    await publicar_cambio(uow, conjunto_id, {certificado.unidad_id})
    return anulado


async def _recargar(
    uow: UnidadDeTrabajo, conjunto_id: UUID, certificado_id: UUID
) -> CertificadoCartera:
    certificado = await uow.certificados.por_id(conjunto_id, certificado_id)
    if certificado is None:
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "El certificado no existe")
    return certificado


async def listar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    estado: EstadoCertificado | None,
) -> list[CertificadoCartera]:
    """El arrendatario y su familiar no ven los certificados que se pidieron antes de su
    arriendo (el certificado de deuda del propietario, por ejemplo)."""
    exigir_acceso_cartera(contexto)
    if contexto.tiene_rol(*ROLES_DE_CONTROL):
        return list(await uow.certificados.listar(contexto.conjunto_id, None, estado))
    unidades = unidades_con_finanzas(contexto)
    desde = {u: await inicio_visible(uow, contexto, u) for u in unidades}
    return [
        c
        for c in await uow.certificados.listar(contexto.conjunto_id, unidades, estado)
        if certificado_visible(c, desde.get(c.unidad_id), contexto.usuario.id)
    ]


async def obtener(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, certificado_id: UUID
) -> CertificadoCartera:
    visibles = await listar(uow, contexto, None)
    certificado = next((c for c in visibles if c.id == certificado_id), None)
    if certificado is None:
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "El certificado no existe")
    return certificado


@dataclass(frozen=True, slots=True)
class Verificacion:
    """Lo que cualquiera ve al escanear el QR: sin datos personales ni valores."""

    codigo: str
    conjunto: str
    unidad: str
    tipo: TipoCertificado
    estado: str
    fecha_corte: date
    emitido: date
    vigente_hasta: date
    firmado_por: str | None
    hash_sha256: str | None
    motivo_anulacion: str | None


async def verificar(uow: UnidadDeTrabajo, hoy: date, codigo: str) -> Verificacion:
    limpio = codigo.strip().upper()
    certificado = await uow.certificados.por_codigo(limpio) if limpio.isalnum() else None
    if (
        certificado is None
        or certificado.fecha_corte is None
        or certificado.emitido_en is None
        or certificado.vigente_hasta is None
    ):
        raise NoEncontrado("CERTIFICADO_NO_ENCONTRADO", "No existe un certificado con ese código")
    conjunto = await uow.conjuntos.por_id(certificado.conjunto_id)
    documento = await uow.documentos_generados.ultimo(
        certificado.conjunto_id, _DOCUMENTO[certificado.tipo], certificado.id
    )
    if certificado.estado == EstadoCertificado.ANULADO:
        estado = "ANULADO"
    elif certificado.vigente(hoy):
        estado = "VIGENTE"
    else:
        estado = "VENCIDO"
    return Verificacion(
        codigo=limpio,
        conjunto=conjunto.nombre if conjunto else "",
        unidad=certificado.unidad_etiqueta,
        tipo=certificado.tipo,
        estado=estado,
        fecha_corte=certificado.fecha_corte,
        emitido=certificado.emitido_en.date(),
        vigente_hasta=certificado.vigente_hasta,
        firmado_por=certificado.firmado_por_nombre,
        hash_sha256=documento.hash_sha256 if documento else None,
        motivo_anulacion=certificado.motivo_anulacion,
    )
