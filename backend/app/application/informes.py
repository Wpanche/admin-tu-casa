"""Informes de transparencia para los propietarios (sección 6.14).

Cada mes cerrado se publica un informe con cifras agregadas: lo facturado y lo recaudado, la
cartera vencida (total y número de unidades, sin decir cuáles), lo pagado por categoría de
egreso frente al presupuesto, cómo se aprobaron los egresos, y la actividad de control
(alertas, hallazgos, turnos de los propietarios auditores). No contiene nombres, documentos
ni unidades. Los hallazgos que el auditor publicó a los propietarios aparecen con su título.

El informe mensual del mes anterior se publica desde el primer día del mes siguiente (la tarea
diaria lo publica mientras falte); el anual, para la
asamblea, lo genera la administración cuando el año ya cerró. Un periodo se publica una vez:
sus cifras no se modifican. El PDF se envía por correo a los propietarios.

Ven los informes los propietarios y los órganos de control; los arrendatarios y los
familiares, no.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TypeGuard
from uuid import UUID

from app.application.documentos_pdf import Contenido, ServicioDocumentos
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.cartera import fin_de_mes, inicio_periodo, periodo_de
from app.domain.entidades import Conjunto, ContextoConjunto
from app.domain.enums import (
    EtapaConjunto,
    Rol,
    TipoDocumentoGenerado,
    TipoInforme,
    TipoResidente,
)
from app.domain.fraude import HabilitacionIA
from app.domain.puertos import UnidadDeTrabajo
from app.domain.transparencia import InformeTransparencia, ve_informes

_log = logging.getLogger(__name__)

_MENSUAL = re.compile(r"^(20[0-9]{2})-(0[1-9]|1[0-2])$")
_ANUAL = re.compile(r"^20[0-9]{2}$")
_MESES_DEL_ANIO = 12
_CENTESIMAS = Decimal("0.01")


def _exigir_lectura(contexto: ContextoConjunto) -> None:
    if not ve_informes(contexto):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Los informes son para los propietarios")


def _porcentaje(parte: int, total: int) -> str | None:
    if not total:
        return None
    return str((Decimal(parte) * 100 / Decimal(total)).quantize(_CENTESIMAS))


def rango_de(tipo: TipoInforme, periodo: str, hoy: date) -> tuple[date, date]:
    """Rango de un periodo ya cerrado (un mes, o un año para el informe de asamblea)."""
    if tipo == TipoInforme.MENSUAL:
        if not _MENSUAL.match(periodo):
            raise DatosInvalidos("PERIODO_INVALIDO", "El periodo mensual es AAAA-MM")
        desde = inicio_periodo(periodo)
        hasta = fin_de_mes(desde)
    else:
        if not _ANUAL.match(periodo):
            raise DatosInvalidos("PERIODO_INVALIDO", "El periodo anual es AAAA")
        desde = date(int(periodo), 1, 1)
        hasta = date(int(periodo), 12, 31)
    if hasta >= hoy:
        raise DatosInvalidos("PERIODO_ABIERTO", "Solo se publican periodos ya cerrados")
    return desde, hasta


def _meses(tipo: TipoInforme, desde: date) -> list[str]:
    if tipo == TipoInforme.MENSUAL:
        return [periodo_de(desde)]
    return [f"{desde.year}-{mes:02d}" for mes in range(1, _MESES_DEL_ANIO + 1)]


async def calcular_datos(
    uow: UnidadDeTrabajo, conjunto_id: UUID, tipo: TipoInforme, desde: date, hasta: date
) -> dict[str, object]:
    """Cifras agregadas del periodo; nada identifica a una persona ni a una unidad."""
    recaudo = []
    for mes in _meses(tipo, desde):
        r = await uow.cuentas_cobro.recaudo_periodo(conjunto_id, mes)
        recaudo.append({"periodo": mes, "facturado": r.facturado, "recaudado": r.recaudado})
    facturado = sum(int(str(r["facturado"])) for r in recaudo)
    recaudado = sum(int(str(r["recaudado"])) for r in recaudo)
    morosos = await uow.cuentas_cobro.morosos(conjunto_id, hasta)
    # Las unidades no guardan la fecha en que se dieron de baja: se cuentan las activas hoy.
    unidades = [u for u in await uow.unidades.listar(conjunto_id) if u.activa]
    canales = await uow.pagos_cuota.totales_por_canal(conjunto_id, desde, hasta)
    ejecucion = await uow.informes.ejecucion_egresos(conjunto_id, desde, hasta)
    control = await uow.informes.resumen_control(conjunto_id, desde, hasta)
    habilitacion_ia = await uow.fraude.habilitacion(conjunto_id)
    control_datos: dict[str, object] = {
        "alertas": dict(control.alertas),
        "hallazgos": dict(control.hallazgos),
        "hallazgosPublicados": [
            {
                "numero": h.numero,
                "titulo": h.titulo,
                "severidad": h.severidad.value,
                "estado": h.estado.value,
            }
            for h in control.publicados
        ],
        "turnosAuditoria": dict(control.turnos),
    }
    # Vigilancia antifraude: el resumen solo existe si está encendida y estuvo activa en el
    # periodo; apagada, el informe no la menciona. Las señales descartadas no se detallan.
    if _encendida(habilitacion_ia) and habilitacion_ia.habilitada_en.date() <= hasta:
        senales = await uow.fraude.resumen(conjunto_id, desde, hasta)
        control_datos[_CLAVE_VIGILANCIA] = {
            "senalesRevisadas": senales.revisadas,
            "senalesConvertidas": senales.convertidas,
        }
    return {
        "desde": desde.isoformat(),
        "hasta": hasta.isoformat(),
        "recaudo": {
            "facturado": facturado,
            "recaudado": recaudado,
            "porcentaje": _porcentaje(recaudado, facturado),
            "meses": recaudo if tipo == TipoInforme.ANUAL_ASAMBLEA else [],
            "canales": [
                {"canal": c.canal.value, "pagos": c.pagos, "total": c.total} for c in canales
            ],
        },
        "cartera": {
            "vencida": sum(m.saldo_vencido for m in morosos),
            "unidadesEnMora": len(morosos),
            "unidades": len(unidades),
            # El saldo al cierre del periodo, no el de hoy: el informe no cambia con el tiempo.
            "fondoImprevistos": await uow.fondo.saldo_al(conjunto_id, hasta),
        },
        "egresos": {
            "total": sum(e.pagado for e in ejecucion),
            "categorias": [
                {
                    "categoria": e.categoria,
                    "pagado": e.pagado,
                    "egresos": e.egresos,
                    "presupuestoAnual": e.presupuesto_anual,
                    "ejecucion": (
                        _porcentaje(e.pagado, e.presupuesto_anual) if e.presupuesto_anual else None
                    ),
                }
                for e in ejecucion
            ],
            "aprobacion": dict(control.egresos_aprobacion),
        },
        "control": control_datos,
    }


_CLAVE_VIGILANCIA = "revisionFraude"


def _encendida(habilitacion: HabilitacionIA | None) -> TypeGuard[HabilitacionIA]:
    """Con el complemento apagado, ningún informe lo menciona."""
    return habilitacion is not None and habilitacion.habilitada


async def _sin_vigilancia_si_apagada(
    uow: UnidadDeTrabajo, conjunto_id: UUID, informes: Sequence[InformeTransparencia]
) -> list[InformeTransparencia]:
    """Los informes guardados cuando estaba encendida tampoco la muestran si ahora está
    apagada."""
    if _encendida(await uow.fraude.habilitacion(conjunto_id)):
        return list(informes)
    resultado = []
    for informe in informes:
        control = informe.datos.get("control")
        if isinstance(control, dict) and _CLAVE_VIGILANCIA in control:
            limpio = {k: v for k, v in control.items() if k != _CLAVE_VIGILANCIA}
            resultado.append(replace(informe, datos={**informe.datos, "control": limpio}))
        else:
            resultado.append(informe)
    return resultado


async def _correos_propietarios(uow: UnidadDeTrabajo, conjunto_id: UUID, hoy: date) -> list[str]:
    return sorted(
        {
            m.usuario.email
            for m in await uow.membresias.miembros(conjunto_id)
            if m.membresia.activo
            and m.membresia.rol == Rol.RESIDENT
            and m.membresia.tipo_residente == TipoResidente.PROPIETARIO
            and m.membresia.fecha_inicio <= hoy
            and (m.membresia.fecha_fin is None or m.membresia.fecha_fin >= hoy)
        }
    )


def _titulo(tipo: TipoInforme, periodo: str) -> str:
    if tipo == TipoInforme.MENSUAL:
        return f"Informe de transparencia {periodo}"
    return f"Informe anual de transparencia {periodo} para la asamblea"


async def publicar(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    conjunto: Conjunto,
    tipo: TipoInforme,
    periodo: str,
    ahora: datetime,
    hoy: date,
) -> InformeTransparencia | None:
    """Publica el informe del periodo, genera su PDF y lo envía a los propietarios. Devuelve
    ``None`` si el periodo ya estaba publicado."""
    desde, hasta = rango_de(tipo, periodo, hoy)
    if await uow.informes.existe(conjunto.id, tipo, periodo):
        return None
    datos = await calcular_datos(uow, conjunto.id, tipo, desde, hasta)
    informe = await uow.informes.crear(conjunto.id, tipo, periodo, datos, ahora)
    if informe is None:
        return None
    titulo = _titulo(tipo, periodo)
    destinatarios = tuple(await _correos_propietarios(uow, conjunto.id, hoy))
    await servicio.generar(
        uow,
        conjunto,
        TipoDocumentoGenerado.INFORME_TRANSPARENCIA,
        informe.id,
        Contenido(
            nombre_archivo=f"informe-transparencia-{periodo}.pdf",
            datos={"titulo": titulo, "tipo": tipo.value, "periodo": periodo, **datos},
            destinatarios=destinatarios,
            asunto=titulo,
            cuerpo=(
                f"Adjuntamos el {titulo[0].lower()}{titulo[1:]}: cifras de recaudo, egresos y "
                f"control del conjunto.\n\nConsúltalo también en {servicio.url_app}/transparencia"
            ),
        ),
        enviar_correo=True,
    )
    if not destinatarios:
        return informe
    await uow.informes.marcar_enviado(informe.id)
    return replace(informe, enviado_a_propietarios=True)


async def generar(
    uow: UnidadDeTrabajo,
    servicio: ServicioDocumentos,
    contexto: ContextoConjunto,
    tipo: TipoInforme,
    periodo: str,
    ahora: datetime,
    hoy: date,
) -> InformeTransparencia:
    """La administración publica un informe que falta (el anual de asamblea, o un mes que la
    tarea automática no alcanzó a cubrir)."""
    if not contexto.tiene_rol(Rol.ADMIN):
        raise AccesoDenegado("ROL_INSUFICIENTE", "Acción reservada a la administración")
    conjunto = await uow.conjuntos.por_id(contexto.conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    informe = await publicar(uow, servicio, conjunto, tipo, periodo, ahora, hoy)
    if informe is None:
        raise Conflicto("INFORME_YA_PUBLICADO", "El informe de ese periodo ya fue publicado")
    return informe


async def listar(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[InformeTransparencia]:
    _exigir_lectura(contexto)
    return await _sin_vigilancia_si_apagada(
        uow, contexto.conjunto_id, await uow.informes.listar(contexto.conjunto_id)
    )


async def detalle(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, informe_id: UUID
) -> InformeTransparencia:
    _exigir_lectura(contexto)
    informe = await uow.informes.por_id(contexto.conjunto_id, informe_id)
    if informe is None:
        raise NoEncontrado("INFORME_NO_ENCONTRADO", "El informe no existe")
    (visible,) = await _sin_vigilancia_si_apagada(uow, contexto.conjunto_id, [informe])
    return visible


async def publicar_mensuales(
    uow: UnidadDeTrabajo, servicio: ServicioDocumentos, ahora: datetime, hoy: date
) -> int:
    """Tarea periódica: publica el informe del mes anterior de cada conjunto en operación que
    aún no lo tenga. Corre todos los días, así que un día en que la tarea no corrió o un
    conjunto que falló se recuperan en la siguiente corrida (``publicar`` no duplica). Cada
    conjunto va en su propio punto de guardado: si uno falla, los demás se publican."""
    periodo = periodo_de(hoy.replace(day=1) - timedelta(days=1))
    publicados = 0
    for conjunto in await uow.conjuntos.activos():
        if conjunto.etapa != EtapaConjunto.EN_OPERACION or not conjunto.activo:
            continue
        try:
            async with uow.punto_de_guardado():
                informe = await publicar(
                    uow, servicio, conjunto, TipoInforme.MENSUAL, periodo, ahora, hoy
                )
            publicados += informe is not None
        except Exception:
            _log.exception(
                "No se pudo publicar el informe %s del conjunto %s", periodo, conjunto.id
            )
    return publicados
