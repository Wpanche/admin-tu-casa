"""Repositorio PostgreSQL de la contabilidad: configuración, mapeos al PUC, operaciones que
se contabilizan, exportaciones y registro de facturas electrónicas."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.domain.contabilidad import CLAVE_REEMBOLSO_PARQUEADERO, HechoContable, Tercero
from app.domain.enums import (
    EstadoFactura,
    EstadoNotaCredito,
    FormatoContable,
    MedioPagoFactura,
    ModoFacturacion,
    OrigenFactura,
    OrigenMapeo,
    TipoHechoContable,
)
from app.domain.facturacion_electronica import referencia_factura
from app.domain.transparencia import (
    CierreEnvio,
    ConfiguracionContable,
    ExportacionContable,
    FacturaElectronica,
    IngresoGravado,
    MapeoContable,
    NotaCredito,
    NuevaExportacion,
    NuevaFactura,
    NuevaNotaCredito,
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

# Un pago se contabiliza cuando se aprueba (se emite su recibo y se imputa a la cartera), no
# en la fecha que declaró el residente: así un pago aprobado después de exportar su mes entra
# en el mes de la aprobación junto con su imputación, y nunca se pierde ni queda sin
# contrapartida. Los pagos aprobados antes de registrar ``resuelto_en`` usan su fecha de pago.
_APROBADO = "COALESCE((p.resuelto_en AT TIME ZONE %(zona)s)::date, p.fecha_pago)"
# Un pago anulado después de aprobarse sigue en los meses en que se aprobó y aplicó: la
# anulación es un reverso aparte, fechado el día en que se hizo.
_CON_RECIBO = "(p.estado = 'APROBADO' OR p.anulado_en IS NOT NULL)"
# Una aplicación creada y revertida en el mismo mes no se contabiliza (ni su abono ni su
# reverso): así el recaudo del mes nunca abona más que el valor del pago.
_APLICACION_CONTABLE = """(a.revertida_en IS NULL
    OR date_trunc('month', a.revertida_en AT TIME ZONE %(zona)s)
       <> date_trunc('month', a.creada_en AT TIME ZONE %(zona)s))"""
_ANULADA = "(c.anulada_en AT TIME ZONE %(zona)s)::date"
_ANULADO = "(p.anulado_en AT TIME ZONE %(zona)s)::date"

_HECHOS = f"""
    SELECT 'CAUSACION' AS tipo, c.id AS documento_id, c.fecha_emision AS fecha,
           'Cuenta de cobro ' || c.anio || '-' || c.numero AS referencia, i.valor,
           pr.documento AS tercero_documento, {_NOMBRE_TERCERO_UNIDAD} AS tercero_nombre,
           i.concepto_cobro_id::text AS clave, cc.nombre AS nombre_clave,
           false AS efectivo, 0::bigint AS aplicado, COALESCE(fp.iva, 0)::bigint AS iva,
           0::bigint AS valor_recaudado
      FROM cuentas_cobro c
      JOIN cuenta_cobro_items i ON i.cuenta_cobro_id = c.id
      LEFT JOIN conceptos_cobro cc ON cc.id = i.concepto_cobro_id
      -- Parqueadero de visitante cargado a la unidad y gravado: su IVA (el de su factura
      -- electrónica) va al IVA por pagar, no al ingreso.
      LEFT JOIN facturas_electronicas fp
             ON fp.origen = 'COBRO_PARQUEADERO' AND fp.origen_id = i.cobro_parqueadero_id
            AND fp.total = i.valor AND fp.estado <> 'ANULADA'
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND c.fecha_emision BETWEEN %(desde)s AND %(hasta)s
       AND i.valor > 0
    UNION ALL
    -- El interés del mes es el liquidado, sin los ajustes que se le hicieron después de
    -- cerrarlo (la anulación de un pago lo recalcula): esos ajustes se contabilizan en el mes
    -- en que se hicieron, y el libro de un mes ya exportado no cambia.
    SELECT 'INTERES', c.id, %(hasta)s::date,
           'Cuenta de cobro ' || c.anio || '-' || c.numero,
           im.valor - COALESCE((
               SELECT sum(aj.valor) FROM ajustes_interes_mora aj
                WHERE aj.cuenta_cobro_id = im.cuenta_cobro_id AND aj.periodo = im.periodo
                  AND aj.fecha > %(hasta)s
           ), 0),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0, 0
      FROM intereses_mora im
      JOIN cuentas_cobro c ON c.id = im.cuenta_cobro_id
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND im.periodo = %(periodo)s
       AND im.valor - COALESCE((
               SELECT sum(aj.valor) FROM ajustes_interes_mora aj
                WHERE aj.cuenta_cobro_id = im.cuenta_cobro_id AND aj.periodo = im.periodo
                  AND aj.fecha > %(hasta)s
           ), 0) <> 0
    UNION ALL
    SELECT 'INTERES', c.id, %(hasta)s::date,
           'Cuenta de cobro ' || c.anio || '-' || c.numero, sum(aj.valor),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0, 0
      FROM ajustes_interes_mora aj
      JOIN cuentas_cobro c ON c.id = aj.cuenta_cobro_id
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND aj.fecha BETWEEN %(desde)s AND %(hasta)s
     GROUP BY c.id, c.anio, c.numero, pr.documento, pr.nombre, un.torre_bloque, un.numero
    HAVING sum(aj.valor) <> 0
    UNION ALL
    SELECT 'RECAUDO', p.id, {_APROBADO},
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo, p.monto,
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, p.canal, p.canal, p.canal = 'EFECTIVO',
           COALESCE((
               SELECT sum(a.monto_interes + a.monto_capital)
                 FROM aplicaciones_pago a
                WHERE a.pago_id = p.id AND (a.creada_en AT TIME ZONE %(zona)s)::date <= %(hasta)s
                  AND {_APLICACION_CONTABLE}
           ), 0),
           0, 0
      FROM pagos_cuota p
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND {_CON_RECIBO}
       AND {_APROBADO} BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'APLICACION_SALDO', p.id, max((a.creada_en AT TIME ZONE %(zona)s)::date),
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo,
           sum(a.monto_interes + a.monto_capital),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0, 0
      FROM aplicaciones_pago a
      JOIN pagos_cuota p ON p.id = a.pago_id
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND {_CON_RECIBO}
       AND {_APROBADO} < %(desde)s
       AND (a.creada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
       AND {_APLICACION_CONTABLE}
     GROUP BY p.id, p.anio_recibo, p.numero_recibo, pr.documento, pr.nombre,
              un.torre_bloque, un.numero
    UNION ALL
    -- Anulaciones (README, 6.4): reversos fechados el día en que se anuló.
    SELECT 'ANULACION_CAUSACION', c.id, {_ANULADA},
           'Cuenta de cobro ' || c.anio || '-' || c.numero, i.valor,
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, i.concepto_cobro_id::text, cc.nombre,
           false, 0, COALESCE(fp.iva, 0)::bigint, 0
      FROM cuentas_cobro c
      JOIN cuenta_cobro_items i ON i.cuenta_cobro_id = c.id
      LEFT JOIN conceptos_cobro cc ON cc.id = i.concepto_cobro_id
      LEFT JOIN facturas_electronicas fp
             ON fp.origen = 'COBRO_PARQUEADERO' AND fp.origen_id = i.cobro_parqueadero_id
            AND fp.total = i.valor AND fp.estado <> 'ANULADA'
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND c.anulada_en IS NOT NULL
       AND {_ANULADA} BETWEEN %(desde)s AND %(hasta)s AND i.valor > 0
    UNION ALL
    SELECT 'ANULACION_INTERES', c.id, {_ANULADA},
           'Cuenta de cobro ' || c.anio || '-' || c.numero, sum(im.valor),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0, 0
      FROM cuentas_cobro c
      JOIN intereses_mora im ON im.cuenta_cobro_id = c.id
      JOIN unidades un ON un.id = c.unidad_id
      {_PROPIETARIO}
     WHERE c.conjunto_id = %(conjunto)s AND c.anulada_en IS NOT NULL
       AND {_ANULADA} BETWEEN %(desde)s AND %(hasta)s
     GROUP BY c.id, c.anio, c.numero, c.anulada_en, pr.documento, pr.nombre,
              un.torre_bloque, un.numero
    HAVING sum(im.valor) > 0
    UNION ALL
    SELECT 'ANULACION_RECAUDO', p.id, {_ANULADO},
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo, p.monto,
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, p.canal, p.canal, p.canal = 'EFECTIVO',
           COALESCE((
               SELECT sum(a.monto_interes + a.monto_capital)
                 FROM aplicaciones_pago a
                WHERE a.pago_id = p.id AND a.revertida_por = 'ANULACION_PAGO'
                  AND {_APLICACION_CONTABLE}
           ), 0),
           0, 0
      FROM pagos_cuota p
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND p.anulado_en IS NOT NULL
       AND {_ANULADO} BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'REVERSO_APLICACION', p.id, max((a.revertida_en AT TIME ZONE %(zona)s)::date),
           'Recibo de pago ' || p.anio_recibo || '-' || p.numero_recibo,
           sum(a.monto_interes + a.monto_capital),
           pr.documento, {_NOMBRE_TERCERO_UNIDAD}, NULL, NULL, false, 0, 0, 0
      FROM aplicaciones_pago a
      JOIN pagos_cuota p ON p.id = a.pago_id
      JOIN unidades un ON un.id = p.unidad_id
      {_PROPIETARIO}
     WHERE p.conjunto_id = %(conjunto)s AND a.revertida_por = 'ANULACION_CUENTA'
       AND (a.revertida_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
       AND {_APLICACION_CONTABLE}
     GROUP BY p.id, p.anio_recibo, p.numero_recibo, pr.documento, pr.nombre,
              un.torre_bloque, un.numero
    UNION ALL
    SELECT 'PAGO_PARQUEADERO', pp.id, (pp.actualizado_en AT TIME ZONE %(zona)s)::date,
           'Parqueadero visitante ' || cp.anio || '-' || cp.numero, pp.monto,
           NULL, NULL, NULL, NULL, pp.metodo = 'EFECTIVO', 0, COALESCE(f.iva, 0), 0
      FROM pagos_parqueadero pp
      JOIN cobros_parqueadero cp ON cp.id = pp.cobro_id
      LEFT JOIN facturas_electronicas f
             ON f.origen = 'COBRO_PARQUEADERO' AND f.origen_id = cp.id AND f.total = pp.monto
     WHERE pp.conjunto_id = %(conjunto)s AND pp.estado = 'APROBADO'
       AND (pp.actualizado_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    -- El alquiler entra en el mes en que se recaudó (``pagada_en``), aunque la reserva se
    -- cancele después; la devolución sale el día en que la administración la marca pagada
    -- (``devoluciones_reserva.pagada_en``), por lo devuelto y con su parte del IVA (la parte
    -- retenida sigue como ingreso del mes del recaudo).
    UNION ALL
    SELECT 'RESERVA_ZONA', r.id, (r.pagada_en AT TIME ZONE %(zona)s)::date,
           'Reserva ' || z.nombre || ' ' || to_char(r.fecha_reserva, 'DD/MM/YYYY'), r.valor,
           us.documento_identidad, us.nombre_completo, NULL, NULL, false, 0, COALESCE(f.iva, 0),
           0
      FROM reservas_zona r
      JOIN zonas_comunes z ON z.id = r.zona_comun_id
      JOIN usuarios us ON us.id = r.solicitante_id
      LEFT JOIN facturas_electronicas f ON f.origen = 'RESERVA_ZONA' AND f.origen_id = r.id
     WHERE r.conjunto_id = %(conjunto)s AND r.pagada_en IS NOT NULL
       AND (r.pagada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    -- Reserva de un externo (README, 6.31): ingreso de zonas o de parqueadero el día del pago;
    -- si la administración la cancela, la devolución (total) sale el día de la cancelación.
    UNION ALL
    SELECT CASE r.recurso WHEN 'ZONA' THEN 'RESERVA_ZONA' ELSE 'PAGO_PARQUEADERO' END, r.id,
           (r.pagada_en AT TIME ZONE %(zona)s)::date,
           left('Reserva externo ' || COALESCE(z.nombre, 'celda ' || p.codigo) || ' '
                || to_char(r.fecha, 'DD/MM/YYYY'), 200), r.valor,
           r.documento, r.nombre, NULL, NULL, false, 0, COALESCE(f.iva, 0), 0
      FROM reservas_externas r
      LEFT JOIN zonas_comunes z ON z.id = r.zona_comun_id
      LEFT JOIN parqueaderos p ON p.id = r.parqueadero_id
      LEFT JOIN facturas_electronicas f ON f.origen = 'RESERVA_EXTERNA' AND f.origen_id = r.id
     WHERE r.conjunto_id = %(conjunto)s AND r.pagada_en IS NOT NULL
       AND (r.pagada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'REEMBOLSO_RESERVA', r.id, (r.cancelada_en AT TIME ZONE %(zona)s)::date,
           left('Reserva externo ' || COALESCE(z.nombre, 'celda ' || p.codigo) || ' '
                || to_char(r.fecha, 'DD/MM/YYYY'), 200), r.valor,
           r.documento, r.nombre,
           CASE r.recurso WHEN 'PARQUEADERO' THEN %(clave_parqueadero)s END, NULL, false, 0,
           COALESCE(f.iva, 0), r.valor
      FROM reservas_externas r
      LEFT JOIN zonas_comunes z ON z.id = r.zona_comun_id
      LEFT JOIN parqueaderos p ON p.id = r.parqueadero_id
      LEFT JOIN facturas_electronicas f ON f.origen = 'RESERVA_EXTERNA' AND f.origen_id = r.id
     WHERE r.conjunto_id = %(conjunto)s AND r.pagada_en IS NOT NULL
       AND r.cancelada_por = 'ADMINISTRACION'
       AND (r.cancelada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'REEMBOLSO_RESERVA', r.id, (d.pagada_en AT TIME ZONE %(zona)s)::date,
           'Reserva ' || z.nombre || ' ' || to_char(r.fecha_reserva, 'DD/MM/YYYY'),
           d.valor, us.documento_identidad, us.nombre_completo, NULL, NULL,
           COALESCE(d.medio = 'EFECTIVO', false), 0, COALESCE(f.iva, 0), d.valor_pagado
      FROM devoluciones_reserva d
      JOIN reservas_zona r ON r.id = d.reserva_id AND r.conjunto_id = d.conjunto_id
      JOIN zonas_comunes z ON z.id = r.zona_comun_id
      JOIN usuarios us ON us.id = r.solicitante_id
      LEFT JOIN facturas_electronicas f ON f.origen = 'RESERVA_ZONA' AND f.origen_id = r.id
     WHERE d.conjunto_id = %(conjunto)s AND d.estado = 'PAGADA'
       AND (d.pagada_en AT TIME ZONE %(zona)s)::date BETWEEN %(desde)s AND %(hasta)s
    UNION ALL
    SELECT 'EGRESO', e.id, e.fecha_pago,
           'Egreso ' || e.anio || '-' || e.numero || ' - ' || left(e.descripcion, 80), e.valor,
           pv.nit, pv.nombre, e.categoria_id::text, ce.nombre, e.medio_pago = 'EFECTIVO', 0, 0,
           0
      FROM egresos e
      JOIN proveedores pv ON pv.id = e.proveedor_id
      JOIN categorias_egreso ce ON ce.id = e.categoria_id
     WHERE e.conjunto_id = %(conjunto)s AND e.estado <> 'ANULADO' AND e.pagado_en IS NOT NULL
       AND e.fecha_pago BETWEEN %(desde)s AND %(hasta)s
"""

_INGRESOS_GRAVADOS = """
    SELECT 'COBRO_PARQUEADERO' AS origen, c.id AS origen_id, c.valor_final::bigint AS total,
           NULL::text AS tipo, NULL::text AS tipo_documento,
           NULL::text AS nombre, NULL::text AS documento, NULL::text AS correo,
           'Parqueadero visitante ' || c.anio || '-' || c.numero AS descripcion,
           CASE pp.metodo WHEN 'EFECTIVO' THEN 'EFECTIVO'
                          WHEN 'WOMPI_OTRO' THEN 'OTRO'
                          WHEN 'WOMPI_NEQUI' THEN 'TRANSFERENCIA'
                          WHEN 'LLAVE_BRE_B' THEN 'TRANSFERENCIA'
                          ELSE 'NO_DEFINIDO' END AS medio_pago
      FROM cobros_parqueadero c
      LEFT JOIN LATERAL (
            SELECT p.metodo FROM pagos_parqueadero p
             WHERE p.cobro_id = c.id AND p.estado IN ('APROBADO', 'POR_CONCILIAR')
             ORDER BY p.actualizado_en DESC LIMIT 1
      ) pp ON true
     -- El cargado a la unidad se factura al cargarlo: la cuenta de cobro de la propiedad
     -- horizontal no es una factura de venta, así que no se factura dos veces.
     WHERE %(parqueadero)s AND c.conjunto_id = %(conjunto)s
       AND c.estado IN ('PAGADO', 'CARGADO_A_UNIDAD')
       AND c.valor_final > 0 AND c.resuelto_en >= %(desde)s
       AND NOT EXISTS (SELECT 1 FROM facturas_electronicas f
                        WHERE f.origen = 'COBRO_PARQUEADERO' AND f.origen_id = c.id)
    UNION ALL
    SELECT 'RESERVA_ZONA', r.id, r.valor, NULL, NULL, us.nombre_completo,
           us.documento_identidad, us.email::text,
           left('Alquiler ' || z.nombre || ' ' || to_char(r.fecha_reserva, 'DD/MM/YYYY'), 200),
           'NO_DEFINIDO'
      FROM reservas_zona r
      JOIN zonas_comunes z ON z.id = r.zona_comun_id
      JOIN usuarios us ON us.id = r.solicitante_id
     WHERE %(zonas)s AND r.conjunto_id = %(conjunto)s AND r.estado = 'CONFIRMADA'
       AND r.pagada_en >= %(desde)s
       AND NOT EXISTS (SELECT 1 FROM facturas_electronicas f
                        WHERE f.origen = 'RESERVA_ZONA' AND f.origen_id = r.id)
    UNION ALL
    -- Reserva de un externo (README, 6.31): se factura a quien reservó, con los datos que dio.
    SELECT 'RESERVA_EXTERNA', r.id, r.valor,
           CASE r.tipo_documento WHEN 'NIT' THEN 'PERSONA_JURIDICA' ELSE 'PERSONA_NATURAL' END,
           r.tipo_documento, r.nombre, r.documento, r.correo::text,
           left(CASE r.recurso
                     WHEN 'ZONA' THEN 'Alquiler ' || z.nombre || ' '
                                      || to_char(r.fecha, 'DD/MM/YYYY')
                     ELSE 'Parqueadero ' || p.codigo || ' desde '
                          || to_char(r.fecha, 'DD/MM/YYYY') || ' (' || r.dias || ' días)'
                END, 200),
           CASE pr.metodo WHEN 'LLAVE_BRE_B' THEN 'TRANSFERENCIA' ELSE 'OTRO' END
      FROM reservas_externas r
      LEFT JOIN zonas_comunes z ON z.id = r.zona_comun_id
      LEFT JOIN parqueaderos p ON p.id = r.parqueadero_id
      LEFT JOIN LATERAL (
            SELECT pg.metodo FROM pagos_reserva_externa pg
             WHERE pg.reserva_id = r.id AND pg.estado = 'APROBADO'
             ORDER BY pg.actualizado_en DESC LIMIT 1
      ) pr ON true
     WHERE r.conjunto_id = %(conjunto)s AND r.pagada_en >= %(desde)s
       AND r.estado = 'CONFIRMADA' AND r.valor > 0
       AND r.anonimizada_en IS NULL
       AND ((r.recurso = 'ZONA' AND %(zonas)s) OR (r.recurso = 'PARQUEADERO' AND %(parqueadero)s))
       AND NOT EXISTS (SELECT 1 FROM facturas_electronicas f
                        WHERE f.origen = 'RESERVA_EXTERNA' AND f.origen_id = r.id)
"""

# Facturas con su nota crédito (si la tiene) y quien la pidió.
_CONSULTA_FACTURAS = """
    SELECT f.*,
           n.id AS n_id, n.codigo_correccion AS n_codigo, n.motivo AS n_motivo,
           n.referencia AS n_referencia, n.estado AS n_estado, n.numero AS n_numero,
           n.cufe AS n_cufe, n.url_publica AS n_url_publica, n.intentos AS n_intentos,
           n.ultimo_error AS n_ultimo_error, n.respuesta AS n_respuesta,
           n.creada_en AS n_creada_en, n.validada_en AS n_validada_en,
           us.nombre_completo AS n_solicitada_por_nombre
      FROM facturas_electronicas f
      LEFT JOIN notas_credito_electronicas n ON n.factura_id = f.id
      LEFT JOIN usuarios us ON us.id = n.solicitada_por_id
"""

# Un conjunto envía un documento a la vez: el proveedor bloquea los envíos mientras otro
# está pendiente. Las tomas más viejas que el abandono se consideran libres.
_SIN_OTRO_EN_CURSO = """
    NOT EXISTS (SELECT 1 FROM facturas_electronicas o
                 WHERE o.conjunto_id = {alias}.conjunto_id AND o.tomada_en > %(libre)s)
    AND NOT EXISTS (SELECT 1 FROM notas_credito_electronicas o
                     WHERE o.conjunto_id = {alias}.conjunto_id AND o.tomada_en > %(libre)s)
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
        factus_modo=ModoFacturacion(f["factus_modo"]) if f["factus_modo"] else None,
        factus_secreto_ref=f["factus_secreto_ref"],
        factus_secreto_pista=f["factus_secreto_pista"],
        factus_rango_factura=f["factus_rango_factura"],
        factus_rango_nota_credito=f["factus_rango_nota_credito"],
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
        valor_recaudado=int(f["valor_recaudado"]),
    )


def _nota(f: Fila) -> NotaCredito | None:
    if f["n_id"] is None:
        return None
    estado = EstadoNotaCredito(f["n_estado"])
    return NotaCredito(
        id=f["n_id"],
        factura_id=f["id"],
        codigo_correccion=f["n_codigo"],
        motivo=f["n_motivo"],
        referencia=f["n_referencia"],
        estado=estado,
        numero=f["n_numero"],
        cufe=f["n_cufe"],
        url_publica=f["n_url_publica"],
        intentos=f["n_intentos"],
        ultimo_error=f["n_ultimo_error"],
        detalle_rechazo=(
            detalle_de_respuesta(f["n_respuesta"])
            if estado == EstadoNotaCredito.RECHAZADA
            else None
        ),
        solicitada_por_nombre=f["n_solicitada_por_nombre"],
        creada_en=f["n_creada_en"],
        validada_en=f["n_validada_en"],
    )


def _factura(f: Fila) -> FacturaElectronica:
    estado = EstadoFactura(f["estado"])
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
        estado=estado,
        creada_en=f["creada_en"],
        detalle_rechazo=(
            detalle_de_respuesta(f["respuesta"]) if estado == EstadoFactura.RECHAZADA else None
        ),
        descripcion=f["descripcion"],
        medio_pago=MedioPagoFactura(f["medio_pago"]),
        referencia=f["referencia"],
        reenvios=f["reenvios"],
        modo=ModoFacturacion(f["modo"]) if f["modo"] else None,
        numero=f["numero"],
        url_publica=f["url_publica"],
        qr_url=f["qr_url"],
        validada_en=f["validada_en"],
        intentos=f["intentos"],
        proximo_intento=f["proximo_intento"],
        ultimo_error=f["ultimo_error"],
        anulada_en=f["anulada_en"],
        nota_credito=_nota(f) if "n_id" in f else None,
        tomada_en=f["tomada_en"],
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
                   comprobante_egreso = %s, empresa_software = %s, factus_modo = %s,
                   factus_secreto_ref = %s, factus_secreto_pista = %s,
                   factus_rango_factura = %s, factus_rango_nota_credito = %s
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
                c.factus_modo,
                c.factus_secreto_ref,
                c.factus_secreto_pista,
                c.factus_rango_factura,
                c.factus_rango_nota_credito,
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
                "clave_parqueadero": CLAVE_REEMBOLSO_PARQUEADERO,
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
                    "tipo": f["tipo"],
                    "tipoDocumento": f["tipo_documento"],
                    "nombre": f["nombre"],
                    "documento": f["documento"],
                    "correo": f["correo"],
                },
                descripcion=f["descripcion"],
                medio_pago=MedioPagoFactura(f["medio_pago"]),
            )
            for f in filas
        ]

    async def registrar_factura(self, nueva: NuevaFactura) -> None:
        factura_id = uuid4()
        await self._ejecutar(
            """
            INSERT INTO facturas_electronicas (id, referencia, conjunto_id, origen, origen_id,
                                               adquiriente, base, iva, total, porcentaje_iva,
                                               estado, creada_en, descripcion, medio_pago)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDIENTE', %s, %s, %s)
            ON CONFLICT (conjunto_id, origen, origen_id) DO NOTHING
            """,
            (
                factura_id,
                referencia_factura(factura_id, 0),
                nueva.conjunto_id,
                nueva.origen,
                nueva.origen_id,
                Jsonb(dict(nueva.adquiriente)),
                nueva.base,
                nueva.iva,
                nueva.base + nueva.iva,
                nueva.porcentaje_iva,
                nueva.creada_en,
                nueva.descripcion,
                nueva.medio_pago,
            ),
        )

    async def facturas(
        self, conjunto_id: UUID, estado: EstadoFactura | None
    ) -> Sequence[FacturaElectronica]:
        sql = f"{_CONSULTA_FACTURAS} WHERE f.conjunto_id = %s"
        parametros: list[object] = [conjunto_id]
        if estado is not None:
            sql += " AND f.estado = %s"
            parametros.append(estado)
        filas = await self._todos(f"{sql} ORDER BY f.creada_en DESC LIMIT 500", parametros)
        return [_factura(f) for f in filas]

    async def factura(self, conjunto_id: UUID, factura_id: UUID) -> FacturaElectronica | None:
        fila = await self._uno(
            f"{_CONSULTA_FACTURAS} WHERE f.conjunto_id = %s AND f.id = %s",
            (conjunto_id, factura_id),
        )
        return _factura(fila) if fila else None

    async def factura_de_origen(
        self, conjunto_id: UUID, origen: OrigenFactura, origen_id: UUID
    ) -> FacturaElectronica | None:
        fila = await self._uno(
            f"{_CONSULTA_FACTURAS} WHERE f.conjunto_id = %s AND f.origen = %s AND f.origen_id = %s",
            (conjunto_id, origen, origen_id),
        )
        return _factura(fila) if fila else None

    async def tomar_factura(
        self, ahora: datetime, libre_desde: datetime
    ) -> FacturaElectronica | None:
        """Toma la próxima factura por enviar de un conjunto sin otro envío en curso y le
        fija el ambiente con que se envía."""
        fila = await self._uno(
            f"""
            WITH elegida AS (
                SELECT f.id FROM facturas_electronicas f
                  JOIN configuracion_contable cc ON cc.conjunto_id = f.conjunto_id
                  JOIN conjuntos c ON c.id = f.conjunto_id AND c.activo
                 WHERE f.estado IN ('PENDIENTE', 'ENVIADA')
                   AND cc.factus_secreto_ref IS NOT NULL
                   AND (f.proximo_intento IS NULL OR f.proximo_intento <= %(ahora)s)
                   AND (f.tomada_en IS NULL OR f.tomada_en <= %(libre)s)
                   AND {_SIN_OTRO_EN_CURSO.format(alias="f")}
                 ORDER BY f.proximo_intento NULLS FIRST, f.creada_en
                 LIMIT 1
                 FOR UPDATE OF f SKIP LOCKED
            )
            UPDATE facturas_electronicas f
               SET tomada_en = %(ahora)s,
                   modo = COALESCE(f.modo, cc.factus_modo),
                   proveedor_tecnologico = 'FACTUS'
              FROM elegida, configuracion_contable cc
             WHERE f.id = elegida.id AND cc.conjunto_id = f.conjunto_id
            RETURNING f.id, f.conjunto_id
            """,
            {"ahora": ahora, "libre": libre_desde},
        )
        if fila is None:
            return None
        return await self.factura(fila["conjunto_id"], fila["id"])

    async def tomar_nota_credito(
        self, ahora: datetime, libre_desde: datetime
    ) -> tuple[NotaCredito, FacturaElectronica] | None:
        fila = await self._uno(
            f"""
            WITH elegida AS (
                SELECT n.id FROM notas_credito_electronicas n
                  -- La nota referencia el número de la factura: espera a que la DIAN la valide.
                  JOIN facturas_electronicas fa ON fa.id = n.factura_id AND fa.estado = 'ACEPTADA'
                  JOIN configuracion_contable cc ON cc.conjunto_id = n.conjunto_id
                  JOIN conjuntos c ON c.id = n.conjunto_id AND c.activo
                 WHERE n.estado IN ('PENDIENTE', 'ENVIADA')
                   AND cc.factus_secreto_ref IS NOT NULL
                   AND (n.proximo_intento IS NULL OR n.proximo_intento <= %(ahora)s)
                   AND (n.tomada_en IS NULL OR n.tomada_en <= %(libre)s)
                   AND {_SIN_OTRO_EN_CURSO.format(alias="n")}
                 ORDER BY n.proximo_intento NULLS FIRST, n.creada_en
                 LIMIT 1
                 FOR UPDATE OF n SKIP LOCKED
            )
            UPDATE notas_credito_electronicas n
               -- La nota va al mismo ambiente en que se emitió la factura que corrige.
               SET tomada_en = %(ahora)s, modo = COALESCE(n.modo, fa.modo, cc.factus_modo)
              FROM elegida, configuracion_contable cc, facturas_electronicas fa
             WHERE n.id = elegida.id AND cc.conjunto_id = n.conjunto_id AND fa.id = n.factura_id
            RETURNING n.factura_id, n.conjunto_id
            """,
            {"ahora": ahora, "libre": libre_desde},
        )
        if fila is None:
            return None
        factura = await self.factura(fila["conjunto_id"], fila["factura_id"])
        if factura is None or factura.nota_credito is None:
            return None
        return factura.nota_credito, factura

    async def cerrar_factura(self, factura_id: UUID, cierre: CierreEnvio) -> bool:
        # Una factura anulada mientras se enviaba no vuelve a otro estado.
        filas = await self._ejecutar(
            """
            UPDATE facturas_electronicas
               SET estado = %s, numero = COALESCE(%s, numero), cufe = COALESCE(%s, cufe),
                   url_publica = COALESCE(%s, url_publica), qr_url = COALESCE(%s, qr_url),
                   respuesta = %s, validada_en = %s, intentos = %s, proximo_intento = %s,
                   ultimo_error = %s, tomada_en = NULL, actualizada_en = %s
             WHERE id = %s AND estado <> 'ANULADA'
            """,
            (
                cierre.estado,
                cierre.numero,
                cierre.cufe,
                cierre.url_publica,
                cierre.qr_url,
                Jsonb(dict(cierre.respuesta)) if cierre.respuesta is not None else None,
                cierre.validada_en,
                cierre.intentos,
                cierre.proximo_intento,
                cierre.ultimo_error,
                cierre.ahora,
                factura_id,
            ),
        )
        return filas == 1

    async def cerrar_nota_credito(self, nota_id: UUID, cierre: CierreEnvio) -> None:
        await self._ejecutar(
            """
            UPDATE notas_credito_electronicas
               SET estado = %s, numero = COALESCE(%s, numero), cufe = COALESCE(%s, cufe),
                   url_publica = COALESCE(%s, url_publica), respuesta = %s, validada_en = %s,
                   intentos = %s, proximo_intento = %s, ultimo_error = %s, tomada_en = NULL,
                   actualizada_en = %s
             WHERE id = %s
            """,
            (
                cierre.estado,
                cierre.numero,
                cierre.cufe,
                cierre.url_publica,
                Jsonb(dict(cierre.respuesta)) if cierre.respuesta is not None else None,
                cierre.validada_en,
                cierre.intentos,
                cierre.proximo_intento,
                cierre.ultimo_error,
                cierre.ahora,
                nota_id,
            ),
        )

    async def bloquear_factura(self, factura_id: UUID) -> None:
        await self._uno(
            "SELECT id FROM facturas_electronicas WHERE id = %s FOR UPDATE", (factura_id,)
        )

    async def anular_factura(self, factura_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE facturas_electronicas
               SET estado = 'ANULADA', anulada_en = %s, actualizada_en = %s,
                   proximo_intento = NULL, tomada_en = NULL
             WHERE id = %s
            """,
            (ahora, ahora, factura_id),
        )

    async def reenviar_factura(
        self,
        factura_id: UUID,
        adquiriente: Mapping[str, object],
        referencia: str,
        ahora: datetime,
    ) -> None:
        """Vuelve a poner por enviar una factura rechazada, con referencia nueva."""
        await self._ejecutar(
            """
            UPDATE facturas_electronicas
               SET estado = 'PENDIENTE', adquiriente = %s, reenvios = reenvios + 1,
                   referencia = %s,
                   respuesta = NULL, ultimo_error = NULL, intentos = 0, proximo_intento = NULL,
                   numero = NULL, cufe = NULL, url_publica = NULL, qr_url = NULL,
                   tomada_en = NULL, actualizada_en = %s
             WHERE id = %s AND estado = 'RECHAZADA'
            """,
            (Jsonb(dict(adquiriente)), referencia, ahora, factura_id),
        )

    async def crear_nota_credito(self, nueva: NuevaNotaCredito) -> None:
        await self._ejecutar(
            """
            INSERT INTO notas_credito_electronicas (id, conjunto_id, factura_id,
                                                    codigo_correccion, motivo, referencia,
                                                    estado, solicitada_por_id, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, 'PENDIENTE', %s, %s)
            """,
            (
                nueva.id,
                nueva.conjunto_id,
                nueva.factura_id,
                nueva.codigo_correccion,
                nueva.motivo,
                nueva.referencia,
                nueva.solicitada_por_id,
                nueva.creada_en,
            ),
        )

    async def descartar_nota_credito(self, nota_id: UUID) -> None:
        """Borra una nota que no se envió porque su factura nunca quedó validada."""
        await self._ejecutar(
            "DELETE FROM notas_credito_electronicas WHERE id = %s AND estado = 'PENDIENTE'",
            (nota_id,),
        )

    async def reenviar_nota_credito(self, nota_id: UUID, referencia: str, ahora: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE notas_credito_electronicas
               SET estado = 'PENDIENTE', reenvios = reenvios + 1, referencia = %s,
                   respuesta = NULL, ultimo_error = NULL, intentos = 0, proximo_intento = NULL,
                   numero = NULL, cufe = NULL, url_publica = NULL, tomada_en = NULL,
                   actualizada_en = %s
             WHERE id = %s AND estado = 'RECHAZADA'
            """,
            (referencia, ahora, nota_id),
        )
