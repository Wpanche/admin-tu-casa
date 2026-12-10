"""Repositorio PostgreSQL de las reservas de zonas y celdas para externos."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.enums import ModoWompi, TipoDocumentoAdquiriente, TipoVehiculo
from app.domain.reservas_externas import (
    ESTADOS_ABIERTOS,
    ESTADOS_VIVOS,
    CanceladaPor,
    EstadoPagoExterno,
    EstadoReservaExterna,
    FranjaExterna,
    MetodoPagoExterno,
    NuevaReservaExterna,
    PagoReservaExterna,
    RecursoExterno,
    ReservaExterna,
    Solicitante,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase

_VIVOS = [str(e) for e in ESTADOS_VIVOS]
_ABIERTOS = [str(e) for e in ESTADOS_ABIERTOS]
# Estados de las reservas de residentes que ocupan la franja (pendientes y confirmadas).
_RESIDENTES_ACTIVOS = ["PENDIENTE_PAGO", "APROBADA", "CONFIRMADA"]

_CONSULTA = """
    SELECT r.*, COALESCE(z.nombre, p.codigo) AS recurso_nombre
      FROM reservas_externas r
      LEFT JOIN zonas_comunes z ON z.id = r.zona_comun_id
      LEFT JOIN parqueaderos p ON p.id = r.parqueadero_id
"""


def _reserva(f: Fila) -> ReservaExterna:
    recurso = RecursoExterno(f["recurso"])
    solicitante = (
        None
        if f["anonimizada_en"] is not None
        else Solicitante(
            nombre=f["nombre"],
            tipo_documento=TipoDocumentoAdquiriente(f["tipo_documento"]),
            documento=f["documento"],
            correo=str(f["correo"]),
            telefono=f["telefono"],
        )
    )
    return ReservaExterna(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        franja=FranjaExterna(
            recurso=recurso,
            recurso_id=f["zona_comun_id"]
            if recurso == RecursoExterno.ZONA
            else f["parqueadero_id"],
            fecha=f["fecha"],
            desde=f["desde"],
            hasta=f["hasta"],
            hora_inicio=f["hora_inicio"],
            hora_fin=f["hora_fin"],
            asistentes=f["asistentes"],
            dias=f["dias"],
            tipo_vehiculo=TipoVehiculo(f["tipo_vehiculo"]) if f["tipo_vehiculo"] else None,
            placa=f["placa"],
        ),
        recurso_nombre=f["recurso_nombre"],
        solicitante=solicitante,
        observaciones=f["observaciones"],
        valor=int(f["valor"]),
        estado=EstadoReservaExterna(f["estado"]),
        pagar_antes=f["pagar_antes"],
        motivo=f["motivo"],
        resuelta_en=f["resuelta_en"],
        pagada_en=f["pagada_en"],
        cancelada_por=CanceladaPor(f["cancelada_por"]) if f["cancelada_por"] else None,
        creada_en=f["creada_en"],
    )


def _pago(f: Fila) -> PagoReservaExterna:
    return PagoReservaExterna(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        reserva_id=f["reserva_id"],
        metodo=MetodoPagoExterno(f["metodo"]),
        monto=int(f["monto"]),
        referencia=f["referencia"],
        wompi_transaccion_id=f["wompi_transaccion_id"],
        referencia_transferencia=f["referencia_transferencia"],
        estado=EstadoPagoExterno(f["estado"]),
        motivo_rechazo=f["motivo_rechazo"],
        creado_en=f["creado_en"],
    )


class RepositorioReservasExternasPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaReservaExterna, ahora: datetime) -> UUID:
        f = nueva.franja
        s = nueva.solicitante
        es_zona = f.recurso == RecursoExterno.ZONA
        fila = await self._uno_obligatorio(
            """
            INSERT INTO reservas_externas (
                conjunto_id, recurso, zona_comun_id, parqueadero_id, fecha, hora_inicio,
                hora_fin, dias, desde, hasta, asistentes, tipo_vehiculo, placa, nombre,
                tipo_documento, documento, correo, telefono, observaciones, valor, estado,
                token_hash, acepta_reglamento, autoriza_datos, creada_en, actualizada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, 'SOLICITADA', %s, true, true, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                str(f.recurso),
                f.recurso_id if es_zona else None,
                None if es_zona else f.recurso_id,
                f.fecha,
                f.hora_inicio,
                f.hora_fin,
                f.dias,
                f.desde,
                f.hasta,
                f.asistentes,
                str(f.tipo_vehiculo) if f.tipo_vehiculo else None,
                f.placa,
                s.nombre,
                str(s.tipo_documento),
                s.documento,
                s.correo,
                s.telefono,
                nueva.observaciones,
                nueva.valor,
                nueva.token_hash,
                ahora,
                ahora,
            ),
        )
        identificador: UUID = fila["id"]
        return identificador

    async def reserva(
        self, conjunto_id: UUID, reserva_id: UUID, *, bloquear: bool = False
    ) -> ReservaExterna | None:
        bloqueo = " FOR UPDATE OF r" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA} WHERE r.conjunto_id = %s AND r.id = %s{bloqueo}",
            (conjunto_id, reserva_id),
        )
        return _reserva(fila) if fila else None

    async def por_token(self, token_hash: str, *, bloquear: bool = False) -> ReservaExterna | None:
        bloqueo = " FOR UPDATE OF r" if bloquear else ""
        fila = await self._uno(f"{_CONSULTA} WHERE r.token_hash = %s{bloqueo}", (token_hash,))
        return _reserva(fila) if fila else None

    async def listar(self, conjunto_id: UUID, desde: datetime) -> Sequence[ReservaExterna]:
        filas = await self._todos(
            f"""{_CONSULTA}
             WHERE r.conjunto_id = %s AND (r.hasta > %s OR r.estado = ANY(%s))
             ORDER BY r.desde, r.creada_en
            """,
            (conjunto_id, desde, _ABIERTOS),
        )
        return [_reserva(f) for f in filas]

    async def abiertas(self, conjunto_id: UUID, correo: str | None = None) -> int:
        fila = await self._uno_obligatorio(
            "SELECT count(*) AS total FROM reservas_externas "
            "WHERE conjunto_id = %s AND estado = ANY(%s) "
            "AND (%s::citext IS NULL OR correo = %s::citext)",
            (conjunto_id, _ABIERTOS, correo, correo),
        )
        return int(fila["total"])

    async def cruza_zona(
        self, conjunto_id: UUID, zona_id: UUID, desde: datetime, hasta: datetime
    ) -> bool:
        # Las reservas de residentes guardan fecha y horas locales: la sesión usa la zona
        # horaria del conjunto, así ``fecha + hora`` se convierte al instante correcto.
        fila = await self._uno(
            """
            SELECT 1 FROM reservas_externas
             WHERE conjunto_id = %s AND zona_comun_id = %s AND estado = ANY(%s)
               AND desde < %s AND hasta > %s
            UNION ALL
            SELECT 1 FROM reservas_zona
             WHERE conjunto_id = %s AND zona_comun_id = %s AND estado = ANY(%s)
               AND (fecha_reserva + hora_inicio)::timestamptz < %s
               AND fin_franja(fecha_reserva, hora_inicio, hora_fin)::timestamptz > %s
             LIMIT 1
            """,
            (
                conjunto_id,
                zona_id,
                _VIVOS,
                hasta,
                desde,
                conjunto_id,
                zona_id,
                _RESIDENTES_ACTIVOS,
                hasta,
                desde,
            ),
        )
        return fila is not None

    async def cruza_celda(
        self, conjunto_id: UUID, parqueadero_id: UUID, desde: datetime, hasta: datetime
    ) -> bool:
        fila = await self._uno(
            "SELECT 1 FROM reservas_externas WHERE conjunto_id = %s AND parqueadero_id = %s "
            "AND estado = ANY(%s) AND desde < %s AND hasta > %s LIMIT 1",
            (conjunto_id, parqueadero_id, _VIVOS, hasta, desde),
        )
        return fila is not None

    async def vivas_en(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[ReservaExterna]:
        filas = await self._todos(
            f"""{_CONSULTA}
             WHERE r.conjunto_id = %s AND r.estado = ANY(%s) AND r.desde < %s AND r.hasta > %s
             ORDER BY r.desde
            """,
            (conjunto_id, _VIVOS, hasta, desde),
        )
        return [_reserva(f) for f in filas]

    async def resolver(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        estado: EstadoReservaExterna,
        usuario_id: UUID,
        pagar_antes: datetime | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE reservas_externas
               SET estado = %s, resuelta_por_id = %s, resuelta_en = %s, pagar_antes = %s,
                   motivo = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (str(estado), usuario_id, ahora, pagar_antes, motivo, ahora, conjunto_id, reserva_id),
        )

    async def cambiar_estado(
        self, conjunto_id: UUID, reserva_id: UUID, estado: EstadoReservaExterna, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE reservas_externas SET estado = %s, actualizada_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (str(estado), ahora, conjunto_id, reserva_id),
        )

    async def confirmar_pago(self, conjunto_id: UUID, reserva_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            "UPDATE reservas_externas SET estado = 'CONFIRMADA', pagada_en = %s, "
            "actualizada_en = %s WHERE conjunto_id = %s AND id = %s",
            (ahora, ahora, conjunto_id, reserva_id),
        )

    async def cancelar(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        por: CanceladaPor,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE reservas_externas
               SET estado = 'CANCELADA', cancelada_por = %s, cancelada_en = %s, motivo = %s,
                   actualizada_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (str(por), ahora, motivo, ahora, conjunto_id, reserva_id),
        )

    async def vencer(self, ahora: datetime) -> Sequence[ReservaExterna]:
        # Bloquea y salta las que otra transacción está resolviendo (un pago que llega).
        filas = await self._todos(
            """
            WITH vencidas AS (
                SELECT r.id FROM reservas_externas r
                  JOIN configuracion_zonas cz ON cz.conjunto_id = r.conjunto_id
                 WHERE (r.estado = 'SOLICITADA'
                        AND (r.creada_en + make_interval(hours => cz.horas_vencimiento_pendiente)
                             <= %s OR r.desde <= %s))
                    OR (r.estado = 'APROBADA' AND r.pagar_antes <= %s)
                 ORDER BY r.creada_en LIMIT 1000
                 FOR UPDATE OF r SKIP LOCKED
            )
            UPDATE reservas_externas r SET estado = 'VENCIDA', actualizada_en = %s
              FROM vencidas v WHERE r.id = v.id
            RETURNING r.id, r.conjunto_id
            """,
            (ahora, ahora, ahora, ahora),
        )
        reservas = []
        for f in filas:
            reserva = await self.reserva(f["conjunto_id"], f["id"])
            if reserva is not None:
                reservas.append(reserva)
        return reservas

    async def anonimizar(self, conjunto_id: UUID, limite: datetime, ahora: datetime) -> int:
        cursor = await self._conexion.execute(
            """
            UPDATE reservas_externas
               SET nombre = NULL, documento = NULL, correo = NULL, telefono = NULL,
                   placa = NULL, observaciones = NULL, anonimizada_en = %s, actualizada_en = %s
             WHERE conjunto_id = %s AND anonimizada_en IS NULL AND hasta <= %s
            """,
            # Cumplida la retención se borra en cualquier estado: una transferencia que nadie
            # revisó no justifica guardar los datos del externo indefinidamente.
            (ahora, ahora, conjunto_id, limite),
        )
        return cursor.rowcount

    # -- pagos ---------------------------------------------------------------------------

    async def crear_pago(
        self,
        conjunto_id: UUID,
        reserva_id: UUID,
        metodo: MetodoPagoExterno,
        monto: int,
        referencia: str,
        estado: EstadoPagoExterno,
        referencia_transferencia: str | None,
        wompi_modo: ModoWompi | None,
        ahora: datetime,
    ) -> PagoReservaExterna | None:
        # El índice único parcial impide reportar dos veces la misma transferencia.
        fila = await self._uno(
            """
            INSERT INTO pagos_reserva_externa (
                conjunto_id, reserva_id, metodo, monto, referencia, estado,
                referencia_transferencia, wompi_modo, creado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING *
            """,
            (
                conjunto_id,
                reserva_id,
                str(metodo),
                monto,
                referencia,
                str(estado),
                referencia_transferencia,
                str(wompi_modo) if wompi_modo else None,
                ahora,
                ahora,
            ),
        )
        return _pago(fila) if fila else None

    async def pago(
        self, conjunto_id: UUID, pago_id: UUID, *, bloquear: bool = False
    ) -> PagoReservaExterna | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT * FROM pagos_reserva_externa WHERE conjunto_id = %s AND id = %s{bloqueo}",
            (conjunto_id, pago_id),
        )
        return _pago(fila) if fila else None

    async def pago_por_referencia(
        self, referencia: str, *, bloquear: bool = False
    ) -> PagoReservaExterna | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT * FROM pagos_reserva_externa WHERE referencia = %s{bloqueo}", (referencia,)
        )
        return _pago(fila) if fila else None

    async def pagos(self, conjunto_id: UUID, reserva_id: UUID) -> Sequence[PagoReservaExterna]:
        filas = await self._todos(
            "SELECT * FROM pagos_reserva_externa WHERE conjunto_id = %s AND reserva_id = %s "
            "ORDER BY creado_en",
            (conjunto_id, reserva_id),
        )
        return [_pago(f) for f in filas]

    async def pagos_en_revision(self, conjunto_id: UUID) -> Sequence[PagoReservaExterna]:
        filas = await self._todos(
            "SELECT * FROM pagos_reserva_externa WHERE conjunto_id = %s "
            "AND estado = 'EN_REVISION' ORDER BY creado_en",
            (conjunto_id,),
        )
        return [_pago(f) for f in filas]

    async def pagos_pendientes_wompi(self, antes: datetime) -> Sequence[PagoReservaExterna]:
        filas = await self._todos(
            "SELECT * FROM pagos_reserva_externa WHERE metodo = 'WOMPI' AND estado = 'PENDIENTE' "
            "AND creado_en <= %s ORDER BY creado_en LIMIT 500",
            (antes,),
        )
        return [_pago(f) for f in filas]

    async def registrar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, transaccion_id: str, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE pagos_reserva_externa SET wompi_transaccion_id = %s, actualizado_en = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (transaccion_id, ahora, conjunto_id, pago_id),
        )

    async def resolver_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPagoExterno,
        usuario_id: UUID | None,
        motivo: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pagos_reserva_externa
               SET estado = %s, revisado_por_id = COALESCE(%s, revisado_por_id),
                   motivo_rechazo = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s
            """,
            (str(estado), usuario_id, motivo, ahora, conjunto_id, pago_id),
        )

    async def anular_pagos_pendientes(
        self, conjunto_id: UUID, reserva_id: UUID, ahora: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE pagos_reserva_externa SET estado = 'ANULADO', actualizado_en = %s "
            "WHERE conjunto_id = %s AND reserva_id = %s AND estado = 'PENDIENTE' "
            "AND wompi_transaccion_id IS NULL",
            (ahora, conjunto_id, reserva_id),
        )
