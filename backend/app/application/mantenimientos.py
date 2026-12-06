"""Proveedores, contratos, pólizas y mantenimientos preventivos (sección 6.21).

La administración registra proveedores, contratos (con el documento firmado), pólizas (con la
póliza en PDF), activos y planes de mantenimiento. Al registrar la ejecución de un plan se
programa la siguiente; si el activo exige certificación (ascensores, extintores, gas), la
ejecución debe traer el certificado y su vencimiento.

Alertas (tarea diaria):
    - Pólizas: a 60, 30 y 7 días del vencimiento y al vencer, a la administración y al consejo.
      Una póliza renovada (otra la reemplaza, ``reemplaza_a_id``) deja de alertar y de contar
      en el tablero. La renovación puede conservar el número con otra vigencia.
    - Contratos: una vez, al entrar en la ventana de aviso definida para el contrato.
    - Mantenimientos: a la administración al entrar en la ventana de aviso del plan y al
      consejo si la fecha programada pasa sin ejecución.
  Cada alerta va en su punto de guardado: si una falla, las demás se marcan y se envían.

Cambios a planes y activos: quedan en la auditoría con el valor anterior y el nuevo. Aplazar la
próxima fecha, desactivar un plan o quitarle a un activo la exigencia de certificación pide un
motivo; si el plan aplazado o desactivado ya estaba vencido o dentro de su ventana de aviso, se
avisa al consejo.

El consejo, el auditor y el revisor fiscal consultan todo en modo lectura.
"""

import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import fields, replace
from datetime import date, datetime, timedelta
from uuid import UUID

from app.application.archivos import PDF_O_IMAGEN, SOLO_PDF, guardar_archivo, url_de
from app.application.notificaciones import AvisosDiferidos, Notificador
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.comunidad import (
    ActivoMantenimiento,
    Contrato,
    DatosActivo,
    DatosContrato,
    DatosPlan,
    DatosPoliza,
    DatosProveedor,
    Ejecucion,
    NuevaEjecucion,
    PlanMantenimiento,
    Poliza,
    Proveedor,
)
from app.domain.entidades import ContextoConjunto, EventoAuditoria, Usuario
from app.domain.enums import Rol
from app.domain.puertos import AlmacenArchivos, AvisoInmediato, LimpiadorImagenes, UnidadDeTrabajo

_log = logging.getLogger(__name__)
ROLES_LECTURA = (Rol.ADMIN, Rol.CONSEJO, Rol.AUDITOR, Rol.REVISOR_FISCAL)
UMBRALES_POLIZA = (60, 30, 7, 0)
_NIT = re.compile(r"^[0-9]{5,15}(-[0-9])?$")


def _existe[T](valor: T | None, codigo: str, mensaje: str) -> T:
    if valor is None:
        raise NoEncontrado(codigo, mensaje)
    return valor


def exigir_admin(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")


def exigir_lectura(contexto: ContextoConjunto) -> None:
    if not contexto.tiene_rol(*ROLES_LECTURA):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para esta acción")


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
    entidad: str,
    entidad_id: UUID,
    datos: dict[str, object],
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad=entidad,
            entidad_id=str(entidad_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
            datos=datos,
        )
    )


def _valor_auditable(valor: object) -> object:
    if isinstance(valor, date | UUID):
        return str(valor)
    return valor


def diferencias(anterior: object, nuevo: object) -> dict[str, object]:
    """Campos que cambian entre dos versiones de un dataclass, con el valor anterior y el nuevo
    (para la auditoría)."""
    cambios: dict[str, object] = {}
    for campo in fields(anterior):  # type: ignore[arg-type]
        antes, despues = getattr(anterior, campo.name), getattr(nuevo, campo.name)
        if antes != despues:
            cambios[campo.name] = {
                "anterior": _valor_auditable(antes),
                "nuevo": _valor_auditable(despues),
            }
    return cambios


def _motivo(motivo: str | None, exigido: bool, que: str) -> str | None:
    limpio = _texto(motivo, "El motivo", 1000, obligatorio=False)
    if exigido and limpio is None:
        raise DatosInvalidos("MOTIVO_REQUERIDO", f"Indica el motivo para {que}")
    return limpio


async def _guardar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    carpeta: str,
    archivo: tuple[str, bytes],
    max_bytes: int,
    solo_pdf: bool,
    limpiador: LimpiadorImagenes | None = None,
) -> UUID:
    nombre, contenido = archivo
    guardado = await guardar_archivo(
        uow,
        almacen,
        contexto.conjunto_id,
        contexto.usuario.id,
        carpeta,
        nombre,
        contenido,
        SOLO_PDF if solo_pdf else PDF_O_IMAGEN,
        max_bytes,
        limpiador,
    )
    return guardado.id


async def _url(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, conjunto_id: UUID, archivo_id: UUID | None
) -> str:
    if archivo_id is None:
        raise NoEncontrado("ARCHIVO_NO_ENCONTRADO", "No hay archivo adjunto")
    return await url_de(almacen, await uow.archivos.por_id(conjunto_id, archivo_id))


# -- proveedores -----------------------------------------------------------------------------


def _limpiar_proveedor(datos: DatosProveedor) -> DatosProveedor:
    nit = "".join(datos.nit.split()).replace(".", "")
    if not _NIT.match(nit):
        raise DatosInvalidos("NIT_INVALIDO", "El NIT debe tener entre 5 y 15 dígitos")
    return DatosProveedor(
        nombre=_texto(datos.nombre, "El nombre", 150) or "",
        nit=nit,
        contacto=_texto(datos.contacto, "El contacto", 300, obligatorio=False),
        activo=datos.activo,
    )


async def proveedores(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Proveedor]:
    exigir_lectura(contexto)
    return await uow.proveedores.listar(contexto.conjunto_id)


async def crear_proveedor(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosProveedor
) -> Proveedor:
    exigir_admin(contexto)
    proveedor = await uow.proveedores.crear(contexto.conjunto_id, _limpiar_proveedor(datos))
    await _auditar(
        uow, contexto, "PROVEEDOR_CREADO", "proveedor", proveedor.id, {"nit": proveedor.datos.nit}
    )
    return proveedor


async def actualizar_proveedor(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, proveedor_id: UUID, datos: DatosProveedor
) -> Proveedor:
    exigir_admin(contexto)
    if await uow.proveedores.por_id(contexto.conjunto_id, proveedor_id) is None:
        raise NoEncontrado("PROVEEDOR_NO_ENCONTRADO", "El proveedor no existe")
    await uow.proveedores.actualizar(contexto.conjunto_id, proveedor_id, _limpiar_proveedor(datos))
    await _auditar(uow, contexto, "PROVEEDOR_ACTUALIZADO", "proveedor", proveedor_id, {})
    return _existe(
        await uow.proveedores.por_id(contexto.conjunto_id, proveedor_id),
        "PROVEEDOR_NO_ENCONTRADO",
        "El proveedor no existe",
    )


async def _proveedor_activo(
    uow: UnidadDeTrabajo, conjunto_id: UUID, proveedor_id: UUID | None
) -> None:
    if proveedor_id is None:
        return
    proveedor = await uow.proveedores.por_id(conjunto_id, proveedor_id)
    if proveedor is None or not proveedor.datos.activo:
        raise DatosInvalidos("PROVEEDOR_INVALIDO", "El proveedor no existe o está inactivo")


# -- contratos -------------------------------------------------------------------------------


async def contratos(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Contrato]:
    exigir_lectura(contexto)
    return await uow.contratos.listar(contexto.conjunto_id)


async def crear_contrato(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    datos: DatosContrato,
    documento: tuple[str, bytes],
    max_bytes: int,
) -> Contrato:
    exigir_admin(contexto)
    await _proveedor_activo(uow, contexto.conjunto_id, datos.proveedor_id)
    if datos.fin < datos.inicio:
        raise DatosInvalidos("FECHAS_INVALIDAS", "El fin del contrato debe ser posterior al inicio")
    if not 1 <= datos.dias_alerta <= 365:  # noqa: PLR2004
        raise DatosInvalidos("ALERTA_INVALIDA", "El aviso debe ser de 1 a 365 días antes")
    if datos.valor_mensual is not None and datos.valor_mensual < 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El valor no puede ser negativo")
    limpio = replace(datos, objeto=_texto(datos.objeto, "El objeto", 500) or "")
    archivo_id = await _guardar(
        uow, almacen, contexto, "contratos", documento, max_bytes, solo_pdf=True
    )
    contrato = await uow.contratos.crear(contexto.conjunto_id, limpio, archivo_id)
    await _auditar(
        uow,
        contexto,
        "CONTRATO_REGISTRADO",
        "contrato",
        contrato.id,
        {"proveedor": contrato.proveedor_nombre, "fin": datos.fin.isoformat()},
    )
    return contrato


async def terminar_contrato(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, contrato_id: UUID, ahora: datetime
) -> Contrato:
    exigir_admin(contexto)
    contrato = await uow.contratos.por_id(contexto.conjunto_id, contrato_id)
    if contrato is None:
        raise NoEncontrado("CONTRATO_NO_ENCONTRADO", "El contrato no existe")
    if contrato.terminado_en is not None:
        raise Conflicto("CONTRATO_TERMINADO", "El contrato ya está terminado")
    await uow.contratos.terminar(contexto.conjunto_id, contrato_id, ahora)
    await _auditar(uow, contexto, "CONTRATO_TERMINADO", "contrato", contrato_id, {})
    return _existe(
        await uow.contratos.por_id(contexto.conjunto_id, contrato_id),
        "CONTRATO_NO_ENCONTRADO",
        "El contrato no existe",
    )


async def documento_contrato(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, contrato_id: UUID
) -> str:
    exigir_lectura(contexto)
    contrato = await uow.contratos.por_id(contexto.conjunto_id, contrato_id)
    if contrato is None:
        raise NoEncontrado("CONTRATO_NO_ENCONTRADO", "El contrato no existe")
    return await _url(uow, almacen, contexto.conjunto_id, contrato.documento_archivo_id)


# -- pólizas ---------------------------------------------------------------------------------


async def polizas(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[Poliza]:
    exigir_lectura(contexto)
    return await uow.polizas.listar(contexto.conjunto_id)


async def crear_poliza(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    datos: DatosPoliza,
    documento: tuple[str, bytes],
    max_bytes: int,
) -> Poliza:
    exigir_admin(contexto)
    if datos.vence <= datos.inicio:
        raise DatosInvalidos("FECHAS_INVALIDAS", "El vencimiento debe ser posterior al inicio")
    if datos.valor_asegurado <= 0:
        raise DatosInvalidos("VALOR_INVALIDO", "El valor asegurado debe ser positivo")
    if datos.reemplaza_a_id is not None:
        anterior = await uow.polizas.por_id(
            contexto.conjunto_id, datos.reemplaza_a_id, bloquear=True
        )
        if anterior is None:
            raise DatosInvalidos("POLIZA_INVALIDA", "La póliza que se renueva no existe")
        if anterior.renovada:
            raise Conflicto("POLIZA_YA_RENOVADA", "Esa póliza ya fue renovada")
        if anterior.datos.tipo != datos.tipo:
            raise DatosInvalidos("TIPO_DISTINTO", "La renovación debe ser del mismo tipo de póliza")
        if datos.vence <= anterior.datos.vence:
            raise DatosInvalidos(
                "VIGENCIA_INVALIDA", "La renovación debe vencer después de la póliza que reemplaza"
            )
    limpio = replace(
        datos,
        aseguradora=_texto(datos.aseguradora, "La aseguradora", 150) or "",
        numero=_texto(datos.numero, "El número de póliza", 80) or "",
    )
    archivo_id = await _guardar(uow, almacen, contexto, "polizas", documento, max_bytes, True)
    poliza = await uow.polizas.crear(contexto.conjunto_id, limpio, archivo_id)
    await _auditar(
        uow,
        contexto,
        "POLIZA_RENOVADA" if datos.reemplaza_a_id else "POLIZA_REGISTRADA",
        "poliza",
        poliza.id,
        {
            "tipo": datos.tipo,
            "vence": datos.vence.isoformat(),
            "reemplazaA": str(datos.reemplaza_a_id) if datos.reemplaza_a_id else None,
        },
    )
    return poliza


async def documento_poliza(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, poliza_id: UUID
) -> str:
    exigir_lectura(contexto)
    poliza = await uow.polizas.por_id(contexto.conjunto_id, poliza_id)
    if poliza is None:
        raise NoEncontrado("POLIZA_NO_ENCONTRADA", "La póliza no existe")
    return await _url(uow, almacen, contexto.conjunto_id, poliza.documento_archivo_id)


# -- activos, planes y ejecuciones -------------------------------------------------------------


def _limpiar_activo(datos: DatosActivo) -> DatosActivo:
    return replace(
        datos,
        nombre=_texto(datos.nombre, "El nombre", 150) or "",
        tipo=_texto(datos.tipo, "El tipo", 80) or "",
        ubicacion=_texto(datos.ubicacion, "La ubicación", 150, obligatorio=False),
    )


async def activos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[ActivoMantenimiento]:
    exigir_lectura(contexto)
    return await uow.mantenimiento.activos(contexto.conjunto_id)


async def crear_activo(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosActivo
) -> ActivoMantenimiento:
    exigir_admin(contexto)
    activo = await uow.mantenimiento.crear_activo(contexto.conjunto_id, _limpiar_activo(datos))
    await _auditar(uow, contexto, "ACTIVO_CREADO", "activo_mantenimiento", activo.id, {})
    return activo


async def actualizar_activo(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    activo_id: UUID,
    datos: DatosActivo,
    motivo: str | None = None,
) -> ActivoMantenimiento:
    """Quitar la exigencia de certificación pide motivo; el cambio queda auditado."""
    exigir_admin(contexto)
    anterior = await uow.mantenimiento.activo(contexto.conjunto_id, activo_id)
    if anterior is None:
        raise NoEncontrado("ACTIVO_NO_ENCONTRADO", "El activo no existe")
    limpio = _limpiar_activo(datos)
    detalle = _motivo(
        motivo,
        anterior.datos.requiere_certificacion and not limpio.requiere_certificacion,
        "quitar la exigencia de certificación",
    )
    cambios = diferencias(anterior.datos, limpio)
    await uow.mantenimiento.actualizar_activo(contexto.conjunto_id, activo_id, limpio)
    if cambios:
        await _auditar(
            uow,
            contexto,
            "ACTIVO_ACTUALIZADO",
            "activo_mantenimiento",
            activo_id,
            {"cambios": cambios, "motivo": detalle},
        )
    return _existe(
        await uow.mantenimiento.activo(contexto.conjunto_id, activo_id),
        "ACTIVO_NO_ENCONTRADO",
        "El activo no existe",
    )


async def planes(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> Sequence[PlanMantenimiento]:
    exigir_lectura(contexto)
    return await uow.mantenimiento.planes(contexto.conjunto_id)


async def _validar_plan(uow: UnidadDeTrabajo, conjunto_id: UUID, datos: DatosPlan) -> DatosPlan:
    activo = await uow.mantenimiento.activo(conjunto_id, datos.activo_id)
    if activo is None or not activo.datos.activo:
        raise DatosInvalidos("ACTIVO_INVALIDO", "El activo no existe o está inactivo")
    await _proveedor_activo(uow, conjunto_id, datos.proveedor_id)
    if not 1 <= datos.frecuencia_dias <= 3650:  # noqa: PLR2004
        raise DatosInvalidos("FRECUENCIA_INVALIDA", "La frecuencia debe ser de 1 a 3650 días")
    if not 1 <= datos.dias_alerta <= 365:  # noqa: PLR2004
        raise DatosInvalidos("ALERTA_INVALIDA", "El aviso debe ser de 1 a 365 días antes")
    return replace(datos, actividad=_texto(datos.actividad, "La actividad", 300) or "")


async def crear_plan(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, datos: DatosPlan
) -> PlanMantenimiento:
    exigir_admin(contexto)
    plan = await uow.mantenimiento.crear_plan(
        contexto.conjunto_id, await _validar_plan(uow, contexto.conjunto_id, datos)
    )
    await _auditar(uow, contexto, "PLAN_MANTENIMIENTO_CREADO", "plan_mantenimiento", plan.id, {})
    return plan


def _en_aviso(plan: PlanMantenimiento, hoy: date) -> bool:
    """Si el plan está vencido o dentro de su ventana de aviso."""
    return plan.datos.proxima_fecha - timedelta(days=plan.datos.dias_alerta) <= hoy


async def actualizar_plan(
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    contexto: ContextoConjunto,
    plan_id: UUID,
    datos: DatosPlan,
    motivo: str | None,
    hoy: date,
) -> PlanMantenimiento:
    """Aplazar la próxima fecha o desactivar el plan pide motivo. Si el plan ya estaba vencido
    o en su ventana de aviso, se avisa al consejo. El cambio queda auditado."""
    exigir_admin(contexto)
    anterior = await uow.mantenimiento.plan(contexto.conjunto_id, plan_id, bloquear=True)
    if anterior is None:
        raise NoEncontrado("PLAN_NO_ENCONTRADO", "El plan de mantenimiento no existe")
    nuevo = await _validar_plan(uow, contexto.conjunto_id, datos)
    aplaza = nuevo.proxima_fecha > anterior.datos.proxima_fecha
    desactiva = anterior.datos.activo and not nuevo.activo
    detalle = _motivo(
        motivo,
        aplaza or desactiva,
        "aplazar el mantenimiento" if aplaza else "desactivar el plan",
    )
    cambios = diferencias(anterior.datos, nuevo)
    await uow.mantenimiento.actualizar_plan(contexto.conjunto_id, plan_id, nuevo)
    if cambios:
        await _auditar(
            uow,
            contexto,
            "PLAN_MANTENIMIENTO_ACTUALIZADO",
            "plan_mantenimiento",
            plan_id,
            {"cambios": cambios, "motivo": detalle},
        )
    if (aplaza or desactiva) and anterior.datos.activo and _en_aviso(anterior, hoy):
        programado = anterior.datos.proxima_fecha
        accion = (
            f"se aplazó al {nuevo.proxima_fecha:%d/%m/%Y}" if aplaza else "se desactivó el plan"
        )
        await notificaciones.notificar(
            uow,
            contexto.conjunto_id,
            await _personas(uow, contexto.conjunto_id, Rol.CONSEJO),
            AvisoInmediato(
                tipo="MANTENIMIENTO_APLAZADO",
                titulo="Mantenimiento aplazado" if aplaza else "Plan de mantenimiento desactivado",
                cuerpo=f"{anterior.datos.actividad} · {anterior.activo_nombre}: estaba "
                f"programado para el {programado:%d/%m/%Y} y {accion}. Motivo: {detalle}",
                ruta="/mantenimientos",
                etiqueta=f"plan-{plan_id}",
            ),
        )
    return _existe(
        await uow.mantenimiento.plan(contexto.conjunto_id, plan_id),
        "PLAN_NO_ENCONTRADO",
        "El plan de mantenimiento no existe",
    )


async def registrar_ejecucion(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    limpiador: LimpiadorImagenes,
    contexto: ContextoConjunto,
    plan_id: UUID,
    fecha: date,
    proveedor_id: UUID | None,
    observaciones: str | None,
    soporte: tuple[str, bytes] | None,
    certificado: tuple[str, bytes] | None,
    certificado_vence: date | None,
    max_bytes: int,
    hoy: date,
    ahora: datetime,
) -> Ejecucion:
    """Registra el mantenimiento hecho y programa el siguiente desde la fecha de ejecución."""
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    plan = await uow.mantenimiento.plan(conjunto_id, plan_id, bloquear=True)
    if plan is None:
        raise NoEncontrado("PLAN_NO_ENCONTRADO", "El plan de mantenimiento no existe")
    if fecha > hoy:
        raise DatosInvalidos("FECHA_FUTURA", "La ejecución no puede tener fecha futura")
    activo = await uow.mantenimiento.activo(conjunto_id, plan.datos.activo_id)
    exige = activo is not None and activo.datos.requiere_certificacion
    if exige and (certificado is None or certificado_vence is None):
        raise DatosInvalidos(
            "CERTIFICADO_REQUERIDO",
            "Este activo exige el certificado de la inspección y su fecha de vencimiento",
        )
    if (certificado is None) != (certificado_vence is None):
        raise DatosInvalidos(
            "CERTIFICADO_INCOMPLETO", "Adjunta el certificado junto con su vencimiento"
        )
    if certificado_vence is not None and certificado_vence <= fecha:
        raise DatosInvalidos(
            "VENCIMIENTO_INVALIDO", "El certificado debe vencer después de la ejecución"
        )
    await _proveedor_activo(uow, conjunto_id, proveedor_id)
    # Registrar una ejecución atrasada no debe reprogramar un plan que ya avanzó con otra más
    # reciente.
    es_la_mas_reciente = all(
        e.fecha <= fecha for e in await uow.mantenimiento.ejecuciones(conjunto_id, plan.id)
    )
    soporte_id = (
        await _guardar(
            uow, almacen, contexto, "mantenimientos", soporte, max_bytes, False, limpiador
        )
        if soporte
        else None
    )
    certificado_id = (
        await _guardar(uow, almacen, contexto, "mantenimientos", certificado, max_bytes, True)
        if certificado
        else None
    )
    ejecucion = await uow.mantenimiento.registrar_ejecucion(
        NuevaEjecucion(
            conjunto_id=conjunto_id,
            plan_id=plan.id,
            fecha=fecha,
            proveedor_id=proveedor_id or plan.datos.proveedor_id,
            observaciones=_texto(observaciones, "Las observaciones", 2000, obligatorio=False),
            soporte_archivo_id=soporte_id,
            certificado_archivo_id=certificado_id,
            certificado_vence=certificado_vence,
            registrado_por_id=contexto.usuario.id,
            registrado_en=ahora,
        )
    )
    siguiente = fecha + timedelta(days=plan.datos.frecuencia_dias)
    if certificado_vence is not None:
        siguiente = min(siguiente, certificado_vence)
    if es_la_mas_reciente:
        await uow.mantenimiento.actualizar_plan(
            conjunto_id, plan.id, replace(plan.datos, proxima_fecha=max(siguiente, hoy))
        )
    await _auditar(
        uow,
        contexto,
        "MANTENIMIENTO_EJECUTADO",
        "plan_mantenimiento",
        plan.id,
        {
            "fecha": fecha.isoformat(),
            "siguiente": siguiente.isoformat() if es_la_mas_reciente else None,
        },
    )
    return ejecucion


async def ejecuciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, plan_id: UUID
) -> Sequence[Ejecucion]:
    exigir_lectura(contexto)
    if await uow.mantenimiento.plan(contexto.conjunto_id, plan_id) is None:
        raise NoEncontrado("PLAN_NO_ENCONTRADO", "El plan de mantenimiento no existe")
    return await uow.mantenimiento.ejecuciones(contexto.conjunto_id, plan_id)


async def archivo_ejecucion(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    contexto: ContextoConjunto,
    plan_id: UUID,
    ejecucion_id: UUID,
    certificado: bool,
) -> str:
    ejecucion = next(
        (e for e in await ejecuciones(uow, contexto, plan_id) if e.id == ejecucion_id), None
    )
    if ejecucion is None:
        raise NoEncontrado("EJECUCION_NO_ENCONTRADA", "La ejecución no existe")
    archivo_id = ejecucion.certificado_archivo_id if certificado else ejecucion.soporte_archivo_id
    return await _url(uow, almacen, contexto.conjunto_id, archivo_id)


# -- alertas ---------------------------------------------------------------------------------


async def _personas(uow: UnidadDeTrabajo, conjunto_id: UUID, *roles: Rol) -> list[Usuario]:
    return [m.usuario for rol in roles for m in await uow.membresias.buscar(conjunto_id, rol=rol)]


def umbral_poliza(dias_restantes: int) -> int | None:
    """Umbral de aviso (60, 30, 7 o 0 al vencer) en el que está la póliza, si alguno."""
    vigentes = [u for u in UMBRALES_POLIZA if dias_restantes <= u]
    return vigentes[-1] if vigentes else None


async def _alertar_poliza(
    uow: UnidadDeTrabajo, notificaciones: Notificador, poliza: Poliza, hoy: date
) -> int:
    dias = (poliza.datos.vence - hoy).days
    umbral = umbral_poliza(dias)
    anterior = poliza.ultima_alerta_dias
    if umbral is None or (anterior is not None and umbral >= anterior):
        return 0
    cuerpo = f"La póliza {poliza.datos.numero} de {poliza.datos.aseguradora} " + (
        f"vence el {poliza.datos.vence:%d/%m/%Y} ({dias} días)."
        if dias > 0
        else f"venció el {poliza.datos.vence:%d/%m/%Y}. Renuévala cuanto antes."
    )
    await notificaciones.notificar(
        uow,
        poliza.conjunto_id,
        await _personas(uow, poliza.conjunto_id, Rol.ADMIN, Rol.CONSEJO),
        AvisoInmediato(
            tipo="POLIZA_POR_VENCER",
            titulo="Póliza vencida" if dias <= 0 else "Póliza por vencer",
            cuerpo=cuerpo,
            ruta="/mantenimientos",
            etiqueta=f"poliza-{poliza.id}",
        ),
    )
    await uow.polizas.marcar_alerta(poliza.conjunto_id, poliza.id, umbral)
    return 1


async def _alertar_contrato(
    uow: UnidadDeTrabajo, notificaciones: Notificador, contrato: Contrato, ahora: datetime
) -> int:
    await notificaciones.notificar(
        uow,
        contrato.conjunto_id,
        await _personas(uow, contrato.conjunto_id, Rol.ADMIN),
        AvisoInmediato(
            tipo="CONTRATO_POR_VENCER",
            titulo=f"Contrato por vencer: {contrato.proveedor_nombre}",
            cuerpo=(
                f"El contrato «{contrato.datos.objeto}» vence el "
                f"{contrato.datos.fin:%d/%m/%Y}"
                + (
                    " y se renueva automáticamente."
                    if contrato.datos.renovacion_automatica
                    else ". Decide si se renueva."
                )
            ),
            ruta="/mantenimientos",
            etiqueta=f"contrato-{contrato.id}",
        ),
    )
    await uow.contratos.marcar_alerta(contrato.conjunto_id, contrato.id, ahora)
    return 1


async def _cada_uno[T](
    uow: UnidadDeTrabajo,
    notificaciones: Notificador,
    items: Sequence[T],
    alertar: Callable[[Notificador, T], Awaitable[int]],
    que: str,
) -> int:
    """Alerta cada ítem en su punto de guardado (si falla, se registra y se sigue con los
    demás) y entrega sus avisos solo si quedó marcado."""
    enviados = 0
    for item in items:
        avisos = AvisosDiferidos()
        try:
            async with uow.punto_de_guardado():
                n = await alertar(avisos, item)
        except Exception:
            _log.exception("No se pudo enviar la alerta de %s %s", que, getattr(item, "id", ""))
            continue
        enviados += n
        await avisos.entregar(uow, notificaciones)
    return enviados


async def alertar_vencimientos(
    uow: UnidadDeTrabajo, notificaciones: Notificador, hoy: date, ahora: datetime
) -> int:
    """Tarea diaria: avisos de pólizas, contratos y mantenimientos. Devuelve cuántos envió."""
    enviados = await _cada_uno(
        uow,
        notificaciones,
        await uow.polizas.vigentes_o_recientes(hoy),
        lambda avisos, poliza: _alertar_poliza(uow, avisos, poliza, hoy),
        "la póliza",
    )
    enviados += await _cada_uno(
        uow,
        notificaciones,
        await uow.contratos.por_alertar(hoy),
        lambda avisos, contrato: _alertar_contrato(uow, avisos, contrato, ahora),
        "el contrato",
    )
    enviados += await _cada_uno(
        uow,
        notificaciones,
        await uow.mantenimiento.por_alertar(hoy),
        lambda avisos, plan: _alertar_plan(uow, avisos, plan, hoy),
        "el plan",
    )
    return enviados


async def _alertar_plan(
    uow: UnidadDeTrabajo, notificaciones: Notificador, plan: PlanMantenimiento, hoy: date
) -> int:
    enviados = 0
    proxima = plan.datos.proxima_fecha
    admin_para, consejo_para = plan.alerta_admin_para, plan.alerta_consejo_para
    descripcion = f"{plan.datos.actividad} · {plan.activo_nombre}"
    if admin_para != proxima and proxima - timedelta(days=plan.datos.dias_alerta) <= hoy:
        await notificaciones.notificar(
            uow,
            plan.conjunto_id,
            await _personas(uow, plan.conjunto_id, Rol.ADMIN),
            AvisoInmediato(
                tipo="MANTENIMIENTO_PROGRAMADO",
                titulo="Mantenimiento programado",
                cuerpo=f"{descripcion}: programado para el {proxima:%d/%m/%Y}.",
                ruta="/mantenimientos",
                etiqueta=f"plan-{plan.id}",
            ),
        )
        admin_para = proxima
        enviados += 1
    if consejo_para != proxima and proxima < hoy:
        await notificaciones.notificar(
            uow,
            plan.conjunto_id,
            await _personas(uow, plan.conjunto_id, Rol.ADMIN, Rol.CONSEJO),
            AvisoInmediato(
                tipo="MANTENIMIENTO_VENCIDO",
                titulo="Mantenimiento vencido",
                cuerpo=f"{descripcion}: estaba programado para el {proxima:%d/%m/%Y} y no "
                "se ha registrado su ejecución.",
                ruta="/mantenimientos",
                etiqueta=f"plan-{plan.id}",
            ),
        )
        consejo_para = proxima
        enviados += 1
    await uow.mantenimiento.marcar_alerta(plan.conjunto_id, plan.id, admin_para, consejo_para)
    return enviados
