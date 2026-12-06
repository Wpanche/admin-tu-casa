"""Repositorios de cobros de parqueadero, pagos y turnos de caja (SQL explícito)."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from app.domain.enums import (
    CausaPagoDuplicado,
    EstadoCobro,
    EstadoPago,
    EstadoPagoDuplicado,
    MetodoPago,
    ModoWompi,
    ResolucionPagoDuplicado,
    TipoVehiculo,
)
from app.domain.parqueaderos import (
    CierrePagoDuplicado,
    Cobro,
    Liquidacion,
    NuevoCobro,
    NuevoPago,
    Pago,
    PagoDuplicado,
    TurnoCaja,
)
from app.domain.puertos import FiltroCobros, LineaRecaudo
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros, RepositorioBase

_CONSECUTIVO_COBRO = "COBRO_PARQUEADERO"

_COLUMNAS_COBRO = f"""
    c.id, c.conjunto_id, c.anio, c.numero, c.ocupacion_id, p.codigo AS parqueadero_codigo,
    c.unidad_visitada_id, {ETIQUETA_UNIDAD}, c.placa, c.tipo_vehiculo, c.entrada, c.salida,
    c.minutos_totales, c.minutos_gratis, c.minutos_cobrados, c.valor_calculado, c.tarifa_id,
    c.valor_final, c.estado, c.motivo_exoneracion, c.resuelto_en, c.token_comprobante,
    c.liquidado_por_id, c.en_salida, c.creado_en, c.complementa_cobro_id
"""
_DESDE_COBROS = """
      FROM cobros_parqueadero c
      JOIN ocupaciones_parqueadero o ON o.id = c.ocupacion_id
      JOIN parqueaderos p ON p.id = o.parqueadero_id
      JOIN unidades un ON un.id = c.unidad_visitada_id
"""
_CONSULTA_COBROS = f"SELECT {_COLUMNAS_COBRO} {_DESDE_COBROS}"


def _cobro(fila: Fila, prefijo: str = "") -> Cobro:
    return Cobro(
        id=fila[f"{prefijo}id"],
        conjunto_id=fila[f"{prefijo}conjunto_id"],
        anio=int(fila[f"{prefijo}anio"]),
        numero=int(fila[f"{prefijo}numero"]),
        ocupacion_id=fila[f"{prefijo}ocupacion_id"],
        parqueadero_codigo=fila[f"{prefijo}parqueadero_codigo"],
        unidad_visitada_id=fila[f"{prefijo}unidad_visitada_id"],
        unidad_etiqueta=fila[f"{prefijo}unidad_etiqueta"],
        placa=fila[f"{prefijo}placa"],
        tipo_vehiculo=TipoVehiculo(fila[f"{prefijo}tipo_vehiculo"]),
        entrada=fila[f"{prefijo}entrada"],
        salida=fila[f"{prefijo}salida"],
        liquidacion=Liquidacion(
            minutos_totales=int(fila[f"{prefijo}minutos_totales"]),
            minutos_gratis=int(fila[f"{prefijo}minutos_gratis"]),
            minutos_cobrados=int(fila[f"{prefijo}minutos_cobrados"]),
            valor=int(fila[f"{prefijo}valor_calculado"]),
        ),
        tarifa_id=fila[f"{prefijo}tarifa_id"],
        valor_final=int(fila[f"{prefijo}valor_final"]),
        estado=EstadoCobro(fila[f"{prefijo}estado"]),
        motivo_exoneracion=fila[f"{prefijo}motivo_exoneracion"],
        resuelto_en=fila[f"{prefijo}resuelto_en"],
        token_comprobante=fila[f"{prefijo}token_comprobante"],
        liquidado_por_id=fila[f"{prefijo}liquidado_por_id"],
        en_salida=fila[f"{prefijo}en_salida"],
        creado_en=fila[f"{prefijo}creado_en"],
        complementa_cobro_id=fila[f"{prefijo}complementa_cobro_id"],
    )


_COLUMNAS_PAGO = (
    "id, conjunto_id, cobro_id, metodo, monto, referencia, wompi_transaccion_id, wompi_modo, "
    "referencia_transferencia, estado, recibido_por_id, pagado_por_id, turno_caja_id, "
    "creado_en, actualizado_en, movimiento_bancario_id, conciliado_en"
)


def _pago(fila: Fila, prefijo: str = "") -> Pago:
    modo = fila[f"{prefijo}wompi_modo"]
    return Pago(
        id=fila[f"{prefijo}id"],
        conjunto_id=fila[f"{prefijo}conjunto_id"],
        cobro_id=fila[f"{prefijo}cobro_id"],
        metodo=MetodoPago(fila[f"{prefijo}metodo"]),
        monto=int(fila[f"{prefijo}monto"]),
        referencia=fila[f"{prefijo}referencia"],
        wompi_transaccion_id=fila[f"{prefijo}wompi_transaccion_id"],
        wompi_modo=ModoWompi(modo) if modo else None,
        referencia_transferencia=fila[f"{prefijo}referencia_transferencia"],
        estado=EstadoPago(fila[f"{prefijo}estado"]),
        recibido_por_id=fila[f"{prefijo}recibido_por_id"],
        pagado_por_id=fila[f"{prefijo}pagado_por_id"],
        turno_caja_id=fila[f"{prefijo}turno_caja_id"],
        creado_en=fila[f"{prefijo}creado_en"],
        actualizado_en=fila[f"{prefijo}actualizado_en"],
        movimiento_bancario_id=fila[f"{prefijo}movimiento_bancario_id"],
        conciliado_en=fila[f"{prefijo}conciliado_en"],
    )


_CONSULTA_DUPLICADOS = f"""
    SELECT d.id, d.conjunto_id, d.pago_id, d.cobro_id,
           c.anio || '-' || lpad(c.numero::text, 6, '0') AS cobro_consecutivo,
           c.unidad_visitada_id AS unidad_id, {ETIQUETA_UNIDAD}, pa.metodo, pa.referencia,
           pa.wompi_transaccion_id, d.monto, d.causa, d.detectado_en, d.estado, d.resolucion,
           d.motivo, d.fecha_resolucion, d.cerrado_por_id, us.nombre_completo AS cerrado_por,
           d.cerrado_en
      FROM pagos_parqueadero_duplicados d
      JOIN pagos_parqueadero pa ON pa.id = d.pago_id
      JOIN cobros_parqueadero c ON c.id = d.cobro_id
      JOIN unidades un ON un.id = c.unidad_visitada_id
      LEFT JOIN usuarios us ON us.id = d.cerrado_por_id
"""


def _duplicado(fila: Fila) -> PagoDuplicado:
    resolucion = fila["resolucion"]
    return PagoDuplicado(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        pago_id=fila["pago_id"],
        cobro_id=fila["cobro_id"],
        cobro_consecutivo=fila["cobro_consecutivo"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        metodo=MetodoPago(fila["metodo"]),
        referencia=fila["referencia"],
        wompi_transaccion_id=fila["wompi_transaccion_id"],
        monto=int(fila["monto"]),
        causa=CausaPagoDuplicado(fila["causa"]),
        detectado_en=fila["detectado_en"],
        estado=EstadoPagoDuplicado(fila["estado"]),
        resolucion=ResolucionPagoDuplicado(resolucion) if resolucion else None,
        motivo=fila["motivo"],
        fecha_resolucion=fila["fecha_resolucion"],
        cerrado_por_id=fila["cerrado_por_id"],
        cerrado_por_nombre=fila["cerrado_por"],
        cerrado_en=fila["cerrado_en"],
    )


class RepositorioCobrosPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoCobro, estado: EstadoCobro) -> Cobro:
        consecutivo = await self._uno_obligatorio(
            """
            INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo) VALUES (%s, %s, %s, 1)
            ON CONFLICT (conjunto_id, tipo, anio)
            DO UPDATE SET ultimo = consecutivos.ultimo + 1
            RETURNING ultimo
            """,
            (nuevo.conjunto_id, _CONSECUTIVO_COBRO, nuevo.anio),
        )
        liquidacion = nuevo.liquidacion
        resuelto = nuevo.creado_en if estado != EstadoCobro.PENDIENTE else None
        fila = await self._uno_obligatorio(
            """
            INSERT INTO cobros_parqueadero (conjunto_id, anio, numero, ocupacion_id,
                unidad_visitada_id, placa, tipo_vehiculo, entrada, salida, minutos_totales,
                minutos_gratis, minutos_cobrados, tarifa_id, modo_inicio_cobro, unidad_cobro,
                minutos_fraccion, valor_calculado, valor_final, estado, resuelto_en,
                liquidado_por_id, en_salida, creado_en, complementa_cobro_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.anio,
                consecutivo["ultimo"],
                nuevo.ocupacion_id,
                nuevo.unidad_visitada_id,
                nuevo.placa,
                str(nuevo.tipo_vehiculo),
                nuevo.entrada,
                nuevo.salida,
                liquidacion.minutos_totales,
                liquidacion.minutos_gratis,
                liquidacion.minutos_cobrados,
                nuevo.tarifa_id,
                str(nuevo.modo_inicio_cobro),
                str(nuevo.unidad_cobro),
                nuevo.minutos_fraccion,
                liquidacion.valor,
                liquidacion.valor,
                str(estado),
                resuelto,
                nuevo.liquidado_por_id,
                nuevo.en_salida,
                nuevo.creado_en,
                nuevo.complementa_cobro_id,
            ),
        )
        cobro = await self.por_id(nuevo.conjunto_id, fila["id"])
        if cobro is None:
            raise LookupError("No se encontró el cobro recién creado")
        return cobro

    async def por_id(
        self, conjunto_id: UUID, cobro_id: UUID, *, bloquear: bool = False
    ) -> Cobro | None:
        bloqueo = " FOR UPDATE OF c" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_COBROS} WHERE c.conjunto_id = %s AND c.id = %s{bloqueo}",
            (conjunto_id, cobro_id),
        )
        return _cobro(fila) if fila else None

    async def por_ocupacion(
        self, conjunto_id: UUID, ocupacion_id: UUID, *, bloquear: bool = False
    ) -> Cobro | None:
        bloqueo = " FOR UPDATE OF c" if bloquear else ""
        # El complemento (si existe) es el cobro vigente de la ocupación.
        fila = await self._uno(
            f"{_CONSULTA_COBROS} WHERE c.conjunto_id = %s AND c.ocupacion_id = %s "
            f"ORDER BY c.complementa_cobro_id IS NULL LIMIT 1{bloqueo}",
            (conjunto_id, ocupacion_id),
        )
        return _cobro(fila) if fila else None

    async def por_token(self, token: UUID) -> Cobro | None:
        fila = await self._uno(f"{_CONSULTA_COBROS} WHERE c.token_comprobante = %s", (token,))
        return _cobro(fila) if fila else None

    async def reliquidar(
        self,
        conjunto_id: UUID,
        cobro_id: UUID,
        salida: datetime,
        liquidacion: Liquidacion,
        tarifa_id: UUID,
        estado: EstadoCobro,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE cobros_parqueadero
               SET salida = %s, minutos_totales = %s, minutos_gratis = %s,
                   minutos_cobrados = %s, valor_calculado = %s, valor_final = %s,
                   tarifa_id = %s, estado = %s, resuelto_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'PENDIENTE'
            """,
            (
                salida,
                liquidacion.minutos_totales,
                liquidacion.minutos_gratis,
                liquidacion.minutos_cobrados,
                liquidacion.valor,
                liquidacion.valor,
                tarifa_id,
                str(estado),
                cuando if estado != EstadoCobro.PENDIENTE else None,
                conjunto_id,
                cobro_id,
            ),
        )

    async def marcar_en_salida(
        self, conjunto_id: UUID, cobro_id: UUID, liquidado_por_id: UUID
    ) -> None:
        await self._ejecutar(
            "UPDATE cobros_parqueadero SET en_salida = true, liquidado_por_id = %s "
            "WHERE conjunto_id = %s AND id = %s",
            (liquidado_por_id, conjunto_id, cobro_id),
        )

    async def resolver(
        self,
        conjunto_id: UUID,
        cobro_id: UUID,
        estado: EstadoCobro,
        valor_final: int,
        motivo: str | None,
        resuelto_por_id: UUID | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE cobros_parqueadero
               SET estado = %s, valor_final = %s, motivo_exoneracion = %s,
                   resuelto_por_id = %s, resuelto_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'PENDIENTE'
            """,
            (str(estado), valor_final, motivo, resuelto_por_id, cuando, conjunto_id, cobro_id),
        )

    async def reabrir(self, conjunto_id: UUID, cobro_id: UUID) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE cobros_parqueadero
                   SET estado = 'PENDIENTE', resuelto_por_id = NULL, resuelto_en = NULL
                 WHERE conjunto_id = %s AND id = %s AND estado = 'PAGADO'
                """,
                (conjunto_id, cobro_id),
            )
            == 1
        )

    async def listar(self, conjunto_id: UUID, filtro: FiltroCobros) -> Sequence[Cobro]:
        filtros = Filtros("c.conjunto_id = %s", conjunto_id)
        if filtro.desde is not None:
            filtros.y("c.salida >= %s", filtro.desde)
        if filtro.hasta is not None:
            filtros.y("c.salida < %s", filtro.hasta)
        if filtro.estado is not None:
            filtros.y("c.estado = %s", str(filtro.estado))
        if filtro.unidad_id is not None:
            filtros.y("c.unidad_visitada_id = %s", filtro.unidad_id)
        filas = await self._todos(
            f"{_CONSULTA_COBROS} WHERE {filtros.sql} ORDER BY c.salida DESC LIMIT 500",
            filtros.parametros,
        )
        return [_cobro(f) for f in filas]

    async def anonimizar(self, conjunto_id: UUID, antes_de: datetime, cuando: datetime) -> int:
        return await self._ejecutar(
            "UPDATE cobros_parqueadero SET placa = NULL, anonimizado_en = %s "
            "WHERE conjunto_id = %s AND entrada < %s AND estado <> 'PENDIENTE' "
            "AND anonimizado_en IS NULL",
            (cuando, conjunto_id, antes_de),
        )

    async def crear_pago(self, nuevo: NuevoPago) -> Pago:
        fila = await self._uno_obligatorio(
            f"""
            INSERT INTO pagos_parqueadero (conjunto_id, cobro_id, metodo, monto, referencia,
                wompi_modo, referencia_transferencia, estado, recibido_por_id, pagado_por_id,
                turno_caja_id, creado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {_COLUMNAS_PAGO}
            """,
            (
                nuevo.conjunto_id,
                nuevo.cobro_id,
                str(nuevo.metodo),
                nuevo.monto,
                nuevo.referencia,
                str(nuevo.wompi_modo) if nuevo.wompi_modo else None,
                nuevo.referencia_transferencia,
                str(nuevo.estado),
                nuevo.recibido_por_id,
                nuevo.pagado_por_id,
                nuevo.turno_caja_id,
                nuevo.creado_en,
                nuevo.creado_en,
            ),
        )
        return _pago(fila)

    async def pago_por_id(
        self, conjunto_id: UUID, pago_id: UUID, *, bloquear: bool = False
    ) -> Pago | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT {_COLUMNAS_PAGO} FROM pagos_parqueadero "
            f"WHERE conjunto_id = %s AND id = %s{bloqueo}",
            (conjunto_id, pago_id),
        )
        return _pago(fila) if fila else None

    async def pago_por_referencia(self, referencia: str, *, bloquear: bool = False) -> Pago | None:
        bloqueo = " FOR UPDATE" if bloquear else ""
        fila = await self._uno(
            f"SELECT {_COLUMNAS_PAGO} FROM pagos_parqueadero WHERE referencia = %s{bloqueo}",
            (referencia,),
        )
        return _pago(fila) if fila else None

    async def pagos_de_cobro(self, conjunto_id: UUID, cobro_id: UUID) -> Sequence[Pago]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_PAGO} FROM pagos_parqueadero "
            "WHERE conjunto_id = %s AND cobro_id = %s ORDER BY creado_en",
            (conjunto_id, cobro_id),
        )
        return [_pago(f) for f in filas]

    async def actualizar_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPago,
        wompi_transaccion_id: str | None,
        cuando: datetime,
        *,
        desde: EstadoPago = EstadoPago.PENDIENTE,
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE pagos_parqueadero
                   SET estado = %s, wompi_transaccion_id = coalesce(%s, wompi_transaccion_id),
                       actualizado_en = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = %s
                """,
                (str(estado), wompi_transaccion_id, cuando, conjunto_id, pago_id, str(desde)),
            )
            == 1
        )

    async def asignar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, wompi_transaccion_id: str, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pagos_parqueadero SET wompi_transaccion_id = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s AND wompi_transaccion_id IS NULL
            """,
            (wompi_transaccion_id, cuando, conjunto_id, pago_id),
        )

    async def anular_pendientes(self, conjunto_id: UUID, cobro_id: UUID, cuando: datetime) -> int:
        return await self._ejecutar(
            """
            UPDATE pagos_parqueadero SET estado = 'ANULADO', actualizado_en = %s
             WHERE conjunto_id = %s AND cobro_id = %s AND estado = 'PENDIENTE'
            """,
            (cuando, conjunto_id, cobro_id),
        )

    async def referencia_llave_usada(self, conjunto_id: UUID, referencia: str) -> bool:
        fila = await self._uno(
            """
            SELECT 1 FROM pagos_parqueadero
             WHERE conjunto_id = %s AND metodo = 'LLAVE_BRE_B'
               AND estado IN ('POR_CONCILIAR', 'APROBADO')
               AND upper(btrim(referencia_transferencia)) = upper(btrim(%s))
             LIMIT 1
            """,
            (conjunto_id, referencia),
        )
        return fila is not None

    async def pagos_por_conciliar(self, conjunto_id: UUID) -> Sequence[LineaRecaudo]:
        columnas_pago = ", ".join(f"pg.{c} AS pg_{c}" for c in _COLUMNAS_PAGO.split(", "))
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_COBRO}, {columnas_pago}, g.nombre_completo AS guarda_nombre
              {_DESDE_COBROS}
              JOIN pagos_parqueadero pg ON pg.cobro_id = c.id
              LEFT JOIN usuarios g ON g.id = pg.recibido_por_id
             WHERE pg.conjunto_id = %s AND pg.estado = 'POR_CONCILIAR'
             ORDER BY pg.creado_en
            """,
            (conjunto_id,),
        )
        return [
            LineaRecaudo(cobro=_cobro(f), pago=_pago(f, "pg_"), guarda_nombre=f["guarda_nombre"])
            for f in filas
        ]

    async def conciliar_pago(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        movimiento_id: UUID,
        usuario_id: UUID,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pagos_parqueadero
               SET estado = 'APROBADO', movimiento_bancario_id = %s, conciliado_por_id = %s,
                   conciliado_en = %s, actualizado_en = %s
             WHERE conjunto_id = %s AND id = %s AND estado = 'POR_CONCILIAR'
            """,
            (movimiento_id, usuario_id, cuando, cuando, conjunto_id, pago_id),
        )

    async def pagos_wompi_pendientes(self, creados_antes_de: datetime) -> Sequence[Pago]:
        filas = await self._todos(
            f"SELECT {_COLUMNAS_PAGO} FROM pagos_parqueadero "
            "WHERE estado = 'PENDIENTE' AND metodo IN ('WOMPI_NEQUI', 'WOMPI_OTRO') "
            "AND creado_en < %s ORDER BY creado_en LIMIT 100",
            (creados_antes_de,),
        )
        return [_pago(f) for f in filas]

    async def efectivo_de_turno(self, conjunto_id: UUID, turno_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT coalesce(sum(monto), 0)::int AS total FROM pagos_parqueadero "
            "WHERE conjunto_id = %s AND turno_caja_id = %s AND metodo = 'EFECTIVO' "
            "AND estado = 'APROBADO'",
            (conjunto_id, turno_id),
        )
        return int(fila["total"])

    async def recaudo(
        self, conjunto_id: UUID, desde: datetime, hasta: datetime
    ) -> Sequence[LineaRecaudo]:
        columnas_pago = ", ".join(f"pg.{c} AS pg_{c}" for c in _COLUMNAS_PAGO.split(", "))
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_COBRO}, {columnas_pago},
                   coalesce(gr.nombre_completo, gc.nombre_completo) AS guarda_nombre
              {_DESDE_COBROS}
              LEFT JOIN pagos_parqueadero pg
                     ON pg.cobro_id = c.id AND pg.estado IN ('APROBADO', 'POR_CONCILIAR')
              LEFT JOIN usuarios gr ON gr.id = pg.recibido_por_id
              LEFT JOIN usuarios gc ON gc.id = c.resuelto_por_id
             WHERE c.conjunto_id = %s AND c.salida >= %s AND c.salida < %s
               AND c.estado <> 'PENDIENTE'
             ORDER BY c.salida, c.numero
            """,
            (conjunto_id, desde, hasta),
        )
        return [
            LineaRecaudo(
                cobro=_cobro(f),
                pago=_pago(f, "pg_") if f["pg_id"] is not None else None,
                guarda_nombre=f["guarda_nombre"],
            )
            for f in filas
        ]

    async def registrar_duplicado(
        self, pago: Pago, causa: CausaPagoDuplicado, cuando: datetime
    ) -> bool:
        return (
            await self._ejecutar(
                """
                INSERT INTO pagos_parqueadero_duplicados (conjunto_id, pago_id, cobro_id, monto,
                    causa, detectado_en)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (pago_id) DO NOTHING
                """,
                (pago.conjunto_id, pago.id, pago.cobro_id, pago.monto, str(causa), cuando),
            )
            == 1
        )

    async def duplicados(
        self, conjunto_id: UUID, estado: EstadoPagoDuplicado | None = None
    ) -> Sequence[PagoDuplicado]:
        filtros = Filtros("d.conjunto_id = %s", conjunto_id)
        if estado is not None:
            filtros.y("d.estado = %s", str(estado))
        filas = await self._todos(
            f"{_CONSULTA_DUPLICADOS} WHERE {filtros.sql} "
            "ORDER BY d.estado = 'CERRADO', d.detectado_en DESC LIMIT 500",
            filtros.parametros,
        )
        return [_duplicado(f) for f in filas]

    async def duplicado(
        self, conjunto_id: UUID, duplicado_id: UUID, *, bloquear: bool = False
    ) -> PagoDuplicado | None:
        bloqueo = " FOR UPDATE OF d" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_DUPLICADOS} WHERE d.conjunto_id = %s AND d.id = %s{bloqueo}",
            (conjunto_id, duplicado_id),
        )
        return _duplicado(fila) if fila else None

    async def cerrar_duplicado(
        self, conjunto_id: UUID, duplicado_id: UUID, cierre: CierrePagoDuplicado
    ) -> bool:
        return (
            await self._ejecutar(
                """
                UPDATE pagos_parqueadero_duplicados
                   SET estado = 'CERRADO', resolucion = %s, motivo = %s, fecha_resolucion = %s,
                       cerrado_por_id = %s, cerrado_en = %s
                 WHERE conjunto_id = %s AND id = %s AND estado = 'ABIERTO'
                """,
                (
                    str(cierre.resolucion),
                    cierre.motivo,
                    cierre.fecha_resolucion,
                    cierre.cerrado_por_id,
                    cierre.cerrado_en,
                    conjunto_id,
                    duplicado_id,
                ),
            )
            == 1
        )

    async def registrar_evento_wompi(
        self,
        conjunto_id: UUID,
        transaccion_id: str,
        estado: str,
        referencia: str | None,
        checksum: str,
        cuando: datetime,
    ) -> bool:
        return (
            await self._ejecutar(
                """
                INSERT INTO eventos_wompi (conjunto_id, transaccion_id, estado, referencia,
                    checksum, recibido_en)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (conjunto_id, transaccion_id, estado) DO NOTHING
                """,
                (conjunto_id, transaccion_id, estado, referencia, checksum, cuando),
            )
            == 1
        )


_CONSULTA_TURNOS = """
    SELECT t.id, t.conjunto_id, t.guarda_id, g.nombre_completo AS guarda_nombre, t.apertura,
           t.cierre, t.efectivo_esperado, t.efectivo_entregado, t.diferencia, t.observaciones,
           t.recibido_por_id, r.nombre_completo AS recibido_por_nombre, t.recibido_en
      FROM turnos_caja t
      JOIN usuarios g ON g.id = t.guarda_id
      LEFT JOIN usuarios r ON r.id = t.recibido_por_id
"""


def _turno(fila: Fila) -> TurnoCaja:
    return TurnoCaja(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        guarda_id=fila["guarda_id"],
        guarda_nombre=fila["guarda_nombre"],
        apertura=fila["apertura"],
        cierre=fila["cierre"],
        efectivo_esperado=fila["efectivo_esperado"],
        efectivo_entregado=fila["efectivo_entregado"],
        diferencia=fila["diferencia"],
        observaciones=fila["observaciones"],
        recibido_por_id=fila["recibido_por_id"],
        recibido_por_nombre=fila["recibido_por_nombre"],
        recibido_en=fila["recibido_en"],
    )


class RepositorioTurnosCajaPostgres(RepositorioBase):
    async def abierto(
        self, conjunto_id: UUID, guarda_id: UUID, *, bloquear: bool = False
    ) -> TurnoCaja | None:
        bloqueo = " FOR UPDATE OF t" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_TURNOS} WHERE t.conjunto_id = %s AND t.guarda_id = %s "
            f"AND t.cierre IS NULL{bloqueo}",
            (conjunto_id, guarda_id),
        )
        return _turno(fila) if fila else None

    async def por_id(
        self, conjunto_id: UUID, turno_id: UUID, *, bloquear: bool = False
    ) -> TurnoCaja | None:
        bloqueo = " FOR UPDATE OF t" if bloquear else ""
        fila = await self._uno(
            f"{_CONSULTA_TURNOS} WHERE t.conjunto_id = %s AND t.id = %s{bloqueo}",
            (conjunto_id, turno_id),
        )
        return _turno(fila) if fila else None

    async def abrir(self, conjunto_id: UUID, guarda_id: UUID, cuando: datetime) -> TurnoCaja:
        fila = await self._uno_obligatorio(
            "INSERT INTO turnos_caja (conjunto_id, guarda_id, apertura) VALUES (%s, %s, %s) "
            "RETURNING id",
            (conjunto_id, guarda_id, cuando),
        )
        turno = await self.por_id(conjunto_id, fila["id"])
        if turno is None:
            raise LookupError("No se encontró el turno recién abierto")
        return turno

    async def cerrar(
        self,
        conjunto_id: UUID,
        turno_id: UUID,
        cuando: datetime,
        esperado: int,
        entregado: int,
        observaciones: str | None,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE turnos_caja
               SET cierre = %s, efectivo_esperado = %s, efectivo_entregado = %s,
                   diferencia = %s, observaciones = %s
             WHERE conjunto_id = %s AND id = %s AND cierre IS NULL
            """,
            (
                cuando,
                esperado,
                entregado,
                entregado - esperado,
                observaciones,
                conjunto_id,
                turno_id,
            ),
        )

    async def recibir(
        self, conjunto_id: UUID, turno_id: UUID, recibido_por_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE turnos_caja SET recibido_por_id = %s, recibido_en = %s "
            "WHERE conjunto_id = %s AND id = %s AND cierre IS NOT NULL AND recibido_por_id IS NULL",
            (recibido_por_id, cuando, conjunto_id, turno_id),
        )

    async def listar(
        self, conjunto_id: UUID, desde: datetime | None, guarda_id: UUID | None
    ) -> Sequence[TurnoCaja]:
        filtros = Filtros("t.conjunto_id = %s", conjunto_id)
        if desde is not None:
            filtros.y("t.apertura >= %s", desde)
        if guarda_id is not None:
            filtros.y("t.guarda_id = %s", guarda_id)
        filas = await self._todos(
            f"{_CONSULTA_TURNOS} WHERE {filtros.sql} ORDER BY t.apertura DESC LIMIT 200",
            filtros.parametros,
        )
        return [_turno(f) for f in filas]
