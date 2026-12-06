"""Exportación contable mensual y registro de facturas electrónicas (sección 6.13).

La exportación convierte las operaciones de un mes cerrado en asientos de partida doble con
los mapeos al PUC que configuró el conjunto y los escribe en el formato del software del
contador (CSV genérico, Siigo Nube, World Office o Helisa). Nada se contabiliza con cuentas
por defecto: si falta un mapeo, la exportación falla y dice cuáles faltan. Cada archivo
generado queda guardado con su hash y no se modifica.

La facturación electrónica solo se registra: con la facturación activa (exige el concepto
tributario adjunto), cada ingreso gravado recibido queda como factura PENDIENTE con su base
y su IVA, a la espera de la integración con un proveedor tecnológico.
"""

import hashlib
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from app.application import accesos_sensibles
from app.application.archivos import url_de
from app.core.errores import AccesoDenegado, Conflicto, DatosInvalidos, NoEncontrado
from app.domain.contabilidad import base_e_iva, construir_libro, excede_consecutivo
from app.domain.entidades import ContextoConjunto, EventoAuditoria, NuevoArchivo
from app.domain.enums import (
    CanalPagoCuota,
    CuentaBase,
    EstadoFactura,
    FormatoContable,
    OrigenMapeo,
    Rol,
    TipoAdquiriente,
    TipoComprobante,
)
from app.domain.facturacion_electronica import Adquiriente
from app.domain.puertos import AlmacenArchivos, UnidadDeTrabajo
from app.domain.puertos_transparencia import EscritorContable
from app.domain.transparencia import (
    ExportacionContable,
    FacturaElectronica,
    MapeoContable,
    NuevaExportacion,
    NuevaFactura,
)

ROLES_EXPORTAR = (Rol.ADMIN,)
# El auditor consulta toda la información financiera; descargar la exportación contable es
# exclusivo de la administración y la revisoría fiscal.
ROLES_LECTURA = (Rol.ADMIN, Rol.REVISOR_FISCAL, Rol.AUDITOR)
ROLES_DESCARGA = (Rol.ADMIN, Rol.REVISOR_FISCAL)
# Ven el documento, el nombre y el correo de quien recibe cada factura electrónica.
ROLES_DATOS_ADQUIRIENTE = (Rol.ADMIN, Rol.REVISOR_FISCAL)
_PERIODO = re.compile(r"^(20[0-9]{2})-(0[1-9]|1[0-2])$")
_DESCRIPCION_ORIGEN = {
    OrigenMapeo.CONCEPTO_COBRO: "Conceptos de cobro (ingreso de cada concepto)",
    OrigenMapeo.CATEGORIA_EGRESO: "Categorías de egreso (gasto de cada categoría)",
    OrigenMapeo.CANAL_RECAUDO: "Canales de recaudo (si no se mapea, se usa BANCOS)",
    OrigenMapeo.CUENTA_BASE: "Cuentas base",
}


@dataclass(frozen=True, slots=True)
class ElementoCatalogo:
    """Algo que el conjunto debe (o puede) mapear al PUC, con su mapeo actual."""

    origen: OrigenMapeo
    clave: str
    nombre: str
    obligatorio: bool
    mapeo: MapeoContable | None


@dataclass(frozen=True, slots=True)
class ExportacionGenerada:
    exportacion: ExportacionContable
    url: str


def _exigir(contexto: ContextoConjunto, roles: tuple[Rol, ...]) -> None:
    if not contexto.tiene_rol(*roles):
        raise AccesoDenegado("ROL_INSUFICIENTE", "No tienes permiso para la contabilidad")


def rango_de(periodo: str, hoy: date) -> tuple[date, date]:
    """Primer y último día de un mes ya cerrado."""
    coincidencia = _PERIODO.match(periodo)
    if coincidencia is None:
        raise DatosInvalidos("PERIODO_INVALIDO", "El periodo debe tener la forma AAAA-MM")
    desde = date(int(coincidencia[1]), int(coincidencia[2]), 1)
    siguiente = (desde + timedelta(days=32)).replace(day=1)
    if siguiente > hoy:
        raise DatosInvalidos("PERIODO_ABIERTO", "Solo se exportan meses ya cerrados")
    return desde, siguiente - timedelta(days=1)


async def catalogo(uow: UnidadDeTrabajo, contexto: ContextoConjunto) -> list[ElementoCatalogo]:
    """Todo lo que la contabilidad puede mapear, con el mapeo vigente de cada elemento."""
    _exigir(contexto, ROLES_LECTURA)
    conjunto_id = contexto.conjunto_id
    mapeos = {(m.origen, m.clave): m for m in await uow.contabilidad.mapeos(conjunto_id)}

    def elemento(
        origen: OrigenMapeo, clave: str, nombre: str, obligatorio: bool
    ) -> ElementoCatalogo:
        return ElementoCatalogo(origen, clave, nombre, obligatorio, mapeos.get((origen, clave)))

    elementos = [
        elemento(OrigenMapeo.CONCEPTO_COBRO, str(c.id), c.nombre, True)
        for c in await uow.configuracion_cartera.conceptos(conjunto_id)
    ]
    elementos.extend(
        elemento(OrigenMapeo.CATEGORIA_EGRESO, str(c.id), c.datos.nombre, True)
        for c in await uow.egresos.categorias(conjunto_id)
    )
    elementos.extend(
        elemento(OrigenMapeo.CANAL_RECAUDO, canal.value, canal.value, False)
        for canal in CanalPagoCuota
        if canal != CanalPagoCuota.EFECTIVO
    )
    elementos.extend(
        elemento(OrigenMapeo.CUENTA_BASE, cuenta.value, cuenta.value, True) for cuenta in CuentaBase
    )
    return elementos


def descripcion_origen(origen: OrigenMapeo) -> str:
    return _DESCRIPCION_ORIGEN.get(origen, origen.value)


def _validar_escritor(
    escritor: EscritorContable,
    comprobantes: Mapping[TipoComprobante, str | None],
    empresa: str | None,
) -> None:
    faltan = [t.value for t, c in comprobantes.items() if escritor.exige_comprobantes and not c]
    if escritor.exige_empresa and not empresa:
        faltan.append("EMPRESA")
    if faltan:
        raise DatosInvalidos(
            "CODIGOS_CONTABLES_FALTANTES",
            f"Configura en Contabilidad los códigos del software para: {', '.join(faltan)}",
        )


async def exportar(
    uow: UnidadDeTrabajo,
    almacen: AlmacenArchivos,
    escritores: Mapping[FormatoContable, EscritorContable],
    contexto: ContextoConjunto,
    periodo: str,
    formato: FormatoContable | None,
    ahora: datetime,
    zona: ZoneInfo,
) -> ExportacionGenerada:
    _exigir(contexto, ROLES_EXPORTAR)
    conjunto_id = contexto.conjunto_id
    desde, hasta = rango_de(periodo, ahora.astimezone(zona).date())
    # Los intereses del mes quedan en firme cuando la liquidación diaria pasó su último día
    # (o cuando la cuenta se saldó). Antes, la exportación los tomaría incompletos.
    cartera = await uow.configuracion_cartera.obtener(conjunto_id)
    if cartera.intereses_liquidados_hasta is None or cartera.intereses_liquidados_hasta <= hasta:
        raise Conflicto(
            "INTERESES_SIN_LIQUIDAR",
            "Los intereses de mora del periodo aún no se han liquidado; intenta más tarde",
        )
    configuracion = await uow.contabilidad.configuracion(conjunto_id)
    escritor = escritores[formato or configuracion.formato_exportacion]
    _validar_escritor(
        escritor,
        {t: configuracion.comprobante(t) for t in TipoComprobante},
        configuracion.empresa_software,
    )
    conjunto = await uow.conjuntos.por_id(conjunto_id)
    if conjunto is None:
        raise NoEncontrado("CONJUNTO_NO_ENCONTRADO", "El conjunto no existe")

    libro = construir_libro(
        periodo,
        await uow.contabilidad.hechos(conjunto_id, desde, hasta, zona.key),
        await uow.contabilidad.mapeos(conjunto_id),
    )
    if libro.faltantes:
        detalle = "; ".join(f.descripcion for f in libro.faltantes)
        raise DatosInvalidos(
            "MAPEOS_CONTABLES_FALTANTES", f"Falta la cuenta del PUC para: {detalle}"
        )
    if not libro.asientos:
        raise Conflicto("SIN_OPERACIONES", "El periodo no tiene operaciones para contabilizar")
    if excede_consecutivo(libro):
        raise Conflicto("DEMASIADOS_ASIENTOS", "El periodo supera los asientos por comprobante")
    descuadrados = [a.numero for a in libro.asientos if not a.cuadrado]
    if descuadrados:
        raise RuntimeError(f"Asientos descuadrados: {descuadrados}")

    archivo = escritor.escribir(libro, configuracion, conjunto)
    extension = archivo.nombre.rsplit(".", 1)[-1]
    llave = f"conjuntos/{conjunto_id}/contabilidad/{uuid.uuid4()}.{extension}"
    await almacen.guardar(llave, archivo.contenido, archivo.tipo_contenido)
    huella = hashlib.sha256(archivo.contenido).hexdigest()
    guardado = await uow.archivos.crear(
        NuevoArchivo(
            conjunto_id=conjunto_id,
            llave=llave,
            nombre=archivo.nombre,
            tipo_contenido=archivo.tipo_contenido,
            tamano_bytes=len(archivo.contenido),
            hash_sha256=huella,
            subido_por_id=contexto.usuario.id,
        )
    )
    exportacion = await uow.contabilidad.registrar_exportacion(
        NuevaExportacion(
            conjunto_id=conjunto_id,
            periodo=periodo,
            formato=escritor.formato,
            archivo_id=guardado.id,
            hash_sha256=huella,
            registros=libro.lineas,
            generada_por_id=contexto.usuario.id,
            generada_en=ahora,
        )
    )
    await uow.auditoria.registrar(
        EventoAuditoria(
            accion="EXPORTACION_CONTABLE",
            entidad="exportacion_contable",
            entidad_id=str(exportacion.id),
            usuario_id=contexto.usuario.id,
            conjunto_id=conjunto_id,
            datos={"periodo": periodo, "formato": escritor.formato.value, "hash": huella},
        )
    )
    return ExportacionGenerada(exportacion, await url_de(almacen, guardado))


async def exportaciones(
    uow: UnidadDeTrabajo, contexto: ContextoConjunto
) -> Sequence[ExportacionContable]:
    _exigir(contexto, ROLES_LECTURA)
    return await uow.contabilidad.exportaciones(contexto.conjunto_id)


async def url_exportacion(
    uow: UnidadDeTrabajo, almacen: AlmacenArchivos, contexto: ContextoConjunto, exportacion_id: UUID
) -> str:
    _exigir(contexto, ROLES_DESCARGA)
    exportacion = await uow.contabilidad.exportacion(contexto.conjunto_id, exportacion_id)
    if exportacion is None:
        raise NoEncontrado("EXPORTACION_NO_ENCONTRADA", "La exportación no existe")
    return await url_de(
        almacen, await uow.archivos.por_id(contexto.conjunto_id, exportacion.archivo_id)
    )


def _sin_datos_personales(factura: FacturaElectronica) -> FacturaElectronica:
    """Oculta el documento y el correo del adquiriente, y su nombre si es una persona natural
    (el de una persona jurídica es público)."""
    adquiriente = dict(factura.adquiriente)
    adquiriente["documento"] = None
    adquiriente["correo"] = None
    if adquiriente.get("tipo") != TipoAdquiriente.PERSONA_JURIDICA:
        adquiriente["nombre"] = None
    return replace(factura, adquiriente=adquiriente)


async def facturas(
    uow: UnidadDeTrabajo,
    contexto: ContextoConjunto,
    estado: EstadoFactura | None,
    ahora: datetime,
) -> Sequence[FacturaElectronica]:
    """El auditor (un propietario más) ve las facturas sin los datos personales de los
    adquirientes, que suelen ser sus vecinos; la administración y la revisoría fiscal los ven
    completos, y la consulta del revisor fiscal queda en el control del control."""
    _exigir(contexto, ROLES_LECTURA)
    lista = await uow.contabilidad.facturas(contexto.conjunto_id, estado)
    if not contexto.tiene_rol(*ROLES_DATOS_ADQUIRIENTE):
        return [_sin_datos_personales(f) for f in lista]
    await accesos_sensibles.registrar(
        uow, contexto, "FACTURAS_ELECTRONICAS", contexto.conjunto_id, None, ahora
    )
    return lista


async def registrar_facturas(uow: UnidadDeTrabajo, ahora: datetime) -> int:
    """Tarea periódica: registra como PENDIENTE la factura de cada ingreso gravado recibido
    desde que se activó la facturación electrónica."""
    registradas = 0
    for configuracion in await uow.contabilidad.con_facturacion():
        if configuracion.porcentaje_iva is None:
            continue
        for ingreso in await uow.contabilidad.ingresos_sin_factura(configuracion):
            base, iva = base_e_iva(ingreso.total, configuracion.porcentaje_iva)
            await uow.contabilidad.registrar_factura(
                NuevaFactura(
                    conjunto_id=configuracion.conjunto_id,
                    origen=ingreso.origen,
                    origen_id=ingreso.origen_id,
                    adquiriente=Adquiriente.desde_json(ingreso.adquiriente).a_json(),
                    descripcion=ingreso.descripcion,
                    medio_pago=ingreso.medio_pago,
                    base=base,
                    iva=iva,
                    porcentaje_iva=configuracion.porcentaje_iva,
                    creada_en=ahora,
                )
            )
            registradas += 1
    return registradas
