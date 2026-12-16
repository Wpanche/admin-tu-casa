"""Importación de extractos y conciliación (README, sección 6.4).

- El archivo de recaudo referenciado (Asobancaria 2001) trae la referencia de pago de la
  unidad: cada crédito se registra como pago aprobado e imputado de inmediato.
- Los extractos (Bancolombia, Davivienda, genérico) se guardan como movimientos; la bandeja
  del ADMIN sugiere el crédito que coincide con cada pago en revisión (valor exacto,
  fecha cercana y referencia), y la aprobación los liga.
- Los débitos del extracto se guardan para ligarlos a los egresos pagados (Fase 7); un débito
  sin egreso después del plazo configurado genera una alerta de control.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.application import lectores_extracto
from app.application.archivos import TipoArchivo, guardar_archivo
from app.application.avisos import Avisos
from app.application.cartera import exigir_admin, exigir_lectura
from app.application.lectores_extracto import MapeoColumnas
from app.application.pagos_cuota import aprobar, notificar_anulaciones
from app.core.errores import DatosInvalidos
from app.domain.cartera import (
    ImportacionExtracto,
    LineaExtracto,
    MovimientoBancario,
    NuevoMovimientoBancario,
    NuevoPagoCuota,
    PagoCuota,
    coincide,
)
from app.domain.entidades import ContextoConjunto
from app.domain.enums import (
    CanalPagoCuota,
    EstadoPagoCuota,
    FormatoExtracto,
    MetodoPagoCuota,
    NaturalezaMovimiento,
)
from app.domain.puertos import AlmacenArchivos, FiltroPagos, Reloj, UnidadDeTrabajo

# Días de diferencia admitidos entre la fecha que reporta el residente y la del banco.
TOLERANCIA_DIAS = 3
_MAX_BANCO = 80
_XLSX = TipoArchivo(
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx", b"PK\x03\x04"
)
_CSV = TipoArchivo("text/csv", "csv", b"")
_TXT = TipoArchivo("text/plain", "txt", b"")


@dataclass(frozen=True, slots=True)
class ResultadoImportacion:
    importacion: ImportacionExtracto
    repetidas: int
    sin_referencia: int


def _referencia_unidad(
    linea: LineaExtracto, normalizadas: dict[str, tuple[str, UUID]]
) -> tuple[str | None, UUID | None]:
    """Referencia de la unidad (como está registrada) y la unidad. Los archivos de recaudo
    rellenan la referencia con ceros a la izquierda, así que se comparan sin ellos."""
    if linea.referencia_unidad is not None:
        encontrada = normalizadas.get(linea.referencia_unidad.lstrip("0"))
        return encontrada if encontrada else (linea.referencia_unidad, None)
    texto = f"{linea.descripcion} {linea.referencia or ''}"
    candidata = lectores_extracto.referencia_en(texto, dict(normalizadas))
    if candidata is None:
        return None, None
    return normalizadas[candidata]


def _validar_nit(contenido: bytes, nit_conjunto: str) -> None:
    archivo = lectores_extracto.leer_asobancaria(contenido)
    digitos = "".join(c for c in nit_conjunto if c.isdigit())
    if archivo.nit not in {digitos, digitos[:-1]}:
        raise DatosInvalidos(
            "NIT_NO_COINCIDE", "El archivo de recaudo es de otro NIT; revisa que sea del conjunto"
        )


async def importar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    reloj: Reloj,
    avisos: Avisos,
    hoy: date,
    contexto: ContextoConjunto,
    formato: FormatoExtracto,
    banco: str,
    nombre: str,
    contenido: bytes,
    max_bytes: int,
    mapeo: MapeoColumnas | None,
) -> ResultadoImportacion:
    exigir_admin(contexto)
    conjunto_id = contexto.conjunto_id
    banco_limpio = banco.strip()
    if not banco_limpio or len(banco_limpio) > _MAX_BANCO:
        raise DatosInvalidos("BANCO_INVALIDO", f"Indica el banco (máximo {_MAX_BANCO} caracteres)")
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise DatosInvalidos("CONJUNTO_INVALIDO", "El conjunto no existe")
    if formato == FormatoExtracto.RECAUDO_REFERENCIADO:
        _validar_nit(contenido, conjunto.nit)
        permitidos: tuple[TipoArchivo, ...] = (_TXT,)
    else:
        permitidos = (_XLSX, _CSV)
    lineas = lectores_extracto.leer(formato, contenido, mapeo)
    if not lineas:
        raise DatosInvalidos("SIN_MOVIMIENTOS", "El archivo no tiene movimientos para importar")
    archivo = await guardar_archivo(
        uow, almacen, conjunto_id, contexto.usuario.id, "extractos", nombre, contenido,
        permitidos, max_bytes,
    )  # fmt: skip
    ahora = reloj.ahora()
    importacion_id = await uow.extractos.crear_importacion(
        conjunto_id, formato, banco_limpio, archivo.id, contexto.usuario.id, ahora
    )
    normalizadas = {
        referencia.lstrip("0"): (referencia, unidad)
        for referencia, unidad in (await uow.cuentas_cobro.referencias(conjunto_id)).items()
    }
    nuevas = conciliadas = sin_referencia = 0
    for linea, huella in zip(lineas, lectores_extracto.huellas(formato, lineas), strict=True):
        referencia, unidad_id = _referencia_unidad(linea, normalizadas)
        movimiento = await uow.extractos.crear_movimiento(
            NuevoMovimientoBancario(
                conjunto_id=conjunto_id,
                importacion_id=importacion_id,
                linea=LineaExtracto(
                    fecha=linea.fecha,
                    valor=linea.valor,
                    descripcion=linea.descripcion,
                    referencia=linea.referencia,
                    referencia_unidad=referencia,
                    naturaleza=linea.naturaleza,
                ),
                banco=banco_limpio,
                formato=formato,
                huella=huella,
            )
        )
        if movimiento is None:
            continue
        nuevas += 1
        if (
            formato != FormatoExtracto.RECAUDO_REFERENCIADO
            or movimiento.naturaleza != NaturalezaMovimiento.CREDITO
        ):
            continue
        if unidad_id is None:
            sin_referencia += 1
            continue
        pago = await uow.pagos_cuota.crear(
            NuevoPagoCuota(
                conjunto_id=conjunto_id,
                unidad_id=unidad_id,
                cuenta_cobro_id=None,
                registrado_por_id=contexto.usuario.id,
                monto=movimiento.valor,
                canal=CanalPagoCuota.RECAUDO_BANCARIO,
                metodo=MetodoPagoCuota.CONSIGNACION,
                referencia=movimiento.referencia,
                comprobante_archivo_id=None,
                estado=EstadoPagoCuota.EN_REVISION,
                fecha_pago=movimiento.fecha,
                creado_en=ahora,
                movimiento_bancario_id=movimiento.id,
            )
        )
        await uow.extractos.marcar_conciliado(conjunto_id, movimiento.id)
        await aprobar(uow, pago, hoy, ahora, contexto.usuario.id)
        conciliadas += 1
    await uow.extractos.cerrar_importacion(importacion_id, len(lineas), nuevas, conciliadas)
    if conciliadas:
        await notificar_anulaciones(uow, avisos, conjunto_id, ahora)
    importaciones = await uow.extractos.importaciones(conjunto_id, 1)
    return ResultadoImportacion(
        importacion=importaciones[0],
        repetidas=len(lineas) - nuevas,
        sin_referencia=sin_referencia,
    )


@dataclass(frozen=True, slots=True)
class PagoConSugerencias:
    pago: PagoCuota
    sugeridos: tuple[MovimientoBancario, ...]


async def bandeja(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> list[PagoConSugerencias]:
    """Pagos en revisión con los movimientos bancarios pendientes que coinciden. La consultan la
    administración y, en lectura, los órganos de control (ya ven los pagos y los movimientos)."""
    exigir_lectura(contexto)
    conjunto_id = contexto.conjunto_id
    pagos = await uow.pagos_cuota.listar(
        conjunto_id, FiltroPagos(estado=EstadoPagoCuota.EN_REVISION)
    )
    movimientos = await uow.extractos.listar(
        conjunto_id, solo_pendientes=True, naturaleza=NaturalezaMovimiento.CREDITO
    )
    referencias = await uow.cuentas_cobro.referencias(conjunto_id)
    resultado = []
    for pago in pagos:
        sugeridos = tuple(
            m
            for m in movimientos
            if (
                coincide(pago, m, TOLERANCIA_DIAS)
                or (
                    m.valor == pago.monto
                    and m.referencia_unidad is not None
                    and referencias.get(m.referencia_unidad) == pago.unidad_id
                    and abs((m.fecha - pago.fecha_pago).days) <= TOLERANCIA_DIAS
                )
            )
        )
        resultado.append(PagoConSugerencias(pago=pago, sugeridos=sugeridos))
    return resultado


async def movimientos(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto, solo_pendientes: bool
) -> list[MovimientoBancario]:
    exigir_lectura(contexto)
    return list(await uow.extractos.listar(contexto.conjunto_id, solo_pendientes))


async def importaciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> list[ImportacionExtracto]:
    exigir_lectura(contexto)
    return list(await uow.extractos.importaciones(contexto.conjunto_id))
