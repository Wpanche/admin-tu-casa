"""Repositorio PostgreSQL de la contabilidad: configuración, mapeos al PUC, operaciones que
se contabilizan, exportaciones y registro de facturas electrónicas."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.contabilidad import HechoContable, Tercero
from app.domain.enums import (
    EstadoFactura,
    FormatoContable,
    OrigenFactura,
    OrigenMapeo,
    TipoHechoContable,
)
from app.domain.transparencia import (
    ConfiguracionContable,
    ExportacionContable,
    FacturaElectronica,
    IngresoGravado,
    MapeoContable,
    NuevaExportacion,
    NuevaFactura,
    detalle_de_respuesta,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase

# Propietario principal de la unidad (el más antiguo vigente): tercero de su cartera.
_PROPIETARIO = """
    LEFT JOIN LATERAL (
        SELECT us.documento_identidad AS documento, us.nombre_completo AS nombre
          FROM membresias m
          JOIN usuarios us ON us.id = m.usuario_id
         WHERE m.unidad_id = un.id AND m.tipo_residente = 'PROPIETARIO' AND m.activo
         ORDER BY m.fecha_inicio, m.invitado_en
         LIMIT 1
    ) pr ON true
"""
_NOMBRE_TERCERO_UNIDAD = (
    "COALESCE(pr.nombre, 'Unidad ' || btrim(un.torre_bloque || ' ' || un.numero))"
)

_HECHOS = f"""
    SELECT 'CAUSACION' AS tipo, c.id AS documento_id, c.fecha_emision AS fecha,
           'Cuenta de cobro ' || c.anio || '-' || c.numero AS referencia, i.valor,
           pr.documento AS tercero_documento, {_NOMBRE_TERCERO_UNIDAD} AS tercero_nombre,
           i.concepto_cobro_id::text AS clave, cc.nombre AS nombre_clave,
           false AS efectivo, 0::bigint AS aplicado, 0::bigint AS iva
      FROM cuentas_cobro c
      JOIN cuenta_cobro_items i ON i.cuenta_cobro_id = c.id
      LEFT JOIN conceptos_cobro cc ON cc.id = i.concepto_cobro_id
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND c.fecha_emision BETWEEN %(desde)s AND %(hasta)s
       AND i.valor > 0
    UNION ALL
    SELECT 'INTERES', c.id, %(hasta)s::date,
           'Cuenta de cobro ' || c.anio || '-' || c.numero, im.valor,
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0
      FROM intereses_mora im
      JOIN cuentas_cobro c ON c.id = im.cuenta_cobro_id
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND im.periodo = %(periodo)s
       AND im.valor > 0
    UNION ALL
    SELECT 'RECAUDO', p.id, p.fecha_pago,
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo, p.monto,
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, p.canal, p.canal, p.canal = 'EFECTIVO',
           COALESCE((
               SELECT sum(a.monto_interes + a.monto_capital)
                 FROM aplicaciones_pago a
                WHERE a.pago_id = p.id AND (a.creada_en AT TIME ZONE %(zona)s)::date <= %(hasta)s
           ), 0),
           0
      FROM pagos_cuota p
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND p.estado = 'APROBADO'
       AND p.fecha_pago BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'APLICACION_SALDO', p.id, max((a.creada_en AT TIME ZONE %(zona)s)::date),
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo,
           sum(a.monto_interes + a.monto_capital),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0
      FROM aplicaciones_pago a
      JOIN pagos_cuota p ON p.id = a.pago_id
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND p.estado = 'APROBADO'
       AND p.fecha_pago < %(desde)s
       AND (a.creada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
     GROUP BY p.id, p.anio_recibo, p.numero_recibo, pr.documento, pr.nombre,
              un.torre_bloque, un.numero
    UNION ALL
    SELECT 'PAGO_PARQUEADERO', pp.id, (pp.actualizado_en AT TIME ZONE %(zona)s)::date,
           'Parqueadero visitante ' || cp.anio || '-' || cp.numero, pp.monto,
           NULL, NULL, NULL, NULL, pp.metodo = 'EFECTIVO', 0, COALESCE(f.iva, 0)
      FROM pagos_parqueadero pp
      JOIN cobros_parqueadero cp ON cp.id = pp.cobro_id
      LEFT JOIN facturas_electronicas f
             ON f.origen = 'COBRO_PARQUEADERO' AND f.origen_id = cp.id AND f.total = pp.monto
     WHERE pp.conjunto_id = %(conjunto)s AND pp.estado = 'APROBADO'
       AND (pp.actualizado_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'RESERVA_ZONA', r.id, (r.actualizada_en AT TIME ZONE %(zona)s)::date,
           'Reserva ' || z.nombre || ' ' || to_char(r.fecha_reserva, 'DD/MM/YYYY'), r.valor,
           us.documento_identidad, us.nombre_completo, NULL, NULL, false, 0, COALESCE(f.iva, 0)
      FROM reservas_zona r
      JOIN zonas_comunes z ON z.id = r.zona_comun_id
      JOIN usuarios us ON us.id = r.solicitante_id
      LEFT JOIN facturas_electronicas f ON f.origen = 'RESERVA_ZONA' AND f.origen_id = r.id
     WHERE r.conjunto_id = %(conjunto)s AND r.estado = 'CONFIRMADA' AND r.valor > 0
       AND (r.actualizada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'EGRESO', e.id, e.fecha_pago,
           'Egreso ' || e.anio || '-' || e.numero || ' - ' || left(e.descripcion, 80), e.valor,
           pv.nit, pv.nombre, e.categoria_id::text, ce.nombre, e.medio_pago = 'EFECTIVO', 0, 0
      FROM egresos e
      JOIN proveedores pv ON pv.id = e.proveedor_id
      JOIN categorias_egreso ce ON ce.id = e.categoria_id
     WHERE e.conjunto_id = %(conjunto)s AND e.estado <> 'ANULADO' AND e.pagado_en IS NOT NULL
       AND e.fecha_pago BETWEEN %(desde)s AND %(hasta)s
"""

_INGRESOS_GRAVADOS = """
    SELECT 'COBRO_PARQUEADERO' AS origen, c.id AS origen_id, c.valor_final::bigint AS total,
           NULL::text AS nombre, NULL::text AS documento, NULL::text AS correo
      FROM cobros_parqueadero c
     WHERE %(parqueadero)s AND c.conjunto_id = %(conjunto)s AND c.estado = 'PAGADO'
       AND c.valor_final > 0 AND c.resuelto_en >= %(desde)s
       AND NOT EXISTS (SELECT 1 FROM facturas_electronicas f
                        WHERE f.origen = 'COBRO_PARQUEADERO' AND f.origen_id = c.id)
    UNION ALL
    SELECT 'RESERVA_ZONA', r.id, r.valor, us.nombre_completo, us.documento_identidad,
           us.email::text
      FROM reservas_zona r
      JOIN usuarios us ON us.id = r.solicitante_id
     WHERE %(zonas)s AND r.conjunto_id = %(conjunto)s AND r.estado = 'CONFIRMADA'
       AND r.valor > 0 AND r.actualizada_en >= %(desde)s
       AND NOT EXISTS (SELECT 1 FROM facturas_electronicas f
                        WHERE f.origen = 'RESERVA_ZONA' AND f.origen_id = r.id)
"""

_CONSULTA_EXPORTACIONES = """
    SELECT x.*, us.nombre_completo AS generada_por_nombre
      FROM exportaciones_contables x
      JOIN usuarios us ON us.id = x.generada_por_id
"""


def _configuracion(f: Fila) -> ConfiguracionContable:
    return ConfiguracionContable(
        conjunto_id=f["conjunto_id"],
        formato_exportacion=FormatoContable(f["formato_exportacion"]),
        facturacion_electronica=f["facturacion_electronica"],
        concepto_tributario_documento_id=f["concepto_tributario_documento_id"],
        porcentaje_iva=f["porcentaje_iva"],
        gravar_parqueadero=f["gravar_parqueadero"],
        gravar_zonas_comunes=f["gravar_zonas_comunes"],
        facturacion_desde=f["facturacion_desde"],
        comprobante_causacion=f["comprobante_causacion"],
        comprobante_recaudo=f["comprobante_recaudo"],
        comprobante_egreso=f["comprobante_egreso"],
        empresa_software=f["empresa_software"],
    )


def _exportacion(f: Fila) -> ExportacionContable:
    return ExportacionContable(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        periodo=f["periodo"],
        formato=FormatoContable(f["formato"]),
        archivo_id=f["archivo_id"],
        hash_sha256=f["hash_sha256"],
        registros=f["registros"],
        generada_por_nombre=f["generada_por_nombre"],
        generada_en=f["generada_en"],
    )


def _hecho(f: Fila) -> HechoContable:
    return HechoContable(
        tipo=TipoHechoContable(f["tipo"]),
        documento_id=f["documento_id"],
        fecha=f["fecha"],
        referencia=f["referencia"],
        valor=int(f["valor"]),
        tercero=Tercero(f["tercero_documento"], f["tercero_nombre"]),
        clave=f["clave"],
        nombre_clave=f["nombre_clave"],
        efectivo=f["efectivo"],
        aplicado=int(f["aplicado"]),
        iva=int(f["iva"]),
    )


def _factura(f: Fila) -> FacturaElectronica:
    return FacturaElectronica(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        origen=OrigenFactura(f["origen"]),
        origen_id=f["origen_id"],
        adquiriente=f["adquiriente"],
        base=int(f["base"]),
        iva=int(f["iva"]),
        total=int(f["total"]),
        porcentaje_iva=f["porcentaje_iva"],
        cufe=f["cufe"],
        estado=EstadoFactura(f["estado"]),
        creada_en=f["creada_en"],
        detalle_rechazo=detalle_de_respuesta(f["respuesta"])
        if f["estado"] == EstadoFactura.RECHAZADA
        else None,
    )


class RepositorioContabilidadPostgres(RepositorioBase):
    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionContable:
        return _configuracion(
            await self._uno_obligatorio(
                "SELECT * FROM configuracion_contable WHERE conjunto_id = %s", (conjunto_id,)
            )
        )

    async def guardar_configuracion(self, c: ConfiguracionContable) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_contable
               SET formato_exportacion = %s, facturacion_electronica = %s,
                   concepto_tributario_documento_id = %s, porcentaje_iva = %s,
                   gravar_parqueadero = %s, gravar_zonas_comunes = %s, facturacion_desde = %s,
                   comprobante_causacion = %s, comprobante_recaudo = %s,
                   comprobante_egreso = %s, empresa_software = %s
             WHERE conjunto_id = %s
            """,
            (
                c.formato_exportacion,
                c.facturacion_electronica,
                c.concepto_tributario_documento_id,
                c.porcentaje_iva,
                c.gravar_parqueadero,
                c.gravar_zonas_comunes,
                c.facturacion_desde,
                c.comprobante_causacion,
                c.comprobante_recaudo,
                c.comprobante_egreso,
                c.empresa_software,
                c.conjunto_id,
            ),
        )

    async def mapeos(self, conjunto_id: UUID) -> Sequence[MapeoContable]:
        filas = await self._todos(
            """
            SELECT * FROM mapeos_contables WHERE conjunto_id = %s ORDER BY origen, origen_clave
            """,
            (conjunto_id,),
        )
        return [
            MapeoContable(
                origen=OrigenMapeo(f["origen"]),
                clave=f["origen_clave"],
                cuenta_puc=f["cuenta_puc"],
                centro_costo=f["centro_costo"],
            )
            for f in filas
        ]

    async def guardar_mapeo(self, conjunto_id: UUID, mapeo: MapeoContable) -> None:
        await self._ejecutar(
            """
            INSERT INTO mapeos_contables (conjunto_id, origen, origen_clave, cuenta_puc,
                                          centro_costo)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, origen, origen_clave)
            DO UPDATE SET cuenta_puc = EXCLUDED.cuenta_puc, centro_costo = EXCLUDED.centro_costo
            """,
            (conjunto_id, mapeo.origen, mapeo.clave, mapeo.cuenta_puc, mapeo.centro_costo),
        )

    async def eliminar_mapeo(self, conjunto_id: UUID, origen: OrigenMapeo, clave: str) -> None:
        await self._ejecutar(
            """
            DELETE FROM mapeos_contables
             WHERE conjunto_id = %s AND origen = %s AND origen_clave = %s
            """,
            (conjunto_id, origen, clave),
        )

    async def hechos(
        self, conjunto_id: UUID, desde: date, hasta: date, zona: str
    ) -> Sequence[HechoContable]:
        filas = await self._todos(
            _HECHOS,
            {
                "conjunto": conjunto_id,
                "desde": desde,
                "hasta": hasta,
                "periodo": f"{desde:%Y-%m}",
                "zona": zona,
            },
        )
        return [_hecho(f) for f in filas]

    async def registrar_exportacion(self, nueva: NuevaExportacion) -> ExportacionContable:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO exportaciones_contables (conjunto_id, periodo, formato, archivo_id,
                                                 hash_sha256, registros, generada_por_id,
                                                 generada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.periodo,
                nueva.formato,
                nueva.archivo_id,
                nueva.hash_sha256,
                nueva.registros,
                nueva.generada_por_id,
                nueva.generada_en,
            ),
        )
        return _exportacion(
            await self._uno_obligatorio(f"{_CONSULTA_EXPORTACIONES} WHERE x.id = %s", (fila["id"],))
        )

    async def exportaciones(self, conjunto_id: UUID) -> Sequence[ExportacionContable]:
        filas = await self._todos(
            f"{_CONSULTA_EXPORTACIONES} WHERE x.conjunto_id = %s ORDER BY x.generada_en DESC",
            (conjunto_id,),
        )
        return [_exportacion(f) for f in filas]

    async def exportacion(
        self, conjunto_id: UUID, exportacion_id: UUID
    ) -> ExportacionContable | None:
        fila = await self._uno(
            f"{_CONSULTA_EXPORTACIONES} WHERE x.conjunto_id = %s AND x.id = %s",
            (conjunto_id, exportacion_id),
        )
        return _exportacion(fila) if fila else None

    async def con_facturacion(self) -> Sequence[ConfiguracionContable]:
        filas = await self._todos(
            """
            SELECT cc.* FROM configuracion_contable cc
              JOIN conjuntos c ON c.id = cc.conjunto_id
             WHERE cc.facturacion_electronica AND c.activo
            """
        )
        return [_configuracion(f) for f in filas]

    async def ingresos_sin_factura(
        self, configuracion: ConfiguracionContable
    ) -> Sequence[IngresoGravado]:
        if configuracion.facturacion_desde is None:
            return []
        filas = await self._todos(
            _INGRESOS_GRAVADOS,
            {
                "conjunto": configuracion.conjunto_id,
                "desde": configuracion.facturacion_desde,
                "parqueadero": configuracion.gravar_parqueadero,
                "zonas": configuracion.gravar_zonas_comunes,
            },
        )
        return [
            IngresoGravado(
                origen=OrigenFactura(f["origen"]),
                origen_id=f["origen_id"],
                total=int(f["total"]),
                adquiriente={
                    "nombre": f["nombre"],
                    "documento": f["documento"],
                    "correo": f["correo"],
                },
            )
            for f in filas
        ]

    async def registrar_factura(self, nueva: NuevaFactura) -> None:
        await self._ejecutar(
            """
            INSERT INTO facturas_electronicas (conjunto_id, origen, origen_id, adquiriente, base,
                                               iva, total, porcentaje_iva, estado, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDIENTE', %s)
            ON CONFLICT (conjunto_id, origen, origen_id) DO NOTHING
            """,
            (
                nueva.conjunto_id,
                nueva.origen,
                nueva.origen_id,
                Jsonb(dict(nueva.adquiriente)),
                nueva.base,
                nueva.iva,
                nueva.base + nueva.iva,
                nueva.porcentaje_iva,
                nueva.creada_en,
            ),
        )

    async def facturas(
        self, conjunto_id: UUID, estado: EstadoFactura | None
    ) -> Sequence[FacturaElectronica]:
        sql = "SELECT * FROM facturas_electronicas WHERE conjunto_id = %s"
        parametros: list[object] = [conjunto_id]
        if estado is not None:
            sql += " AND estado = %s"
            parametros.append(estado)
        filas = await self._todos(f"{sql} ORDER BY creada_en DESC LIMIT 500", parametros)
        return [_factura(f) for f in filas]
