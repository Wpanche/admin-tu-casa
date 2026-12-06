"""Repositorio PostgreSQL de las alertas de control."""

from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

from app.domain.enums import TipoAlertaControl
from app.domain.transparencia import (
    AlertaControl,
    ConfiguracionAuditoria,
    HechoControl,
    NuevaAlerta,
)
from app.infrastructure.repositories.base import Fila, Filtros, RepositorioBase


def _alerta(f: Fila) -> AlertaControl:
    return AlertaControl(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        tipo=TipoAlertaControl(f["tipo"]),
        entidad_id=f["entidad_id"],
        descripcion=f["descripcion"],
        valor=int(f["valor"]) if f["valor"] is not None else None,
        fecha=f["fecha"],
        creada_en=f["creada_en"],
    )


class RepositorioAlertasPostgres(RepositorioBase):
    async def registrar(self, nueva: NuevaAlerta) -> AlertaControl | None:
        f = await self._uno(
            """
            INSERT INTO alertas_control (conjunto_id, tipo, entidad_id, descripcion, valor, fecha,
                creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, tipo, entidad_id) DO NOTHING
            RETURNING *
            """,
            (
                nueva.conjunto_id,
                str(nueva.tipo),
                nueva.entidad_id,
                nueva.descripcion,
                nueva.valor,
                nueva.fecha,
                nueva.creada_en,
            ),
        )
        return _alerta(f) if f else None

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        tipo: TipoAlertaControl | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[AlertaControl]:
        filtros = Filtros("conjunto_id = %s", conjunto_id)
        if tipo is not None:
            filtros.y("tipo = %s", str(tipo))
        if desde is not None:
            filtros.y("fecha >= %s", desde)
        if hasta is not None:
            filtros.y("fecha <= %s", hasta)
        filas = await self._todos(
            f"SELECT * FROM alertas_control WHERE {filtros.sql} "
            "ORDER BY fecha DESC, creada_en DESC LIMIT 2000",
            filtros.parametros,
        )
        return [_alerta(f) for f in filas]

    async def hechos(
        self, conjunto_id: UUID, configuracion: ConfiguracionAuditoria, hoy: date, desde: date
    ) -> Sequence[HechoControl]:
        respaldo = hoy - timedelta(days=configuracion.dias_respaldo_pagos)
        ligar = hoy - timedelta(days=configuracion.dias_ligar_debitos)
        filas = await self._todos(
            """
            SELECT 'PAGO_SIN_RESPALDO' AS tipo, p.id, p.monto AS valor, p.fecha_pago AS fecha,
                   btrim(un.torre_bloque || ' ' || un.numero) AS referencia
              FROM pagos_cuota p JOIN unidades un ON un.id = p.unidad_id
             WHERE p.conjunto_id = %(c)s AND p.estado = 'APROBADO'
               AND p.canal IN ('LLAVE_BRE_B', 'COMPROBANTE') AND p.movimiento_bancario_id IS NULL
               AND p.fecha_pago BETWEEN %(desde)s AND %(respaldo)s
            UNION ALL
            -- Sin la placa: la alerta no se anonimiza con el cobro (Ley 1581).
            SELECT 'EXONERACION_ALTA', k.id, k.valor_calculado, k.resuelto_en::date,
                   'cobro ' || k.anio || '-' || lpad(k.numero::text, 6, '0') || ': '
                   || coalesce(k.motivo_exoneracion, '')
              FROM cobros_parqueadero k
             WHERE k.conjunto_id = %(c)s AND k.estado = 'EXONERADO'
               AND %(umbral)s::bigint IS NOT NULL AND k.valor_calculado > %(umbral)s::bigint
               AND k.resuelto_en::date >= %(desde)s
            UNION ALL
            SELECT 'DIFERENCIA_CAJA', t.id, t.diferencia, t.cierre::date, us.nombre_completo
              FROM turnos_caja t JOIN usuarios us ON us.id = t.guarda_id
             WHERE t.conjunto_id = %(c)s AND t.cierre IS NOT NULL AND t.diferencia <> 0
               AND t.cierre::date >= %(desde)s
            UNION ALL
            SELECT 'CAMBIO_CONFIGURACION', s.id, NULL, s.aplicada_en::date,
                   array_to_string(s.secciones, ', ')
              FROM solicitudes_cambio s
             WHERE s.conjunto_id = %(c)s AND s.estado = 'APROBADA' AND s.aplicada_en IS NOT NULL
               AND s.tipo = 'APROBACION' AND s.aplicada_en::date >= %(desde)s
            UNION ALL
            SELECT 'DEBITO_SIN_EGRESO', m.id, m.valor, m.fecha, m.descripcion
              FROM movimientos_bancarios m
             WHERE m.conjunto_id = %(c)s AND m.naturaleza = 'DEBITO' AND NOT m.conciliado
               AND m.fecha BETWEEN %(desde)s AND %(ligar)s
             ORDER BY 4, 1
            """,
            {
                "c": conjunto_id,
                "desde": desde,
                "respaldo": respaldo,
                "ligar": ligar,
                "umbral": configuracion.umbral_exoneracion,
            },
        )
        return [
            HechoControl(
                tipo=TipoAlertaControl(f["tipo"]),
                entidad_id=f["id"],
                valor=int(f["valor"]) if f["valor"] is not None else None,
                fecha=f["fecha"],
                referencia=" ".join(str(f["referencia"] or "").split()),
            )
            for f in filas
        ]
