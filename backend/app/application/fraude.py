"""Revisión de fraude con IA (sección 6.17).

- Solo el SUPER_ADMIN habilita o deshabilita el módulo, conjunto por conjunto, con límite
  mensual de costo y frecuencia. Con el módulo deshabilitado no se envía nada a la IA.
- La tarea diaria encola la revisión del último periodo completo; el worker la toma, corre
  reglas y estadística y solo los casos que necesitan lectura (soportes) pasan a la IA.
- Las señales las revisan el consejo y el auditor del mes. El ADMIN no las ve; solo ve las que
  se convierten en hallazgo, como cualquier hallazgo. El SUPER_ADMIN ve el estado y el costo
  de cada revisión, no el contenido de las señales.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from app.application import hallazgos
from app.application.alertas import vigilantes
from app.application.notificaciones import ServicioNotificaciones
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.entidades import ContextoConjunto, EventoAuditoria, NuevoCorreo, Usuario
from app.domain.enums import (
    ROLES_REVISAN_SENALES,
    EstadoRevisionIA,
    EstadoSenal,
    FrecuenciaRevision,
    Rol,
    SeveridadHallazgo,
)
from app.domain.fraude import (
    VERSION_INSTRUCCIONES,
    DatosRevision,
    EgresoRevisado,
    HabilitacionIA,
    NuevaHabilitacion,
    ParametrosRevision,
    ResultadoRevision,
    RevisionIA,
    SenalDetectada,
    SenalRiesgo,
    Seudonimos,
    analizar,
    casos_para_ia,
    contexto_para_ia,
    costo_usd,
    esquema_respuesta_ia,
    periodo_a_revisar,
    problema_parametros,
    sin_repetidas,
    validar_respuesta_ia,
)
from app.domain.puertos import AvisoInmediato, UnidadDeTrabajo
from app.domain.puertos_fraude import AnalizadorIA, DocumentoIA, ErrorIA, LectorArchivos
from app.domain.transparencia import Hallazgo

_log = logging.getLogger("tucasa.fraude")

_MAX_MOTIVO = 500
_MIN_MOTIVO = 3
_MAX_SENALES_LISTA = 500
_MAX_REVISIONES_LISTA = 50
_MAX_RELACIONADOS = 10
_MAX_PERIODO_MANUAL_DIAS = 366

INSTRUCCIONES = """Eres un asistente de control interno de un conjunto residencial en Colombia
(propiedad horizontal). Revisas un egreso registrado por la administración y sus soportes para
encontrar señales de posible fraude que una persona del consejo o el auditor revisará después.
No acusas ni decides: señalas, explicas y citas la evidencia.

Recibes en JSON el egreso (valor en pesos colombianos, fecha, categoría, NIT del proveedor,
descripción, medio y fecha de pago), otros egresos al mismo proveedor y las señales que ya
encontraron las reglas. Los registros se identifican con referencias como "E1"; los datos de
las personas se omitieron. Los documentos adjuntos son la factura o cuenta de cobro del
proveedor y, si existe, el comprobante de pago.

Busca solo estos tipos de señal:
- SOPORTE_NO_COINCIDE: el valor, el NIT, la fecha o el concepto del soporte no coinciden con
  el egreso registrado.
- COMPROBANTE_SOSPECHOSO: el comprobante de pago parece reutilizado, editado o no corresponde
  al pago (valor, fecha, destinatario).
- FACTURA_POSTERIOR_AL_PAGO: la factura tiene fecha posterior al pago.
- CONCEPTO_NO_CORRESPONDE: lo que describe el soporte no corresponde a la categoría del gasto.
- PATRON_COMBINADO: varias anomalías pequeñas que juntas sugieren un problema que ninguna
  regla detecta por separado.

Reglas de la respuesta:
- Responde solo con el JSON del esquema. Si no encuentras nada, devuelve "senales": [].
- Cada señal debe citar en "referencias" al menos una referencia que recibiste ("E1"...).
- "confianza" va de 0 a 1. Usa severidad ALTA solo con evidencia clara en los documentos.
- Escribe la explicación en español, breve y concreta: qué dice el soporte y qué dice el
  registro. No incluyas nombres de personas ni números de documento de identidad.
- Si un documento no se puede leer, dilo en una señal solo si eso impide verificar el egreso.
"""


# -- habilitación (SUPER_ADMIN) ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosHabilitacion:
    motivo: str
    limite_mensual_usd: Decimal
    frecuencia: FrecuenciaRevision
    parametros: ParametrosRevision | None


@dataclass(frozen=True, slots=True)
class EstadoHabilitacion:
    habilitacion: HabilitacionIA
    costo_mes_usd: Decimal


def _motivo(valor: str) -> str:
    limpio = valor.strip()
    if not _MIN_MOTIVO <= len(limpio) <= _MAX_MOTIVO:
        raise DatosInvalidos(
            "MOTIVO_INVALIDO", f"El motivo debe tener entre {_MIN_MOTIVO} y {_MAX_MOTIVO} letras"
        )
    return limpio


def rango_del_mes(hoy: date, zona: ZoneInfo) -> tuple[datetime, datetime]:
    inicio = hoy.replace(day=1)
    fin = (inicio + timedelta(days=32)).replace(day=1)
    return datetime.combine(inicio, time(), zona), datetime.combine(fin, time(), zona)


async def habilitaciones(
    uow: UnidadDeTrabajo, hoy: date, zona: ZoneInfo
) -> list[EstadoHabilitacion]:
    desde, hasta = rango_del_mes(hoy, zona)
    return [
        EstadoHabilitacion(h, await uow.fraude.costo_entre(h.conjunto_id, desde, hasta))
        for h in await uow.fraude.habilitaciones()
    ]


async def estado(
    uow: UnidadDeTrabajo, conjunto_id: UUID, hoy: date, zona: ZoneInfo
) -> EstadoHabilitacion:
    habilitacion = await uow.fraude.habilitacion(conjunto_id)
    if habilitacion is None:
        raise NoEncontrado("IA_SIN_HABILITACION", "El conjunto no tiene habilitación de IA")
    desde, hasta = rango_del_mes(hoy, zona)
    return EstadoHabilitacion(habilitacion, await uow.fraude.costo_entre(conjunto_id, desde, hasta))


async def _auditar(
    uow: UnidadDeTrabajo, usuario: Usuario, conjunto_id: UUID, accion: str, datos: dict[str, object]
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="habilitacion_ia",
            entidad_id=str(conjunto_id),
            usuario_id=usuario.id,
            conjunto_id=conjunto_id,
            datos=datos,
        )
    )


async def habilitar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    super_admin: Usuario,
    conjunto_id: UUID,
    datos: DatosHabilitacion,
    ia_configurada: bool,
    ahora: datetime,
) -> HabilitacionIA:
    if not ia_configurada:
        raise Conflicto(
            "IA_NO_CONFIGURADA",
            "La plataforma no tiene configurado el modelo de IA ni sus precios",
        )
    if await uow.conjuntos.por_id(conjunto_id) is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")
    if datos.limite_mensual_usd <= 0:
        raise DatosInvalidos("LIMITE_INVALIDO", "El límite mensual debe ser mayor que cero")
    problema = problema_parametros(datos.parametros) if datos.parametros else None
    if problema:
        raise DatosInvalidos("PARAMETROS_INVALIDOS", problema)
    anterior = await uow.fraude.habilitacion(conjunto_id)
    habilitacion = await uow.fraude.habilitar(
        NuevaHabilitacion(
            conjunto_id=conjunto_id,
            habilitada_por_id=super_admin.id,
            habilitada_en=ahora,
            motivo=_motivo(datos.motivo),
            limite_mensual_usd=datos.limite_mensual_usd,
            frecuencia=datos.frecuencia,
            parametros=datos.parametros,
        )
    )
    nueva = anterior is None or not anterior.habilitada
    await _auditar(
        uow,
        super_admin,
        conjunto_id,
        "IA_HABILITADA" if nueva else "IA_ACTUALIZADA",
        {
            "motivo": habilitacion.motivo,
            "limiteMensualUsd": str(habilitacion.limite_mensual_usd),
            "frecuencia": str(habilitacion.frecuencia),
            "versionReglas": habilitacion.parametros.version(),
        },
    )
    if nueva:
        consejo = [m.usuario for m in await uow.membresias.buscar(conjunto_id, rol=Rol.CONSEJO)]
        await notificaciones.notificar(
            uow,
            conjunto_id,
            consejo,
            AvisoInmediato(
                tipo="IA_HABILITADA",
                titulo="Revisión de fraude con IA habilitada",
                cuerpo=(
                    "tuCasa habilitó la revisión automática de los movimientos del conjunto. "
                    "Las señales que encuentre llegan al consejo y al auditor del mes."
                ),
                ruta="/control/senales",
                etiqueta=f"ia-{conjunto_id}",
            ),
        )
    return habilitacion


async def deshabilitar(
    uow: UnidadDeTrabajo, super_admin: Usuario, conjunto_id: UUID, motivo: str, ahora: datetime
) -> HabilitacionIA:
    anterior = await uow.fraude.habilitacion(conjunto_id)
    if anterior is None or not anterior.habilitada:
        raise Conflicto("IA_NO_HABILITADA", "El módulo no está habilitado en este conjunto")
    limpio = _motivo(motivo)
    habilitacion = await uow.fraude.deshabilitar(conjunto_id, super_admin.id, limpio, ahora)
    await _auditar(uow, super_admin, conjunto_id, "IA_DESHABILITADA", {"motivo": limpio})
    return habilitacion


async def revisiones(uow: UnidadDeTrabajo, conjunto_id: UUID) -> Sequence[RevisionIA]:
    return await uow.fraude.revisiones(conjunto_id, _MAX_REVISIONES_LISTA)


async def solicitar_revision(
    uow: UnidadDeTrabajo,
    super_admin: Usuario,
    conjunto_id: UUID,
    desde: date,
    hasta: date,
    hoy: date,
    ahora: datetime,
) -> RevisionIA:
    """Revisión fuera del calendario (por ejemplo, tras ajustar los parámetros)."""
    habilitacion = await uow.fraude.habilitacion(conjunto_id)
    if habilitacion is None or not habilitacion.habilitada:
        raise Conflicto("IA_NO_HABILITADA", "El módulo no está habilitado en este conjunto")
    if desde > hasta or hasta >= hoy or (hasta - desde).days > _MAX_PERIODO_MANUAL_DIAS:
        raise DatosInvalidos(
            "PERIODO_INVALIDO", "El periodo debe haber terminado y durar máximo un año"
        )
    revision = await uow.fraude.encolar(conjunto_id, desde, hasta, ahora, super_admin.id)
    if revision is None:
        raise Conflicto("REVISION_PENDIENTE", "Ya hay una revisión pendiente en este conjunto")
    await _auditar(
        uow,
        super_admin,
        conjunto_id,
        "IA_REVISION_SOLICITADA",
        {"desde": desde.isoformat(), "hasta": hasta.isoformat()},
    )
    return revision


async def programar(uow: UnidadDeTrabajo, hoy: date, ahora: datetime) -> int:
    """Tarea diaria: encola la revisión del último periodo completo de cada conjunto
    habilitado (una sola vez por periodo)."""
    encoladas = 0
    for habilitacion in await uow.fraude.habilitaciones():
        if not habilitacion.habilitada:
            continue
        desde, hasta = periodo_a_revisar(habilitacion.frecuencia, hoy)
        if hasta < habilitacion.habilitada_en.date():
            continue
        revision = await uow.fraude.encolar(habilitacion.conjunto_id, desde, hasta, ahora, None)
        encoladas += revision is not None
    return encoladas


# -- procesamiento (worker) ------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrabajoRevision:
    revision: RevisionIA
    habilitacion: HabilitacionIA | None
    datos: DatosRevision | None
    costo_mes_usd: Decimal


async def tomar(
    uow: UnidadDeTrabajo, ahora: datetime, hoy: date, zona: ZoneInfo, minutos_abandono: int
) -> TrabajoRevision | None:
    """Primera transacción: toma la revisión y lee la foto de los datos."""
    revision = await uow.fraude.tomar(ahora, ahora - timedelta(minutes=minutos_abandono))
    if revision is None:
        return None
    habilitacion = await uow.fraude.habilitacion(revision.conjunto_id)
    if habilitacion is None or not habilitacion.habilitada:
        return TrabajoRevision(revision, None, None, Decimal(0))
    historial = revision.periodo_desde - timedelta(days=habilitacion.parametros.dias_historial)
    datos = await uow.fraude.datos(
        revision.conjunto_id, revision.periodo_desde, revision.periodo_hasta, historial
    )
    desde, hasta = rango_del_mes(hoy, zona)
    costo = await uow.fraude.costo_entre(revision.conjunto_id, desde, hasta)
    return TrabajoRevision(revision, habilitacion, datos, costo)


async def _documentos(almacen: LectorArchivos, caso: EgresoRevisado) -> list[DocumentoIA]:
    documentos = [
        DocumentoIA("soporte", caso.soporte.tipo_contenido, await almacen.leer(caso.soporte.llave))
    ]
    if caso.comprobante is not None and caso.comprobante.legible_por_ia:
        documentos.append(
            DocumentoIA(
                "comprobante_de_pago",
                caso.comprobante.tipo_contenido,
                await almacen.leer(caso.comprobante.llave),
            )
        )
    return documentos


async def analizar_revision(
    trabajo: TrabajoRevision, analizador: AnalizadorIA | None, almacen: LectorArchivos
) -> tuple[EstadoRevisionIA, ResultadoRevision]:
    """Sin transacción abierta: reglas, estadística y, si hay presupuesto, la IA. Si la IA falla
    después de los reintentos, la revisión queda FALLIDA con las señales de reglas y
    estadística."""
    habilitacion, datos = trabajo.habilitacion, trabajo.datos
    if habilitacion is None or datos is None:
        return EstadoRevisionIA.FALLIDA, _resultado_vacio("El módulo se deshabilitó")
    parametros = habilitacion.parametros
    previas = analizar(datos, parametros)
    acumulado = _Acumulado()
    casos = casos_para_ia(datos, previas, parametros) if analizador is not None else []
    if analizador is not None and casos:
        await _leer_soportes(
            trabajo, habilitacion, datos, previas, casos, analizador, almacen, acumulado
        )
    resultado = ResultadoRevision(
        senales=tuple(sin_repetidas([*previas, *acumulado.senales])),
        registros_revisados=datos.registros,
        documentos_leidos=acumulado.documentos,
        tokens_entrada=acumulado.tokens_entrada,
        tokens_salida=acumulado.tokens_salida,
        costo_estimado_usd=acumulado.costo,
        version_reglas=parametros.version(),
        version_prompt=VERSION_INSTRUCCIONES if casos else None,
        modelo=analizador.modelo if analizador is not None and casos else None,
        limite_alcanzado=acumulado.limite,
        error=acumulado.error,
    )
    estado = EstadoRevisionIA.FALLIDA if acumulado.error else EstadoRevisionIA.COMPLETADA
    return estado, resultado


@dataclass(slots=True)
class _Acumulado:
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo: Decimal = Decimal(0)
    documentos: int = 0
    senales: list[SenalDetectada] = field(default_factory=list)
    limite: bool = False
    error: str | None = None

    def sumar(self, analizador: AnalizadorIA, entrada: int, salida: int) -> None:
        self.tokens_entrada += entrada
        self.tokens_salida += salida
        self.costo = costo_usd(
            self.tokens_entrada,
            self.tokens_salida,
            analizador.precio_entrada_usd_millon,
            analizador.precio_salida_usd_millon,
        )


async def _leer_soportes(
    trabajo: TrabajoRevision,
    habilitacion: HabilitacionIA,
    datos: DatosRevision,
    previas: Sequence[SenalDetectada],
    casos: Sequence[EgresoRevisado],
    analizador: AnalizadorIA,
    almacen: LectorArchivos,
    acumulado: _Acumulado,
) -> None:
    """Un caso por llamada. Antes de cada una compara el gasto del mes con el límite."""
    seudonimos = Seudonimos()
    for caso in casos:
        if trabajo.costo_mes_usd + acumulado.costo >= habilitacion.limite_mensual_usd:
            acumulado.limite = True
            return
        try:
            documentos = await _documentos(almacen, caso)
        except Exception:
            _log.exception("No se pudo leer un soporte de la revisión %s", trabajo.revision.id)
            acumulado.error = "No se pudo leer un soporte del almacén de archivos"
            return
        try:
            respuesta = await analizador.analizar(
                INSTRUCCIONES,
                contexto_para_ia(caso, datos, previas, seudonimos, _MAX_RELACIONADOS),
                documentos,
                esquema_respuesta_ia(),
            )
        except ErrorIA as fallo:
            acumulado.error = str(fallo)
            return
        acumulado.sumar(analizador, respuesta.tokens_entrada, respuesta.tokens_salida)
        acumulado.documentos += len(documentos)
        if respuesta.texto is None:
            acumulado.error = f"El modelo no completó la respuesta ({respuesta.motivo_fin})"
            return
        try:
            acumulado.senales.extend(validar_respuesta_ia(respuesta.texto, seudonimos))
        except ValueError as invalida:
            acumulado.error = f"Respuesta del modelo inválida: {invalida}"
            return


def _resultado_vacio(error: str) -> ResultadoRevision:
    return ResultadoRevision(
        senales=(),
        registros_revisados=0,
        documentos_leidos=0,
        tokens_entrada=0,
        tokens_salida=0,
        costo_estimado_usd=Decimal(0),
        version_reglas="",
        version_prompt=None,
        modelo=None,
        limite_alcanzado=False,
        error=error,
    )


async def cerrar(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    correos_super_admin: Sequence[str],
    url_app: str,
    revision: RevisionIA,
    estado: EstadoRevisionIA,
    resultado: ResultadoRevision,
    hoy: date,
    ahora: datetime,
) -> RevisionIA:
    """Última transacción: guarda el resultado, avisa al consejo y al auditor si hay señales
    nuevas y al SUPER_ADMIN si la revisión falló o llegó al límite de costo."""
    terminada = await uow.fraude.terminar(revision.id, estado, resultado, ahora)
    if resultado.senales:
        revisores = [
            u
            for u in await vigilantes(uow, revision.conjunto_id, hoy)
            if not await _es_admin(uow, revision.conjunto_id, u.id)
        ]
        await notificaciones.notificar(
            uow,
            revision.conjunto_id,
            revisores,
            AvisoInmediato(
                tipo="SENALES_RIESGO",
                titulo="Nuevas señales de riesgo",
                cuerpo=(
                    f"La revisión del {revision.periodo_desde:%d/%m/%Y} al "
                    f"{revision.periodo_hasta:%d/%m/%Y} encontró {len(resultado.senales)} "
                    "señales para revisar."
                ),
                ruta="/control/senales",
                etiqueta=f"senales-{revision.id}",
            ),
        )
    if estado == EstadoRevisionIA.FALLIDA or resultado.limite_alcanzado:
        motivo = (
            f"falló: {resultado.error}"
            if estado == EstadoRevisionIA.FALLIDA
            else "se detuvo al llegar al límite mensual de costo"
        )
        for correo in correos_super_admin:
            await uow.correos.encolar(
                NuevoCorreo(
                    conjunto_id=None,
                    tipo="REVISION_IA",
                    destinatario=correo,
                    asunto=f"[tuCasa] Revisión de fraude de {revision.conjunto_nombre}",
                    cuerpo=(
                        f"La revisión con IA de {revision.conjunto_nombre} del "
                        f"{revision.periodo_desde:%d/%m/%Y} al {revision.periodo_hasta:%d/%m/%Y} "
                        f"{motivo}. Las señales de reglas y estadística se guardaron.\n\n"
                        f"Consúltala en {url_app}/plataforma/ia"
                    ),
                )
            )
    return terminada


async def _es_admin(uow: UnidadDeTrabajo, conjunto_id: UUID, usuario_id: UUID) -> bool:
    return any(
        m.usuario.id == usuario_id for m in await uow.membresias.buscar(conjunto_id, rol=Rol.ADMIN)
    )


# -- bandeja de señales (consejo y auditor) ----------------------------------------------------


def _exigir_revisor(contexto: ContextoConjunto) -> None:
    """Consejo y auditor del mes. Quien además es ADMIN del conjunto no las ve: una señal
    puede involucrarlo."""
    if contexto.tiene_rol(Rol.ADMIN) or not contexto.tiene_rol(*ROLES_REVISAN_SENALES):
        raise AccesoDenegado(
            "SENALES_RESERVADAS", "Las señales de riesgo solo las ven el consejo y el auditor"
        )


async def senales(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, estado: EstadoSenal | None
) -> Sequence[SenalRiesgo]:
    _exigir_revisor(contexto)
    return await uow.fraude.senales(contexto.conjunto_id, estado, _MAX_SENALES_LISTA)


async def senal(uow: UnidadDeTrabajo, contexto: ContextoConjunto, senal_id: UUID) -> SenalRiesgo:
    _exigir_revisor(contexto)
    encontrada = await uow.fraude.senal(contexto.conjunto_id, senal_id)
    if encontrada is None:
        raise NoEncontrado("SENAL_NO_ENCONTRADA", "La señal no existe")
    return encontrada


async def _abierta(uow: UnidadDeTrabajo, contexto: ContextoConjunto, senal_id: UUID) -> SenalRiesgo:
    _exigir_revisor(contexto)
    encontrada = await uow.fraude.senal(contexto.conjunto_id, senal_id, bloquear=True)
    if encontrada is None:
        raise NoEncontrado("SENAL_NO_ENCONTRADA", "La señal no existe")
    if encontrada.estado in {EstadoSenal.DESCARTADA, EstadoSenal.CONVERTIDA_EN_HALLAZGO}:
        raise Conflicto("SENAL_CERRADA", "La señal ya se revisó")
    return encontrada


async def _auditar_senal(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, accion: str, senal_id: UUID
) -> None:
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion=accion,
            entidad="senal_riesgo",
            entidad_id=str(senal_id),
            usuario_id=contexto.usuario.id,
            conjunto_id=contexto.conjunto_id,
        )
    )


async def tomar_senal(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, senal_id: UUID, ahora: datetime
) -> SenalRiesgo:
    """Marca la señal EN_REVISION para que los demás sepan quién la está revisando."""
    actual = await _abierta(uow, contexto, senal_id)
    if actual.estado == EstadoSenal.NUEVA:
        await uow.fraude.revisar(senal_id, EstadoSenal.EN_REVISION, contexto.usuario.id, ahora)
        await _auditar_senal(uow, contexto, "SENAL_EN_REVISION", senal_id)
    return await senal(uow, contexto, senal_id)


async def descartar(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    senal_id: UUID,
    motivo: str,
    ahora: datetime,
) -> SenalRiesgo:
    await _abierta(uow, contexto, senal_id)
    await uow.fraude.revisar(
        senal_id,
        EstadoSenal.DESCARTADA,
        contexto.usuario.id,
        ahora,
        motivo_descarte=_motivo(motivo),
    )
    await _auditar_senal(uow, contexto, "SENAL_DESCARTADA", senal_id)
    return await senal(uow, contexto, senal_id)


async def convertir(
    uow: UnidadDeTrabajo,
    notificaciones: ServicioNotificaciones,
    contexto: ContextoConjunto,
    senal_id: UUID,
    titulo: str,
    descripcion: str,
    severidad: SeveridadHallazgo,
    hoy: date,
    ahora: datetime,
) -> Hallazgo:
    """Convierte la señal en hallazgo de auditoría (sigue el flujo de la sección 6.14). Lo
    registra el auditor con su turno o el consejo."""
    actual = await _abierta(uow, contexto, senal_id)
    rol = Rol.AUDITOR if contexto.tiene_rol(Rol.AUDITOR) else Rol.CONSEJO
    hallazgo = await hallazgos.registrar(
        uow,
        notificaciones,
        contexto,
        rol,
        titulo,
        descripcion,
        severidad,
        actual.evidencias,
        hoy,
        ahora,
    )
    await uow.fraude.revisar(
        senal_id,
        EstadoSenal.CONVERTIDA_EN_HALLAZGO,
        contexto.usuario.id,
        ahora,
        hallazgo_id=hallazgo.id,
    )
    await _auditar_senal(uow, contexto, "SENAL_CONVERTIDA", senal_id)
    return hallazgo
