"""Repositorios de cartera: configuración, tasas, cuentas de cobro, intereses, pagos de
cuotas, fondo de imprevistos, extractos, certificados y documentos generados (SQL explícito)."""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.cartera import (
    AplicacionPago,
    CertificadoCartera,
    ConceptoCobro,
    ConfiguracionCartera,
    CuentaCobro,
    DatosConcepto,
    DocumentoGenerado,
    EnvioDocumento,
    ImportacionExtracto,
    Imputacion,
    InteresMes,
    ItemCuenta,
    MovimientoBancario,
    MovimientoFondo,
    NuevaCuentaCobro,
    NuevaTasaReferencia,
    NuevoMovimientoBancario,
    NuevoMovimientoFondo,
    NuevoPagoCuota,
    PagoCuota,
    TasaMora,
    TasaReferencia,
    TrabajoDocumento,
)
from app.domain.enums import (
    CanalPagoCuota,
    EstadoCartera,
    EstadoCertificado,
    EstadoCorreo,
    EstadoCuentaCobro,
    EstadoPagoCuota,
    FormatoExtracto,
    MetodoPagoCuota,
    ModoWompi,
    NaturalezaMovimiento,
    TipoCertificado,
    TipoConcepto,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
)
from app.domain.puertos import (
    CargoParqueadero,
    FiltroCuentas,
    FiltroPagos,
    MorosoUnidad,
    RecaudoPeriodo,
    TotalCanal,
)
from app.infrastructure.repositories.base import ETIQUETA_UNIDAD, Fila, Filtros, RepositorioBase

_CONSECUTIVO_CUENTA = "CUENTA_COBRO"
_CONSECUTIVO_RECIBO = "RECIBO_PAGO"


class _RepositorioConConsecutivos(RepositorioBase):
    async def _siguiente_consecutivo(self, conjunto_id: UUID, tipo: str, anio: int) -> int:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO consecutivos (conjunto_id, tipo, anio, ultimo) VALUES (%s, %s, %s, 1)
            ON CONFLICT (conjunto_id, tipo, anio) DO UPDATE SET ultimo = consecutivos.ultimo + 1
            RETURNING ultimo
            """,
            (conjunto_id, tipo, anio),
        )
        return int(fila["ultimo"])


# -- configuración, conceptos y tasas --------------------------------------------------------


def _configuracion(fila: Fila) -> ConfiguracionCartera:
    return ConfiguracionCartera(
        conjunto_id=fila["conjunto_id"],
        dia_emision=int(fila["dia_emision"]),
        dia_limite_pago=int(fila["dia_limite_pago"]),
        facturacion_automatica=fila["facturacion_automatica"],
        porcentaje_fondo_imprevistos=Decimal(fila["porcentaje_fondo_imprevistos"]),
        vigencia_certificado_dias=int(fila["vigencia_certificado_dias"]),
        intereses_liquidados_hasta=fila["intereses_liquidados_hasta"],
    )


def _concepto(fila: Fila) -> ConceptoCobro:
    valor = fila["valor_base"]
    return ConceptoCobro(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        datos=DatosConcepto(
            nombre=fila["nombre"],
            tipo=TipoConcepto(fila["tipo"]),
            calculo_por_coeficiente=fila["calculo_por_coeficiente"],
            valor_base=None if valor is None else int(valor),
            activo=fila["activo"],
        ),
    )


def _tasa_mora(fila: Fila) -> TasaMora:
    return TasaMora(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tasa_mensual=Decimal(fila["tasa_mensual"]),
        vigente_desde=fila["vigente_desde"],
        registrada_en=fila["registrada_en"],
    )


class RepositorioConfiguracionCarteraPostgres(RepositorioBase):
    async def obtener(self, conjunto_id: UUID) -> ConfiguracionCartera:
        return _configuracion(
            await self._uno_obligatorio(
                "SELECT * FROM configuracion_cartera WHERE conjunto_id = %s", (conjunto_id,)
            )
        )

    async def guardar(self, configuracion: ConfiguracionCartera) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_cartera
               SET dia_emision = %s, dia_limite_pago = %s, facturacion_automatica = %s,
                   porcentaje_fondo_imprevistos = %s, vigencia_certificado_dias = %s
             WHERE conjunto_id = %s
            """,
            (
                configuracion.dia_emision,
                configuracion.dia_limite_pago,
                configuracion.facturacion_automatica,
                configuracion.porcentaje_fondo_imprevistos,
                configuracion.vigencia_certificado_dias,
                configuracion.conjunto_id,
            ),
        )

    async def marcar_intereses(self, conjunto_id: UUID, hasta: date) -> None:
        await self._ejecutar(
            "UPDATE configuracion_cartera SET intereses_liquidados_hasta = %s "
            "WHERE conjunto_id = %s",
            (hasta, conjunto_id),
        )

    async def conceptos(
        self, conjunto_id: UUID, solo_activos: bool = False
    ) -> Sequence[ConceptoCobro]:
        filas = await self._todos(
            """
            SELECT * FROM conceptos_cobro
             WHERE conjunto_id = %s AND (activo OR NOT %s)
             ORDER BY tipo = 'FONDO_IMPREVISTOS', creado_en, nombre
            """,
            (conjunto_id, solo_activos),
        )
        return [_concepto(f) for f in filas]

    async def crear_concepto(self, conjunto_id: UUID, datos: DatosConcepto) -> ConceptoCobro:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO conceptos_cobro
                (conjunto_id, nombre, tipo, calculo_por_coeficiente, valor_base, activo)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                conjunto_id,
                datos.nombre,
                str(datos.tipo),
                datos.calculo_por_coeficiente,
                datos.valor_base,
                datos.activo,
            ),
        )
        return _concepto(fila)

    async def actualizar_concepto(
        self, conjunto_id: UUID, concepto_id: UUID, datos: DatosConcepto
    ) -> None:
        await self._ejecutar(
            """
            UPDATE conceptos_cobro
               SET nombre = %s, tipo = %s, calculo_por_coeficiente = %s, valor_base = %s,
                   activo = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                datos.nombre,
                str(datos.tipo),
                datos.calculo_por_coeficiente,
                datos.valor_base,
                datos.activo,
                concepto_id,
                conjunto_id,
            ),
        )

    async def tasas_mora(self, conjunto_id: UUID) -> Sequence[TasaMora]:
        filas = await self._todos(
            "SELECT * FROM tasas_mora WHERE conjunto_id = %s ORDER BY vigente_desde DESC",
            (conjunto_id,),
        )
        return [_tasa_mora(f) for f in filas]

    async def registrar_tasa_mora(
        self, conjunto_id: UUID, tasa_mensual: Decimal, vigente_desde: date, usuario_id: UUID
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO tasas_mora (conjunto_id, tasa_mensual, vigente_desde, registrada_por_id)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (conjunto_id, vigente_desde) DO UPDATE
               SET tasa_mensual = EXCLUDED.tasa_mensual,
                   registrada_por_id = EXCLUDED.registrada_por_id, registrada_en = now()
            """,
            (conjunto_id, tasa_mensual, vigente_desde, usuario_id),
        )

    async def tasa_mora_en(self, conjunto_id: UUID, fecha: date) -> TasaMora | None:
        fila = await self._uno(
            """
            SELECT * FROM tasas_mora WHERE conjunto_id = %s AND vigente_desde <= %s
             ORDER BY vigente_desde DESC LIMIT 1
            """,
            (conjunto_id, fecha),
        )
        return _tasa_mora(fila) if fila else None


def _tasa_referencia(fila: Fila) -> TasaReferencia:
    return TasaReferencia(
        id=fila["id"],
        vigente_desde=fila["vigente_desde"],
        vigente_hasta=fila["vigente_hasta"],
        interes_bancario_corriente_ea=Decimal(fila["interes_bancario_corriente_ea"]),
        tasa_usura_ea=Decimal(fila["tasa_usura_ea"]),
        tope_mensual_ph=Decimal(fila["tope_mensual_ph"]),
        fuente=fila["fuente"],
        registrada_por_id=fila["registrada_por_id"],
        registrada_en=fila["registrada_en"],
    )


class RepositorioTasasReferenciaPostgres(RepositorioBase):
    async def crear(self, nueva: NuevaTasaReferencia, tope_mensual: Decimal) -> TasaReferencia:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO tasas_referencia (vigente_desde, vigente_hasta,
                interes_bancario_corriente_ea, tasa_usura_ea, tope_mensual_ph, fuente,
                registrada_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                nueva.vigente_desde,
                nueva.vigente_hasta,
                nueva.interes_bancario_corriente_ea,
                nueva.tasa_usura_ea,
                tope_mensual,
                nueva.fuente,
                nueva.registrada_por_id,
            ),
        )
        return _tasa_referencia(fila)

    async def listar(self, limite: int) -> Sequence[TasaReferencia]:
        filas = await self._todos(
            "SELECT * FROM tasas_referencia ORDER BY vigente_desde DESC LIMIT %s", (limite,)
        )
        return [_tasa_referencia(f) for f in filas]

    async def vigente_en(self, fecha: date) -> TasaReferencia | None:
        fila = await self._uno(
            "SELECT * FROM tasas_referencia WHERE %s BETWEEN vigente_desde AND vigente_hasta",
            (fecha,),
        )
        return _tasa_referencia(fila) if fila else None

    async def traslapa(self, desde: date, hasta: date) -> bool:
        fila = await self._uno_obligatorio(
            "SELECT EXISTS (SELECT 1 FROM tasas_referencia "
            "WHERE vigente_desde <= %s AND vigente_hasta >= %s) AS traslapa",
            (hasta, desde),
        )
        return bool(fila["traslapa"])


# -- cuentas de cobro ------------------------------------------------------------------------

_COLUMNAS_CUENTA = f"""
    c.id, c.conjunto_id, c.unidad_id, {ETIQUETA_UNIDAD}, c.periodo, c.anio, c.numero,
    c.fecha_emision, c.fecha_vencimiento, c.valor_capital, c.valor_interes_mora,
    c.capital_pagado, c.interes_pagado, c.estado, c.creada_en, c.anulada_en,
    c.motivo_anulacion, c.refactura_de_id, ua.nombre_completo AS anulada_por_nombre
"""
_CONSULTA_CUENTAS = (
    f"SELECT {_COLUMNAS_CUENTA} FROM cuentas_cobro c JOIN unidades un ON un.id = c.unidad_id "
    "LEFT JOIN usuarios ua ON ua.id = c.anulada_por_id"
)


def _cuenta(fila: Fila) -> CuentaCobro:
    return CuentaCobro(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        periodo=fila["periodo"],
        anio=int(fila["anio"]),
        numero=int(fila["numero"]),
        fecha_emision=fila["fecha_emision"],
        fecha_vencimiento=fila["fecha_vencimiento"],
        valor_capital=int(fila["valor_capital"]),
        valor_interes_mora=int(fila["valor_interes_mora"]),
        capital_pagado=int(fila["capital_pagado"]),
        interes_pagado=int(fila["interes_pagado"]),
        estado=EstadoCuentaCobro(fila["estado"]),
        creada_en=fila["creada_en"],
        anulada_en=fila["anulada_en"],
        anulada_por_nombre=fila["anulada_por_nombre"],
        motivo_anulacion=fila["motivo_anulacion"],
        refactura_de_id=fila["refactura_de_id"],
    )


def _interes(fila: Fila) -> InteresMes:
    def decimal(valor: object) -> Decimal | None:
        return None if valor is None else Decimal(str(valor))

    return InteresMes(
        cuenta_cobro_id=fila["cuenta_cobro_id"],
        periodo=fila["periodo"],
        dias_mora=int(fila["dias_mora"]),
        capital_dias=int(fila["capital_dias"]),
        tasa_conjunto=decimal(fila["tasa_conjunto"]),
        tasa_referencia_id=fila["tasa_referencia_id"],
        tope_mensual=decimal(fila["tope_mensual"]),
        tasa_aplicada=Decimal(fila["tasa_aplicada"]),
        valor=int(fila["valor"]),
        cerrado=fila["cerrado"],
    )


class RepositorioCuentasCobroPostgres(_RepositorioConConsecutivos):
    async def crear(self, nueva: NuevaCuentaCobro) -> CuentaCobro | None:
        existe = await self._uno(
            "SELECT 1 FROM cuentas_cobro WHERE unidad_id = %s AND periodo = %s "
            "AND estado <> 'ANULADA'",
            (nueva.unidad_id, nueva.periodo),
        )
        if existe:
            return None
        anio = nueva.fecha_emision.year
        numero = await self._siguiente_consecutivo(nueva.conjunto_id, _CONSECUTIVO_CUENTA, anio)
        fila = await self._uno(
            """
            INSERT INTO cuentas_cobro (conjunto_id, unidad_id, periodo, anio, numero,
                fecha_emision, fecha_vencimiento, valor_capital, estado, generada_por_id,
                creada_en, refactura_de_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (unidad_id, periodo) WHERE estado <> 'ANULADA' DO NOTHING
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                nueva.unidad_id,
                nueva.periodo,
                anio,
                numero,
                nueva.fecha_emision,
                nueva.fecha_vencimiento,
                nueva.valor_capital,
                str(EstadoCuentaCobro.PENDIENTE),
                nueva.generada_por_id,
                nueva.creada_en,
                nueva.refactura_de_id,
            ),
        )
        if fila is None:
            return None
        cuenta_id: UUID = fila["id"]
        for linea in nueva.lineas:
            await self._ejecutar(
                """
                INSERT INTO cuenta_cobro_items
                    (cuenta_cobro_id, concepto_cobro_id, cobro_parqueadero_id,
                     proceso_sancion_id, descripcion, valor)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    cuenta_id,
                    linea.concepto_id,
                    linea.cobro_parqueadero_id,
                    linea.proceso_sancion_id,
                    linea.descripcion,
                    linea.valor,
                ),
            )
        return await self.por_id(nueva.conjunto_id, cuenta_id)

    async def periodos_existentes(self, conjunto_id: UUID, periodo: str) -> frozenset[UUID]:
        filas = await self._todos(
            "SELECT unidad_id FROM cuentas_cobro WHERE conjunto_id = %s AND periodo = %s",
            (conjunto_id, periodo),
        )
        return frozenset(f["unidad_id"] for f in filas)

    async def por_id(
        self, conjunto_id: UUID, cuenta_id: UUID, bloquear: bool = False
    ) -> CuentaCobro | None:
        sql = f"{_CONSULTA_CUENTAS} WHERE c.id = %s AND c.conjunto_id = %s"
        if bloquear:
            sql += " FOR UPDATE OF c"
        fila = await self._uno(sql, (cuenta_id, conjunto_id))
        return _cuenta(fila) if fila else None

    async def listar(
        self, conjunto_id: UUID, filtro: FiltroCuentas, limite: int = 500
    ) -> Sequence[CuentaCobro]:
        filtros = Filtros("c.conjunto_id = %s", conjunto_id)
        if filtro.periodo:
            filtros.y("c.periodo = %s", filtro.periodo)
        if filtro.unidad_id:
            filtros.y("c.unidad_id = %s", filtro.unidad_id)
        if filtro.unidad_ids is not None:
            filtros.y("c.unidad_id = ANY(%s)", list(filtro.unidad_ids))
        if filtro.estado:
            filtros.y("c.estado = %s", str(filtro.estado))
        if filtro.solo_con_saldo:
            filtros.y("c.saldo_pendiente > 0")
        filas = await self._todos(
            f"{_CONSULTA_CUENTAS} WHERE {filtros.sql} "
            "ORDER BY c.periodo DESC, un.torre_bloque, un.numero LIMIT %s",
            [*filtros.parametros, limite],
        )
        return [_cuenta(f) for f in filas]

    async def items(self, cuenta_id: UUID) -> Sequence[ItemCuenta]:
        filas = await self._todos(
            """
            SELECT i.id, i.concepto_cobro_id, i.cobro_parqueadero_id, i.proceso_sancion_id,
                   i.descripcion, i.valor
              FROM cuenta_cobro_items i
              LEFT JOIN conceptos_cobro k ON k.id = i.concepto_cobro_id
             WHERE i.cuenta_cobro_id = %s
             ORDER BY i.concepto_cobro_id IS NULL, k.tipo = 'FONDO_IMPREVISTOS',
                      k.creado_en, i.descripcion
            """,
            (cuenta_id,),
        )
        return [
            ItemCuenta(
                id=f["id"],
                concepto_cobro_id=f["concepto_cobro_id"],
                cobro_parqueadero_id=f["cobro_parqueadero_id"],
                proceso_sancion_id=f["proceso_sancion_id"],
                descripcion=f["descripcion"],
                valor=int(f["valor"]),
            )
            for f in filas
        ]

    async def con_saldo_de_unidad(
        self, conjunto_id: UUID, unidad_id: UUID, bloquear: bool = False
    ) -> Sequence[CuentaCobro]:
        sql = (
            f"{_CONSULTA_CUENTAS} WHERE c.conjunto_id = %s AND c.unidad_id = %s "
            "AND c.estado NOT IN ('PAGADA', 'ANULADA') ORDER BY c.fecha_vencimiento, c.periodo"
        )
        if bloquear:
            sql += " FOR UPDATE OF c"
        return [_cuenta(f) for f in await self._todos(sql, (conjunto_id, unidad_id))]

    async def de_unidad(self, conjunto_id: UUID, unidad_id: UUID) -> Sequence[CuentaCobro]:
        filas = await self._todos(
            f"{_CONSULTA_CUENTAS} WHERE c.conjunto_id = %s AND c.unidad_id = %s "
            "ORDER BY c.fecha_vencimiento, c.periodo",
            (conjunto_id, unidad_id),
        )
        return [_cuenta(f) for f in filas]

    async def actualizar_saldos(
        self,
        conjunto_id: UUID,
        cuenta_id: UUID,
        valor_interes_mora: int,
        capital_pagado: int,
        interes_pagado: int,
        estado: EstadoCuentaCobro,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE cuentas_cobro
               SET valor_interes_mora = %s, capital_pagado = %s, interes_pagado = %s, estado = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                valor_interes_mora,
                capital_pagado,
                interes_pagado,
                str(estado),
                cuenta_id,
                conjunto_id,
            ),
        )

    async def vencidas_con_saldo(self, conjunto_id: UUID, hoy: date) -> Sequence[CuentaCobro]:
        filas = await self._todos(
            f"{_CONSULTA_CUENTAS} WHERE c.conjunto_id = %s AND c.fecha_vencimiento < %s "
            "AND c.valor_capital > c.capital_pagado AND c.estado <> 'ANULADA' "
            "ORDER BY c.unidad_id, c.fecha_vencimiento",
            (conjunto_id, hoy),
        )
        return [_cuenta(f) for f in filas]

    async def por_vencer_estado(self, conjunto_id: UUID, hoy: date) -> Sequence[CuentaCobro]:
        filas = await self._todos(
            f"{_CONSULTA_CUENTAS} WHERE c.conjunto_id = %s AND c.fecha_vencimiento < %s "
            "AND c.estado IN ('PENDIENTE', 'PAGO_PARCIAL')",
            (conjunto_id, hoy),
        )
        return [_cuenta(f) for f in filas]

    async def intereses(self, cuenta_id: UUID) -> Sequence[InteresMes]:
        filas = await self._todos(
            "SELECT * FROM intereses_mora WHERE cuenta_cobro_id = %s ORDER BY periodo",
            (cuenta_id,),
        )
        return [_interes(f) for f in filas]

    async def guardar_interes(
        self, interes: InteresMes, cuando: datetime, reabrir: bool = False
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO intereses_mora (cuenta_cobro_id, periodo, dias_mora, capital_dias,
                tasa_conjunto, tasa_referencia_id, tope_mensual, tasa_aplicada, valor, cerrado,
                calculado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (cuenta_cobro_id, periodo) DO UPDATE
               SET dias_mora = EXCLUDED.dias_mora, capital_dias = EXCLUDED.capital_dias,
                   tasa_conjunto = EXCLUDED.tasa_conjunto,
                   tasa_referencia_id = EXCLUDED.tasa_referencia_id,
                   tope_mensual = EXCLUDED.tope_mensual, tasa_aplicada = EXCLUDED.tasa_aplicada,
                   valor = EXCLUDED.valor, cerrado = EXCLUDED.cerrado,
                   calculado_en = EXCLUDED.calculado_en
             WHERE NOT intereses_mora.cerrado OR %s
            """,
            (
                interes.cuenta_cobro_id,
                interes.periodo,
                interes.dias_mora,
                interes.capital_dias,
                interes.tasa_conjunto,
                interes.tasa_referencia_id,
                interes.tope_mensual,
                interes.tasa_aplicada,
                interes.valor,
                interes.cerrado,
                cuando,
                reabrir,
            ),
        )

    async def abonos_capital(self, cuenta_id: UUID) -> Sequence[tuple[date, int]]:
        filas = await self._todos(
            """
            SELECT a.fecha, a.monto_capital FROM aplicaciones_pago a
             WHERE a.cuenta_cobro_id = %s AND a.monto_capital > 0 AND a.revertida_en IS NULL
             ORDER BY a.fecha
            """,
            (cuenta_id,),
        )
        return [(f["fecha"], int(f["monto_capital"])) for f in filas]

    async def cargos_parqueadero_pendientes(self, conjunto_id: UUID) -> Sequence[CargoParqueadero]:
        filas = await self._todos(
            """
            SELECT c.id, c.unidad_visitada_id, c.valor_final, c.salida, c.anio, c.numero
              FROM cobros_parqueadero c
             WHERE c.conjunto_id = %s AND c.estado = 'CARGADO_A_UNIDAD'
               AND c.cuenta_cobro_id IS NULL AND c.valor_final > 0
             ORDER BY c.salida
            """,
            (conjunto_id,),
        )
        return [
            CargoParqueadero(
                cobro_id=f["id"],
                unidad_id=f["unidad_visitada_id"],
                descripcion=(
                    f"Parqueadero de visitante, cobro {f['anio']}-{f['numero']:05d} "
                    f"({f['salida']:%d/%m/%Y})"
                ),
                valor=int(f["valor_final"]),
            )
            for f in filas
        ]

    async def incluir_cargo(self, cobro_id: UUID, cuenta_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE cobros_parqueadero SET cuenta_cobro_id = %s WHERE id = %s",
            (cuenta_id, cobro_id),
        )

    async def liberar_cargos(self, conjunto_id: UUID, cuenta_id: UUID) -> int:
        return await self._ejecutar(
            "UPDATE cobros_parqueadero SET cuenta_cobro_id = NULL "
            "WHERE conjunto_id = %s AND cuenta_cobro_id = %s",
            (conjunto_id, cuenta_id),
        )

    async def anular(
        self,
        conjunto_id: UUID,
        cuenta_id: UUID,
        usuario_id: UUID,
        motivo: str,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE cuentas_cobro
               SET estado = 'ANULADA', capital_pagado = 0, interes_pagado = 0,
                   anulada_por_id = %s, anulada_en = %s, motivo_anulacion = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (usuario_id, cuando, motivo, cuenta_id, conjunto_id),
        )

    async def vigente_del_periodo(
        self, conjunto_id: UUID, unidad_id: UUID, periodo: str
    ) -> CuentaCobro | None:
        fila = await self._uno(
            f"{_CONSULTA_CUENTAS} WHERE c.conjunto_id = %s AND c.unidad_id = %s "
            "AND c.periodo = %s AND c.estado <> 'ANULADA'",
            (conjunto_id, unidad_id, periodo),
        )
        return _cuenta(fila) if fila else None

    async def registrar_ajuste_interes(
        self,
        cuenta_id: UUID,
        periodo: str,
        fecha: date,
        valor: int,
        pago_id: UUID | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO ajustes_interes_mora
                (cuenta_cobro_id, periodo, fecha, valor, pago_id, creado_en)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (cuenta_id, periodo, fecha, valor, pago_id, cuando),
        )

    async def cambiar_estado_cartera(
        self, conjunto_id: UUID, unidad_id: UUID, estado: EstadoCartera
    ) -> None:
        await self._ejecutar(
            "UPDATE unidades SET estado_cartera = %s WHERE id = %s AND conjunto_id = %s",
            (str(estado), unidad_id, conjunto_id),
        )

    async def unidades_con_saldo(self, conjunto_id: UUID) -> Sequence[UUID]:
        filas = await self._todos(
            """
            SELECT DISTINCT unidad_id FROM cuentas_cobro
             WHERE conjunto_id = %s AND estado NOT IN ('PAGADA', 'ANULADA')
            UNION
            SELECT id FROM unidades WHERE conjunto_id = %s AND estado_cartera = 'EN_MORA'
            """,
            (conjunto_id, conjunto_id),
        )
        return [f["unidad_id"] for f in filas]

    async def referencias(self, conjunto_id: UUID) -> dict[str, UUID]:
        filas = await self._todos(
            "SELECT id, referencia_pago FROM unidades WHERE conjunto_id = %s", (conjunto_id,)
        )
        return {f["referencia_pago"]: f["id"] for f in filas}

    async def referencia_de(self, conjunto_id: UUID, unidad_id: UUID) -> str:
        fila = await self._uno_obligatorio(
            "SELECT referencia_pago FROM unidades WHERE id = %s AND conjunto_id = %s",
            (unidad_id, conjunto_id),
        )
        return str(fila["referencia_pago"])

    async def morosos(self, conjunto_id: UUID, hoy: date) -> Sequence[MorosoUnidad]:
        filas = await self._todos(
            f"""
            SELECT c.unidad_id, {ETIQUETA_UNIDAD}, sum(c.saldo_pendiente) AS saldo,
                   count(*) AS cuentas, min(c.fecha_vencimiento) AS mas_antiguo
              FROM cuentas_cobro c JOIN unidades un ON un.id = c.unidad_id
             WHERE c.conjunto_id = %s AND c.fecha_vencimiento < %s AND c.saldo_pendiente > 0
             GROUP BY c.unidad_id, un.torre_bloque, un.numero
             ORDER BY saldo DESC
            """,
            (conjunto_id, hoy),
        )
        return [
            MorosoUnidad(
                unidad_id=f["unidad_id"],
                unidad_etiqueta=f["unidad_etiqueta"],
                saldo_vencido=int(f["saldo"]),
                cuentas_vencidas=int(f["cuentas"]),
                vencimiento_mas_antiguo=f["mas_antiguo"],
            )
            for f in filas
        ]

    async def recaudo_periodo(self, conjunto_id: UUID, periodo: str) -> RecaudoPeriodo:
        fila = await self._uno_obligatorio(
            """
            SELECT coalesce(sum(valor_capital), 0) AS facturado,
                   coalesce(sum(capital_pagado), 0) AS recaudado,
                   count(*) AS cuentas,
                   count(*) FILTER (WHERE estado = 'PAGADA') AS pagadas
              FROM cuentas_cobro
             WHERE conjunto_id = %s AND periodo = %s AND estado <> 'ANULADA'
            """,
            (conjunto_id, periodo),
        )
        return RecaudoPeriodo(
            facturado=int(fila["facturado"]),
            recaudado=int(fila["recaudado"]),
            cuentas=int(fila["cuentas"]),
            pagadas=int(fila["pagadas"]),
        )


# -- pagos de cuotas ---------------------------------------------------------------------------

_CONSULTA_PAGOS = f"""
    SELECT p.*, {ETIQUETA_UNIDAD}, u.nombre_completo AS registrado_por_nombre,
           CASE WHEN p.estado = 'APROBADO' THEN p.monto - coalesce(
               (SELECT sum(a.monto_interes + a.monto_capital) FROM aplicaciones_pago a
                 WHERE a.pago_id = p.id AND a.revertida_en IS NULL), 0) ELSE 0 END AS sin_imputar,
           cc.periodo AS cuenta_periodo, ua.nombre_completo AS anulado_por_nombre
      FROM pagos_cuota p
      JOIN unidades un ON un.id = p.unidad_id
      LEFT JOIN usuarios u ON u.id = p.registrado_por_id
      LEFT JOIN usuarios ua ON ua.id = p.anulado_por_id
      LEFT JOIN cuentas_cobro cc ON cc.id = p.cuenta_cobro_id
"""


def _pago(fila: Fila) -> PagoCuota:
    modo = fila["wompi_modo"]
    return PagoCuota(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        cuenta_cobro_id=fila["cuenta_cobro_id"],
        registrado_por_id=fila["registrado_por_id"],
        registrado_por_nombre=fila["registrado_por_nombre"],
        monto=int(fila["monto"]),
        canal=CanalPagoCuota(fila["canal"]),
        metodo=MetodoPagoCuota(fila["metodo"]),
        referencia=fila["referencia"],
        comprobante_archivo_id=fila["comprobante_archivo_id"],
        estado=EstadoPagoCuota(fila["estado"]),
        movimiento_bancario_id=fila["movimiento_bancario_id"],
        observacion_admin=fila["observacion_admin"],
        fecha_pago=fila["fecha_pago"],
        referencia_pasarela=fila["referencia_pasarela"],
        wompi_modo=ModoWompi(modo) if modo else None,
        id_externo=fila["id_externo"],
        resuelto_en=fila["resuelto_en"],
        anio_recibo=fila["anio_recibo"],
        numero_recibo=fila["numero_recibo"],
        creado_en=fila["creado_en"],
        sin_imputar=int(fila["sin_imputar"]),
        imputar_desde_periodo=fila["imputar_desde_periodo"],
        cuenta_periodo=fila["cuenta_periodo"],
        anulado_en=fila["anulado_en"],
        anulado_por_id=fila["anulado_por_id"],
        anulado_por_nombre=fila["anulado_por_nombre"],
        motivo_anulacion=fila["motivo_anulacion"],
        devolucion_fecha=fila["devolucion_fecha"],
        soporte_anulacion_archivo_id=fila["soporte_anulacion_archivo_id"],
    )


class RepositorioPagosCuotaPostgres(_RepositorioConConsecutivos):
    async def crear(self, nuevo: NuevoPagoCuota) -> PagoCuota:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO pagos_cuota (conjunto_id, unidad_id, cuenta_cobro_id, registrado_por_id,
                monto, canal, metodo, referencia, comprobante_archivo_id, estado, fecha_pago,
                referencia_pasarela, wompi_modo, proveedor_externo, id_externo,
                movimiento_bancario_id, creado_en, imputar_desde_periodo)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.unidad_id,
                nuevo.cuenta_cobro_id,
                nuevo.registrado_por_id,
                nuevo.monto,
                str(nuevo.canal),
                str(nuevo.metodo),
                nuevo.referencia,
                nuevo.comprobante_archivo_id,
                str(nuevo.estado),
                nuevo.fecha_pago,
                nuevo.referencia_pasarela,
                str(nuevo.wompi_modo) if nuevo.wompi_modo else None,
                nuevo.proveedor_externo,
                nuevo.id_externo,
                nuevo.movimiento_bancario_id,
                nuevo.creado_en,
                nuevo.imputar_desde_periodo,
            ),
        )
        pago = await self.por_id(nuevo.conjunto_id, fila["id"])
        if pago is None:
            raise LookupError("El pago recién creado no existe")
        return pago

    async def por_id(
        self, conjunto_id: UUID, pago_id: UUID, bloquear: bool = False
    ) -> PagoCuota | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM pagos_cuota WHERE id = %s AND conjunto_id = %s FOR UPDATE",
                (pago_id, conjunto_id),
            )
        fila = await self._uno(
            f"{_CONSULTA_PAGOS} WHERE p.id = %s AND p.conjunto_id = %s", (pago_id, conjunto_id)
        )
        return _pago(fila) if fila else None

    async def por_referencia_pasarela(
        self, referencia: str, bloquear: bool = False
    ) -> PagoCuota | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM pagos_cuota WHERE referencia_pasarela = %s FOR UPDATE", (referencia,)
            )
        fila = await self._uno(f"{_CONSULTA_PAGOS} WHERE p.referencia_pasarela = %s", (referencia,))
        return _pago(fila) if fila else None

    async def listar(
        self, conjunto_id: UUID, filtro: FiltroPagos, limite: int = 500
    ) -> Sequence[PagoCuota]:
        filtros = Filtros("p.conjunto_id = %s", conjunto_id)
        if filtro.estado:
            filtros.y("p.estado = %s", str(filtro.estado))
        if filtro.unidad_id:
            filtros.y("p.unidad_id = %s", filtro.unidad_id)
        if filtro.canal:
            filtros.y("p.canal = %s", str(filtro.canal))
        if filtro.desde:
            filtros.y("p.fecha_pago >= %s", filtro.desde)
        if filtro.hasta:
            filtros.y("p.fecha_pago <= %s", filtro.hasta)
        if filtro.sin_movimiento:
            filtros.y("p.movimiento_bancario_id IS NULL AND p.canal <> 'WOMPI'")
        filas = await self._todos(
            f"{_CONSULTA_PAGOS} WHERE {filtros.sql} ORDER BY p.creado_en DESC LIMIT %s",
            [*filtros.parametros, limite],
        )
        return [_pago(f) for f in filas]

    async def resolver(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        estado: EstadoPagoCuota,
        usuario_id: UUID | None,
        observacion: str | None,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE pagos_cuota SET estado = %s, resuelto_por_id = %s, observacion_admin = %s,
                   resuelto_en = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (str(estado), usuario_id, observacion, cuando, pago_id, conjunto_id),
        )

    async def aprobar(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        usuario_id: UUID | None,
        anio: int,
        cuando: datetime,
    ) -> int:
        numero = await self._siguiente_consecutivo(conjunto_id, _CONSECUTIVO_RECIBO, anio)
        await self._ejecutar(
            """
            UPDATE pagos_cuota SET estado = 'APROBADO', resuelto_por_id = %s, resuelto_en = %s,
                   anio_recibo = %s, numero_recibo = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (usuario_id, cuando, anio, numero, pago_id, conjunto_id),
        )
        return numero

    async def registrar_transaccion(
        self, conjunto_id: UUID, pago_id: UUID, id_externo: str
    ) -> None:
        await self._ejecutar(
            "UPDATE pagos_cuota SET id_externo = %s, proveedor_externo = 'WOMPI' "
            "WHERE id = %s AND conjunto_id = %s",
            (id_externo, pago_id, conjunto_id),
        )

    async def vincular_movimiento(
        self, conjunto_id: UUID, pago_id: UUID, movimiento_id: UUID
    ) -> None:
        await self._ejecutar(
            "UPDATE pagos_cuota SET movimiento_bancario_id = %s WHERE id = %s AND conjunto_id = %s",
            (movimiento_id, pago_id, conjunto_id),
        )

    async def aplicar(
        self, pago_id: UUID, imputaciones: Sequence[Imputacion], fecha: date, cuando: datetime
    ) -> None:
        for imputacion in imputaciones:
            await self._ejecutar(
                """
                INSERT INTO aplicaciones_pago
                    (pago_id, cuenta_cobro_id, monto_interes, monto_capital, fecha, creada_en)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    pago_id,
                    imputacion.cuenta_cobro_id,
                    imputacion.monto_interes,
                    imputacion.monto_capital,
                    fecha,
                    cuando,
                ),
            )

    async def _aplicaciones(self, columna: str, valor: UUID) -> Sequence[AplicacionPago]:
        filas = await self._todos(
            f"""
            SELECT a.id, a.pago_id, a.cuenta_cobro_id, c.periodo, a.monto_interes,
                   a.monto_capital, a.fecha, a.revertida_en, a.revertida_por
              FROM aplicaciones_pago a JOIN cuentas_cobro c ON c.id = a.cuenta_cobro_id
             WHERE a.{columna} = %s ORDER BY a.creada_en, c.periodo
            """,
            (valor,),
        )
        return [
            AplicacionPago(
                id=f["id"],
                pago_id=f["pago_id"],
                cuenta_cobro_id=f["cuenta_cobro_id"],
                periodo=f["periodo"],
                monto_interes=int(f["monto_interes"]),
                monto_capital=int(f["monto_capital"]),
                fecha=f["fecha"],
                revertida_en=f["revertida_en"],
                revertida_por=f["revertida_por"],
            )
            for f in filas
        ]

    async def aplicaciones(self, pago_id: UUID) -> Sequence[AplicacionPago]:
        return await self._aplicaciones("pago_id", pago_id)

    async def revertir_aplicaciones(
        self, aplicacion_ids: Sequence[UUID], motivo: str, cuando: datetime
    ) -> None:
        if not aplicacion_ids:
            return
        await self._ejecutar(
            "UPDATE aplicaciones_pago SET revertida_en = %s, revertida_por = %s "
            "WHERE id = ANY(%s) AND revertida_en IS NULL",
            (cuando, motivo, list(aplicacion_ids)),
        )

    async def anular(
        self,
        conjunto_id: UUID,
        pago_id: UUID,
        usuario_id: UUID,
        motivo: str,
        devolucion_fecha: date | None,
        soporte_archivo_id: UUID | None,
        cuando: datetime,
    ) -> None:
        """Anula el pago aprobado: conserva el recibo y la aprobación, y lo desliga del
        movimiento del extracto (que vuelve a quedar sin conciliar)."""
        await self._ejecutar(
            """
            UPDATE pagos_cuota
               SET estado = 'ANULADO', anulado_por_id = %s, anulado_en = %s,
                   motivo_anulacion = %s, devolucion_fecha = %s,
                   soporte_anulacion_archivo_id = %s, movimiento_bancario_id = NULL
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                usuario_id,
                cuando,
                motivo,
                devolucion_fecha,
                soporte_archivo_id,
                pago_id,
                conjunto_id,
            ),
        )

    async def aplicaciones_de_cuenta(self, cuenta_id: UUID) -> Sequence[AplicacionPago]:
        return await self._aplicaciones("cuenta_cobro_id", cuenta_id)

    async def con_saldo_a_favor(
        self, conjunto_id: UUID, unidad_id: UUID, bloquear: bool = False
    ) -> Sequence[PagoCuota]:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM pagos_cuota WHERE conjunto_id = %s AND unidad_id = %s "
                "AND estado = 'APROBADO' FOR UPDATE",
                (conjunto_id, unidad_id),
            )
        filas = await self._todos(
            f"""
            SELECT * FROM ({_CONSULTA_PAGOS}
             WHERE p.conjunto_id = %s AND p.unidad_id = %s AND p.estado = 'APROBADO') x
             WHERE x.sin_imputar > 0 ORDER BY x.fecha_pago, x.creado_en
            """,
            (conjunto_id, unidad_id),
        )
        return [_pago(f) for f in filas]

    async def posible_duplicado(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        monto: int,
        referencia: str | None,
        fecha_pago: date | None,
    ) -> PagoCuota | None:
        if referencia is None and fecha_pago is None:
            return None
        fila = await self._uno(
            f"""
            {_CONSULTA_PAGOS}
             WHERE p.conjunto_id = %s AND p.unidad_id = %s AND p.monto = %s
               AND p.estado IN ('APROBADO', 'EN_REVISION')
               AND ((%s::text IS NOT NULL AND lower(btrim(p.referencia)) = lower(%s::text))
                    OR p.fecha_pago = %s::date)
             ORDER BY p.creado_en DESC LIMIT 1
            """,
            (conjunto_id, unidad_id, monto, referencia, referencia, fecha_pago),
        )
        return _pago(fila) if fila else None

    async def pendiente_pasarela_reciente(
        self, conjunto_id: UUID, unidad_id: UUID, monto: int, desde: datetime
    ) -> PagoCuota | None:
        fila = await self._uno(
            f"""
            {_CONSULTA_PAGOS}
             WHERE p.conjunto_id = %s AND p.unidad_id = %s AND p.monto = %s
               AND p.canal = 'WOMPI' AND p.estado = 'PENDIENTE_PASARELA' AND p.creado_en >= %s
             ORDER BY p.creado_en DESC LIMIT 1
            """,
            (conjunto_id, unidad_id, monto, desde),
        )
        return _pago(fila) if fila else None

    async def pendientes_pasarela(self, antes_de: datetime) -> Sequence[PagoCuota]:
        filas = await self._todos(
            f"{_CONSULTA_PAGOS} WHERE p.estado = 'PENDIENTE_PASARELA' AND p.creado_en < %s "
            "ORDER BY p.creado_en LIMIT 200",
            (antes_de,),
        )
        return [_pago(f) for f in filas]

    async def totales_por_canal(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> Sequence[TotalCanal]:
        filas = await self._todos(
            """
            SELECT canal, count(*) AS pagos, sum(monto) AS total FROM pagos_cuota
             WHERE conjunto_id = %s AND estado = 'APROBADO' AND fecha_pago BETWEEN %s AND %s
             GROUP BY canal ORDER BY canal
            """,
            (conjunto_id, desde, hasta),
        )
        return [
            TotalCanal(CanalPagoCuota(f["canal"]), int(f["pagos"]), int(f["total"])) for f in filas
        ]


# -- fondo de imprevistos ----------------------------------------------------------------------


def _movimiento_fondo(fila: Fila) -> MovimientoFondo:
    return MovimientoFondo(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tipo=TipoMovimientoFondo(fila["tipo"]),
        valor=int(fila["valor"]),
        fecha=fila["fecha"],
        descripcion=fila["descripcion"],
        cuenta_cobro_id=fila["cuenta_cobro_id"],
        soporte_archivo_id=fila["soporte_archivo_id"],
        acta_documento_id=fila["acta_documento_id"],
        registrado_por_id=fila["registrado_por_id"],
        registrado_en=fila["registrado_en"],
    )


class RepositorioFondoPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoMovimientoFondo) -> MovimientoFondo:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO movimientos_fondo (conjunto_id, tipo, valor, fecha, descripcion,
                cuenta_cobro_id, soporte_archivo_id, acta_documento_id, registrado_por_id,
                registrado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *
            """,
            (
                nuevo.conjunto_id,
                str(nuevo.tipo),
                nuevo.valor,
                nuevo.fecha,
                nuevo.descripcion,
                nuevo.cuenta_cobro_id,
                nuevo.soporte_archivo_id,
                nuevo.acta_documento_id,
                nuevo.registrado_por_id,
                nuevo.registrado_en,
            ),
        )
        return _movimiento_fondo(fila)

    async def listar(self, conjunto_id: UUID, limite: int = 500) -> Sequence[MovimientoFondo]:
        filas = await self._todos(
            "SELECT * FROM movimientos_fondo WHERE conjunto_id = %s "
            "ORDER BY fecha DESC, registrado_en DESC LIMIT %s",
            (conjunto_id, limite),
        )
        return [_movimiento_fondo(f) for f in filas]

    async def saldo(self, conjunto_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            "SELECT coalesce(sum(valor), 0) AS saldo FROM movimientos_fondo WHERE conjunto_id = %s",
            (conjunto_id,),
        )
        return int(fila["saldo"])

    async def aporte_de_cuenta(self, cuenta_id: UUID) -> MovimientoFondo | None:
        fila = await self._uno(
            "SELECT * FROM movimientos_fondo WHERE cuenta_cobro_id = %s AND tipo = 'APORTE'",
            (cuenta_id,),
        )
        return _movimiento_fondo(fila) if fila else None

    async def saldo_al(self, conjunto_id: UUID, fecha: date) -> int:
        fila = await self._uno_obligatorio(
            "SELECT coalesce(sum(valor), 0) AS saldo FROM movimientos_fondo "
            "WHERE conjunto_id = %s AND fecha <= %s",
            (conjunto_id, fecha),
        )
        return int(fila["saldo"])


# -- extractos bancarios ------------------------------------------------------------------------

_CONSULTA_MOVIMIENTOS = """
    SELECT m.*, p.id AS pago_id, pp.id AS pago_parqueadero_id FROM movimientos_bancarios m
      LEFT JOIN pagos_cuota p ON p.movimiento_bancario_id = m.id
      LEFT JOIN pagos_parqueadero pp ON pp.movimiento_bancario_id = m.id
"""


def _movimiento(fila: Fila) -> MovimientoBancario:
    return MovimientoBancario(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        importacion_id=fila["importacion_id"],
        fecha=fila["fecha"],
        valor=int(fila["valor"]),
        descripcion=fila["descripcion"],
        referencia=fila["referencia"],
        banco=fila["banco"],
        formato=FormatoExtracto(fila["formato"]),
        referencia_unidad=fila["referencia_unidad"],
        conciliado=fila["conciliado"],
        pago_id=fila["pago_id"],
        naturaleza=NaturalezaMovimiento(fila["naturaleza"]),
        pago_parqueadero_id=fila["pago_parqueadero_id"],
    )


class RepositorioExtractosPostgres(RepositorioBase):
    async def crear_importacion(
        self,
        conjunto_id: UUID,
        formato: FormatoExtracto,
        banco: str,
        archivo_id: UUID,
        usuario_id: UUID,
        cuando: datetime,
    ) -> UUID:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO importaciones_extracto (conjunto_id, formato, banco, archivo_id, lineas,
                nuevas, conciliadas, importado_por_id, importado_en)
            VALUES (%s, %s, %s, %s, 0, 0, 0, %s, %s) RETURNING id
            """,
            (conjunto_id, str(formato), banco, archivo_id, usuario_id, cuando),
        )
        importacion_id: UUID = fila["id"]
        return importacion_id

    async def cerrar_importacion(
        self, importacion_id: UUID, lineas: int, nuevas: int, conciliadas: int
    ) -> None:
        await self._ejecutar(
            "UPDATE importaciones_extracto SET lineas = %s, nuevas = %s, conciliadas = %s "
            "WHERE id = %s",
            (lineas, nuevas, conciliadas, importacion_id),
        )

    async def importaciones(
        self, conjunto_id: UUID, limite: int = 50
    ) -> Sequence[ImportacionExtracto]:
        filas = await self._todos(
            "SELECT * FROM importaciones_extracto WHERE conjunto_id = %s "
            "ORDER BY importado_en DESC LIMIT %s",
            (conjunto_id, limite),
        )
        return [
            ImportacionExtracto(
                id=f["id"],
                conjunto_id=f["conjunto_id"],
                formato=FormatoExtracto(f["formato"]),
                banco=f["banco"],
                archivo_id=f["archivo_id"],
                lineas=int(f["lineas"]),
                nuevas=int(f["nuevas"]),
                conciliadas=int(f["conciliadas"]),
                importado_en=f["importado_en"],
            )
            for f in filas
        ]

    async def crear_movimiento(self, nuevo: NuevoMovimientoBancario) -> MovimientoBancario | None:
        fila = await self._uno(
            """
            INSERT INTO movimientos_bancarios (conjunto_id, importacion_id, fecha, valor,
                descripcion, referencia, banco, formato, referencia_unidad, huella, naturaleza)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, huella) DO NOTHING
            RETURNING *, NULL::uuid AS pago_id, NULL::uuid AS pago_parqueadero_id
            """,
            (
                nuevo.conjunto_id,
                nuevo.importacion_id,
                nuevo.linea.fecha,
                nuevo.linea.valor,
                nuevo.linea.descripcion,
                nuevo.linea.referencia,
                nuevo.banco,
                str(nuevo.formato),
                nuevo.linea.referencia_unidad,
                nuevo.huella,
                str(nuevo.linea.naturaleza),
            ),
        )
        return _movimiento(fila) if fila else None

    async def por_id(
        self, conjunto_id: UUID, movimiento_id: UUID, bloquear: bool = False
    ) -> MovimientoBancario | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM movimientos_bancarios WHERE id = %s AND conjunto_id = %s FOR UPDATE",
                (movimiento_id, conjunto_id),
            )
        fila = await self._uno(
            f"{_CONSULTA_MOVIMIENTOS} WHERE m.id = %s AND m.conjunto_id = %s",
            (movimiento_id, conjunto_id),
        )
        return _movimiento(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        solo_pendientes: bool,
        limite: int = 500,
        naturaleza: NaturalezaMovimiento | None = None,
    ) -> Sequence[MovimientoBancario]:
        filtros = Filtros("m.conjunto_id = %s", conjunto_id)
        if solo_pendientes:
            filtros.y("NOT m.conciliado")
        if naturaleza is not None:
            filtros.y("m.naturaleza = %s", str(naturaleza))
        filas = await self._todos(
            f"{_CONSULTA_MOVIMIENTOS} WHERE {filtros.sql} "
            "ORDER BY m.fecha DESC, m.valor DESC LIMIT %s",
            (*filtros.parametros, limite),
        )
        return [_movimiento(f) for f in filas]

    async def marcar_conciliado(self, conjunto_id: UUID, movimiento_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE movimientos_bancarios SET conciliado = true WHERE id = %s AND conjunto_id = %s",
            (movimiento_id, conjunto_id),
        )

    async def desmarcar_conciliado(self, conjunto_id: UUID, movimiento_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE movimientos_bancarios SET conciliado = false "
            "WHERE id = %s AND conjunto_id = %s",
            (movimiento_id, conjunto_id),
        )


# -- certificados -----------------------------------------------------------------------------

_CONSULTA_CERTIFICADOS = f"""
    SELECT k.*, {ETIQUETA_UNIDAD}, s.nombre_completo AS solicitado_por_nombre,
           f.nombre_completo AS firmado_por_nombre
      FROM certificados_cartera k
      JOIN unidades un ON un.id = k.unidad_id
      JOIN usuarios s ON s.id = k.solicitado_por_id
      LEFT JOIN usuarios f ON f.id = k.firmado_por_id
"""


def _certificado(fila: Fila) -> CertificadoCartera:
    return CertificadoCartera(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        unidad_id=fila["unidad_id"],
        unidad_etiqueta=fila["unidad_etiqueta"],
        tipo=TipoCertificado(fila["tipo"]),
        estado=EstadoCertificado(fila["estado"]),
        solicitado_por_id=fila["solicitado_por_id"],
        solicitado_por_nombre=fila["solicitado_por_nombre"],
        solicitado_en=fila["solicitado_en"],
        fecha_corte=fila["fecha_corte"],
        datos=fila["datos"],
        firmado_por_id=fila["firmado_por_id"],
        firmado_por_nombre=fila["firmado_por_nombre"],
        emitido_en=fila["emitido_en"],
        codigo_verificacion=fila["codigo_verificacion"],
        vigente_hasta=fila["vigente_hasta"],
        motivo_rechazo=fila["motivo_rechazo"],
        anulado_en=fila["anulado_en"],
        motivo_anulacion=fila["motivo_anulacion"],
    )


class RepositorioCertificadosPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        tipo: TipoCertificado,
        usuario_id: UUID,
        cuando: datetime,
    ) -> CertificadoCartera:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO certificados_cartera
                (conjunto_id, unidad_id, tipo, estado, solicitado_por_id, solicitado_en)
            VALUES (%s, %s, %s, 'SOLICITADO', %s, %s) RETURNING id
            """,
            (conjunto_id, unidad_id, str(tipo), usuario_id, cuando),
        )
        certificado = await self.por_id(conjunto_id, fila["id"])
        if certificado is None:
            raise LookupError("El certificado recién creado no existe")
        return certificado

    async def por_id(
        self, conjunto_id: UUID, certificado_id: UUID, bloquear: bool = False
    ) -> CertificadoCartera | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM certificados_cartera WHERE id = %s AND conjunto_id = %s FOR UPDATE",
                (certificado_id, conjunto_id),
            )
        fila = await self._uno(
            f"{_CONSULTA_CERTIFICADOS} WHERE k.id = %s AND k.conjunto_id = %s",
            (certificado_id, conjunto_id),
        )
        return _certificado(fila) if fila else None

    async def por_codigo(self, codigo: str) -> CertificadoCartera | None:
        fila = await self._uno(
            f"{_CONSULTA_CERTIFICADOS} WHERE k.codigo_verificacion = %s", (codigo,)
        )
        return _certificado(fila) if fila else None

    async def listar(
        self,
        conjunto_id: UUID,
        unidad_ids: frozenset[UUID] | None = None,
        estado: EstadoCertificado | None = None,
    ) -> Sequence[CertificadoCartera]:
        filtros = Filtros("k.conjunto_id = %s", conjunto_id)
        if unidad_ids is not None:
            filtros.y("k.unidad_id = ANY(%s)", list(unidad_ids))
        if estado is not None:
            filtros.y("k.estado = %s", str(estado))
        filas = await self._todos(
            f"{_CONSULTA_CERTIFICADOS} WHERE {filtros.sql} ORDER BY k.solicitado_en DESC LIMIT 300",
            filtros.parametros,
        )
        return [_certificado(f) for f in filas]

    async def emitir(
        self,
        conjunto_id: UUID,
        certificado_id: UUID,
        fecha_corte: date,
        datos: dict[str, object],
        firmado_por_id: UUID,
        codigo: str,
        vigente_hasta: date,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE certificados_cartera
               SET estado = 'EMITIDO', fecha_corte = %s, datos = %s, firmado_por_id = %s,
                   codigo_verificacion = %s, vigente_hasta = %s, emitido_en = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                fecha_corte,
                Jsonb(datos),
                firmado_por_id,
                codigo,
                vigente_hasta,
                cuando,
                certificado_id,
                conjunto_id,
            ),
        )

    async def rechazar(
        self, conjunto_id: UUID, certificado_id: UUID, motivo: str, usuario_id: UUID
    ) -> None:
        await self._ejecutar(
            "UPDATE certificados_cartera SET estado = 'RECHAZADO', motivo_rechazo = %s "
            "WHERE id = %s AND conjunto_id = %s",
            (motivo, certificado_id, conjunto_id),
        )

    async def anular(
        self, conjunto_id: UUID, certificado_id: UUID, motivo: str, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE certificados_cartera SET estado = 'ANULADO', anulado_en = %s, "
            "motivo_anulacion = %s WHERE id = %s AND conjunto_id = %s",
            (cuando, motivo, certificado_id, conjunto_id),
        )

    async def emitidos_desde(
        self,
        conjunto_id: UUID,
        unidad_id: UUID,
        fecha: date,
        tipo: TipoCertificado | None = None,
    ) -> Sequence[CertificadoCartera]:
        filas = await self._todos(
            f"{_CONSULTA_CERTIFICADOS} WHERE k.conjunto_id = %s AND k.unidad_id = %s "
            "AND k.estado = 'EMITIDO' AND k.fecha_corte >= %s "
            "AND (%s::text IS NULL OR k.tipo = %s::text)",
            (conjunto_id, unidad_id, fecha, tipo and str(tipo), tipo and str(tipo)),
        )
        return [_certificado(f) for f in filas]


# -- documentos generados ----------------------------------------------------------------------

_CONSULTA_DOCUMENTOS = """
    SELECT d.*, a.llave AS archivo_llave FROM documentos_generados d
      JOIN archivos a ON a.id = d.archivo_id
"""


def _documento(fila: Fila) -> DocumentoGenerado:
    return DocumentoGenerado(
        id=fila["id"],
        conjunto_id=fila["conjunto_id"],
        tipo=TipoDocumentoGenerado(fila["tipo"]),
        entidad_id=fila["entidad_id"],
        version=int(fila["version"]),
        archivo_id=fila["archivo_id"],
        archivo_llave=fila["archivo_llave"],
        hash_sha256=fila["hash_sha256"],
        generado_en=fila["generado_en"],
    )


_COLUMNAS_TRABAJO = (
    "id, conjunto_id, tipo, entidad_id, enviar_correo, intentos, estado, publicado_en"
)


def _trabajo(f: Fila) -> TrabajoDocumento:
    return TrabajoDocumento(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        tipo=TipoDocumentoGenerado(f["tipo"]),
        entidad_id=f["entidad_id"],
        enviar_correo=f["enviar_correo"],
        intentos=int(f["intentos"]),
    )


class RepositorioDocumentosGeneradosPostgres(RepositorioBase):
    async def encolar_trabajo(
        self,
        conjunto_id: UUID,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
        enviar_correo: bool,
        cuando: datetime,
    ) -> None:
        await self._ejecutar(
            "INSERT INTO trabajos_documento (conjunto_id, tipo, entidad_id, enviar_correo, "
            "creado_en) VALUES (%s, %s, %s, %s, %s)",
            (conjunto_id, str(tipo), entidad_id, enviar_correo, cuando),
        )

    async def trabajos_pendientes(self, limite: int, ahora: datetime) -> Sequence[TrabajoDocumento]:
        filas = await self._todos(
            f"""
            SELECT {_COLUMNAS_TRABAJO} FROM trabajos_documento
             WHERE estado = 'PENDIENTE' AND publicado_en IS NULL
               AND (siguiente_intento_en IS NULL OR siguiente_intento_en <= %s)
             ORDER BY creado_en LIMIT %s FOR UPDATE SKIP LOCKED
            """,
            (ahora, limite),
        )
        return [_trabajo(f) for f in filas]

    async def marcar_publicado(self, trabajo_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE trabajos_documento SET publicado_en = %s WHERE id = %s", (cuando, trabajo_id)
        )

    async def tomar_trabajo(self, trabajo_id: UUID) -> TrabajoDocumento | None:
        fila = await self._uno(
            f"SELECT {_COLUMNAS_TRABAJO} FROM trabajos_documento WHERE id = %s FOR UPDATE",
            (trabajo_id,),
        )
        listo = fila is not None and fila["estado"] == "PENDIENTE" and fila["publicado_en"]
        return _trabajo(fila) if fila is not None and listo else None

    async def siguiente_en_linea(self, ahora: datetime) -> TrabajoDocumento | None:
        fila = await self._uno(
            f"""
            SELECT {_COLUMNAS_TRABAJO} FROM trabajos_documento
             WHERE estado = 'PENDIENTE' AND publicado_en IS NULL
               AND (siguiente_intento_en IS NULL OR siguiente_intento_en <= %s)
             ORDER BY creado_en LIMIT 1 FOR UPDATE SKIP LOCKED
            """,
            (ahora,),
        )
        return _trabajo(fila) if fila else None

    async def bloquear_entidad(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado, entidad_id: UUID
    ) -> None:
        await self._uno_obligatorio(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0)) IS NULL AS bloqueado",
            (f"documento:{conjunto_id}:{tipo}:{entidad_id}",),
        )

    async def marcar_procesado(self, trabajo_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE trabajos_documento SET estado = 'PROCESADO', procesado_en = %s, "
            "siguiente_intento_en = NULL WHERE id = %s AND estado = 'PENDIENTE'",
            (cuando, trabajo_id),
        )

    async def registrar_fallo(
        self, trabajo_id: UUID, error: str, siguiente_intento: datetime | None
    ) -> None:
        await self._ejecutar(
            """
            UPDATE trabajos_documento
               SET intentos = intentos + 1, ultimo_error = %s, siguiente_intento_en = %s,
                   publicado_en = NULL,
                   estado = CASE WHEN %s::timestamptz IS NULL THEN 'FALLIDO' ELSE estado END
             WHERE id = %s AND estado = 'PENDIENTE'
            """,
            (error[:500], siguiente_intento, siguiente_intento, trabajo_id),
        )

    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoDocumentoGenerado,
        entidad_id: UUID,
        archivo_id: UUID,
        hash_sha256: str,
        cuando: datetime,
    ) -> DocumentoGenerado:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO documentos_generados
                (conjunto_id, tipo, entidad_id, version, archivo_id, hash_sha256, generado_en)
            VALUES (%s, %s, %s,
                    (SELECT coalesce(max(version), 0) + 1 FROM documentos_generados
                      WHERE conjunto_id = %s AND tipo = %s AND entidad_id = %s),
                    %s, %s, %s)
            RETURNING id
            """,
            (
                conjunto_id,
                str(tipo),
                entidad_id,
                conjunto_id,
                str(tipo),
                entidad_id,
                archivo_id,
                hash_sha256,
                cuando,
            ),
        )
        documento = await self.por_id(conjunto_id, fila["id"])
        if documento is None:
            raise LookupError("El documento recién creado no existe")
        return documento

    async def ultimo(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado, entidad_id: UUID
    ) -> DocumentoGenerado | None:
        fila = await self._uno(
            f"{_CONSULTA_DOCUMENTOS} WHERE d.conjunto_id = %s AND d.tipo = %s "
            "AND d.entidad_id = %s ORDER BY d.version DESC LIMIT 1",
            (conjunto_id, str(tipo), entidad_id),
        )
        return _documento(fila) if fila else None

    async def por_id(self, conjunto_id: UUID, documento_id: UUID) -> DocumentoGenerado | None:
        fila = await self._uno(
            f"{_CONSULTA_DOCUMENTOS} WHERE d.id = %s AND d.conjunto_id = %s",
            (documento_id, conjunto_id),
        )
        return _documento(fila) if fila else None

    async def listar(
        self, conjunto_id: UUID, tipo: TipoDocumentoGenerado | None, limite: int = 200
    ) -> Sequence[DocumentoGenerado]:
        filtros = Filtros("d.conjunto_id = %s", conjunto_id)
        if tipo is not None:
            filtros.y("d.tipo = %s", str(tipo))
        filas = await self._todos(
            f"{_CONSULTA_DOCUMENTOS} WHERE {filtros.sql} ORDER BY d.generado_en DESC LIMIT %s",
            [*filtros.parametros, limite],
        )
        return [_documento(f) for f in filas]

    async def envios(self, documento_id: UUID) -> Sequence[EnvioDocumento]:
        filas = await self._todos(
            """
            SELECT id, destinatario::text AS destinatario, estado, intentos, enviado_en,
                   entregado_en, detalle_entrega, creado_en
              FROM envios_correo WHERE documento_id = %s ORDER BY creado_en, destinatario
            """,
            (documento_id,),
        )
        return [
            EnvioDocumento(
                id=f["id"],
                destinatario=f["destinatario"],
                estado=f["estado"],
                intentos=int(f["intentos"]),
                enviado_en=f["enviado_en"],
                entregado_en=f["entregado_en"],
                detalle=f["detalle_entrega"],
                creado_en=f["creado_en"],
            )
            for f in filas
        ]

    async def registrar_evento_correo(
        self, mensaje_id: str, estado: EstadoCorreo, detalle: str | None, cuando: datetime
    ) -> bool:
        filas = await self._ejecutar(
            """
            UPDATE envios_correo
               SET estado = %s, detalle_entrega = %s, actualizado_en = %s,
                   entregado_en = CASE WHEN %s = 'ENTREGADO' THEN %s ELSE entregado_en END
             WHERE ses_message_id = %s
               -- Un rebote o una queja posteriores prevalecen sobre la entrega.
               AND NOT (estado IN ('REBOTADO', 'QUEJA') AND %s = 'ENTREGADO')
            """,
            (str(estado), detalle, cuando, str(estado), cuando, mensaje_id, str(estado)),
        )
        return filas > 0
