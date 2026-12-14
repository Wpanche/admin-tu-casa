"""Repositorio PostgreSQL de la plataforma SaaS: tarifa base, suscripciones, condiciones
negociadas, facturas de suscripción y pagos."""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import (
    EstadoFacturaSuscripcion,
    EstadoSuscripcion,
    MetodoPagoSuscripcion,
    Periodicidad,
    TipoCondicion,
)
from app.domain.puertos_suscripciones import (
    ConjuntoSinSuscripcion,
    MetricasPlataforma,
    NuevaReactivacion,
)
from app.domain.suscripciones import (
    CondicionNegociada,
    DatosFacturacion,
    FacturaSuscripcion,
    NuevaCondicion,
    NuevaFacturaSuscripcion,
    NuevaSuscripcion,
    NuevoPagoSuscripcion,
    NuevoPlanTarifario,
    PagoSuscripcion,
    ParametrosSuscripcion,
    PasoCalculo,
    PlanTarifario,
    PresenciaComercial,
    ResumenPlataforma,
    Suscripcion,
    Tramo,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase

_SUSCRIPCION = """
    SELECT s.*, c.nombre AS conjunto_nombre
      FROM suscripciones s JOIN conjuntos c ON c.id = s.conjunto_id
"""
_FACTURA = """
    SELECT f.*, c.nombre AS conjunto_nombre
      FROM facturas_suscripcion f JOIN conjuntos c ON c.id = f.conjunto_id
"""
# Estados que cuentan para el ingreso recurrente (README, 6.9): activa o en mora. Una
# suspendida no opera y no se da por recurrente hasta que pague.
_RECURRENTES = ("ACTIVA", "EN_MORA")
# Llave del candado transaccional del consecutivo de facturas de suscripción.
_CANDADO_CONSECUTIVO = "tucasa.facturas_suscripcion.numero"


def _emisor(datos: object) -> DatosFacturacion | None:
    if not isinstance(datos, dict):
        return None
    return DatosFacturacion(
        razon_social=str(datos["razon_social"]),
        nit=str(datos["nit"]),
        direccion=str(datos["direccion"]),
        ciudad=str(datos["ciudad"]),
        telefono=str(datos["telefono"]) if datos.get("telefono") else None,
        email=str(datos["email"]),
        instrucciones_pago=str(datos["instrucciones_pago"]),
    )


def _emisor_json(datos: DatosFacturacion) -> dict[str, str | None]:
    return {
        "razon_social": datos.razon_social,
        "nit": datos.nit,
        "direccion": datos.direccion,
        "ciudad": datos.ciudad,
        "telefono": datos.telefono,
        "email": datos.email,
        "instrucciones_pago": datos.instrucciones_pago,
    }


def _suscripcion(f: Fila) -> Suscripcion:
    return Suscripcion(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        estado=EstadoSuscripcion(f["estado"]),
        periodicidad=Periodicidad(f["periodicidad"]),
        fecha_inicio=f["fecha_inicio"],
        fin_prueba=f["fin_prueba"],
        creada_en=f["creada_en"],
        cancelada_en=f["cancelada_en"],
        motivo_cancelacion=f["motivo_cancelacion"],
        reanudada_desde=f["reanudada_desde"],
    )


def _condicion(f: Fila) -> CondicionNegociada:
    return CondicionNegociada(
        id=f["id"],
        suscripcion_id=f["suscripcion_id"],
        tipo=TipoCondicion(f["tipo"]),
        valor=f["valor"],
        vigente_desde=f["vigente_desde"],
        vigente_hasta=f["vigente_hasta"],
        motivo=f["motivo"],
        aprobada_por_nombre=f["aprobada_por_nombre"],
        registrada_en=f["registrada_en"],
    )


def _factura(f: Fila) -> FacturaSuscripcion:
    return FacturaSuscripcion(
        id=f["id"],
        numero=f["numero"],
        suscripcion_id=f["suscripcion_id"],
        conjunto_id=f["conjunto_id"],
        conjunto_nombre=f["conjunto_nombre"],
        periodo_desde=f["periodo_desde"],
        periodo_hasta=f["periodo_hasta"],
        periodicidad=Periodicidad(f["periodicidad"]),
        cantidad_viviendas=f["cantidad_viviendas"],
        valor_base=f["valor_base"],
        pasos=tuple(
            PasoCalculo(concepto=p["concepto"], valor=int(p["valor"]), negociado=p["negociado"])
            for p in f["descuentos"]
        ),
        valor_total=f["valor_total"],
        valor_pagado=f["valor_pagado"],
        fecha_emision=f["fecha_emision"],
        fecha_vencimiento=f["fecha_vencimiento"],
        estado=EstadoFacturaSuscripcion(f["estado"]),
        emitida_en=f["emitida_en"],
        anulada_en=f["anulada_en"],
        motivo_anulacion=f["motivo_anulacion"],
        emisor=_emisor(f["emisor"]),
    )


def _pago(f: Fila) -> PagoSuscripcion:
    return PagoSuscripcion(
        id=f["id"],
        factura_id=f["factura_id"],
        monto=f["monto"],
        metodo=MetodoPagoSuscripcion(f["metodo"]),
        referencia=f["referencia"],
        fecha_pago=f["fecha_pago"],
        registrado_por_nombre=f["registrado_por_nombre"],
        registrado_en=f["registrado_en"],
    )


class RepositorioSuscripcionesPostgres(RepositorioBase):
    # -- tarifa base ---------------------------------------------------------------------

    async def planes(self) -> Sequence[PlanTarifario]:
        planes = await self._todos("SELECT * FROM planes_tarifarios ORDER BY vigente_desde DESC")
        tramos = await self._todos(
            "SELECT * FROM tramos_tarifa ORDER BY plan_tarifario_id, viviendas_desde"
        )
        por_plan: dict[UUID, list[Tramo]] = {}
        for t in tramos:
            por_plan.setdefault(t["plan_tarifario_id"], []).append(
                Tramo(t["viviendas_desde"], t["viviendas_hasta"], t["valor_por_vivienda"])
            )
        return [
            PlanTarifario(
                id=p["id"],
                nombre=p["nombre"],
                vigente_desde=p["vigente_desde"],
                valor_minimo_mensual=p["valor_minimo_mensual"],
                descuento_pago_anual_pct=p["descuento_pago_anual_pct"],
                dias_prueba=p["dias_prueba"],
                dias_gracia=p["dias_gracia"],
                dias_pago=p["dias_pago"],
                tramos=tuple(por_plan.get(p["id"], [])),
                creado_en=p["creado_en"],
            )
            for p in planes
        ]

    async def crear_plan(self, plan: NuevoPlanTarifario) -> PlanTarifario:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO planes_tarifarios (nombre, vigente_desde, valor_minimo_mensual,
                   descuento_pago_anual_pct, dias_prueba, dias_gracia, dias_pago, creado_por_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id, creado_en
            """,
            (
                plan.nombre,
                plan.vigente_desde,
                plan.valor_minimo_mensual,
                plan.descuento_pago_anual_pct,
                plan.dias_prueba,
                plan.dias_gracia,
                plan.dias_pago,
                plan.creado_por_id,
            ),
        )
        for tramo in plan.tramos:
            await self._ejecutar(
                """
                INSERT INTO tramos_tarifa (plan_tarifario_id, viviendas_desde, viviendas_hasta,
                       valor_por_vivienda)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    fila["id"],
                    tramo.viviendas_desde,
                    tramo.viviendas_hasta,
                    tramo.valor_por_vivienda,
                ),
            )
        return PlanTarifario(
            id=fila["id"],
            nombre=plan.nombre,
            vigente_desde=plan.vigente_desde,
            valor_minimo_mensual=plan.valor_minimo_mensual,
            descuento_pago_anual_pct=plan.descuento_pago_anual_pct,
            dias_prueba=plan.dias_prueba,
            dias_gracia=plan.dias_gracia,
            dias_pago=plan.dias_pago,
            tramos=tuple(sorted(plan.tramos, key=lambda t: t.viviendas_desde)),
            creado_en=fila["creado_en"],
        )

    async def datos_facturacion(self) -> DatosFacturacion | None:
        fila = await self._uno(
            """
            SELECT razon_social, nit, direccion, ciudad, telefono, email::text AS email,
                   instrucciones_pago
              FROM datos_facturacion_plataforma
            """
        )
        return DatosFacturacion(**fila) if fila else None

    async def presencia_comercial(self) -> PresenciaComercial | None:
        fila = await self._uno(
            "SELECT whatsapp, url_demo, mostrar_cifras_publicas FROM presencia_comercial_plataforma"
        )
        return PresenciaComercial(**fila) if fila else None

    async def guardar_presencia_comercial(
        self, datos: PresenciaComercial, usuario_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO presencia_comercial_plataforma (whatsapp, url_demo,
                   mostrar_cifras_publicas, actualizado_por_id, actualizado_en)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (unica) DO UPDATE SET
                whatsapp = EXCLUDED.whatsapp, url_demo = EXCLUDED.url_demo,
                mostrar_cifras_publicas = EXCLUDED.mostrar_cifras_publicas,
                actualizado_por_id = EXCLUDED.actualizado_por_id,
                actualizado_en = EXCLUDED.actualizado_en
            """,
            (datos.whatsapp, datos.url_demo, datos.mostrar_cifras_publicas, usuario_id, cuando),
        )

    async def resumen_plataforma(self) -> ResumenPlataforma:
        fila = await self._uno_obligatorio(
            """
            SELECT count(*) AS conjuntos, coalesce(sum(u.n), 0) AS viviendas
              FROM conjuntos c
              JOIN suscripciones s ON s.conjunto_id = c.id
              CROSS JOIN LATERAL (
                  SELECT count(*) AS n FROM unidades
                   WHERE conjunto_id = c.id AND activa AND tipo IN ('APARTAMENTO', 'CASA')
              ) u
             WHERE c.activo AND s.estado IN ('PRUEBA', 'ACTIVA', 'EN_MORA')
            """
        )
        return ResumenPlataforma(int(fila["conjuntos"]), int(fila["viviendas"]))

    async def guardar_datos_facturacion(
        self, datos: DatosFacturacion, usuario_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO datos_facturacion_plataforma (razon_social, nit, direccion, ciudad,
                   telefono, email, instrucciones_pago, actualizado_por_id, actualizado_en)
            VALUES (%(razon_social)s, %(nit)s, %(direccion)s, %(ciudad)s, %(telefono)s,
                    %(email)s, %(instrucciones_pago)s, %(usuario)s, %(cuando)s)
            ON CONFLICT (unica) DO UPDATE SET
                razon_social = EXCLUDED.razon_social, nit = EXCLUDED.nit,
                direccion = EXCLUDED.direccion, ciudad = EXCLUDED.ciudad,
                telefono = EXCLUDED.telefono, email = EXCLUDED.email,
                instrucciones_pago = EXCLUDED.instrucciones_pago,
                actualizado_por_id = EXCLUDED.actualizado_por_id,
                actualizado_en = EXCLUDED.actualizado_en
            """,
            {
                "razon_social": datos.razon_social,
                "nit": datos.nit,
                "direccion": datos.direccion,
                "ciudad": datos.ciudad,
                "telefono": datos.telefono,
                "email": datos.email,
                "instrucciones_pago": datos.instrucciones_pago,
                "usuario": usuario_id,
                "cuando": cuando,
            },
        )

    # -- suscripciones -------------------------------------------------------------------

    async def crear(self, nueva: NuevaSuscripcion, estado: EstadoSuscripcion) -> Suscripcion:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO suscripciones (conjunto_id, estado, periodicidad, fecha_inicio,
                   fin_prueba, creada_por_id, creada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nueva.conjunto_id,
                estado,
                nueva.periodicidad,
                nueva.fecha_inicio,
                nueva.fin_prueba,
                nueva.creada_por_id,
                nueva.creada_en,
            ),
        )
        creada = await self.por_id(fila["id"])
        if creada is None:
            raise LookupError("La suscripción recién creada no existe")
        return creada

    async def listar(self) -> Sequence[Suscripcion]:
        filas = await self._todos(f"{_SUSCRIPCION} ORDER BY c.nombre")
        return [_suscripcion(f) for f in filas]

    async def por_id(self, suscripcion_id: UUID, *, bloquear: bool = False) -> Suscripcion | None:
        bloqueo = " FOR UPDATE OF s" if bloquear else ""
        fila = await self._uno(f"{_SUSCRIPCION} WHERE s.id = %s{bloqueo}", (suscripcion_id,))
        return _suscripcion(fila) if fila else None

    async def por_conjunto(self, conjunto_id: UUID) -> Suscripcion | None:
        fila = await self._uno(f"{_SUSCRIPCION} WHERE s.conjunto_id = %s", (conjunto_id,))
        return _suscripcion(fila) if fila else None

    async def estado_de(self, conjunto_id: UUID) -> EstadoSuscripcion | None:
        fila = await self._uno(
            "SELECT estado FROM suscripciones WHERE conjunto_id = %s", (conjunto_id,)
        )
        return EstadoSuscripcion(fila["estado"]) if fila else None

    async def cambiar_estado(self, suscripcion_id: UUID, estado: EstadoSuscripcion) -> None:
        await self._ejecutar(
            "UPDATE suscripciones SET estado = %s WHERE id = %s", (estado, suscripcion_id)
        )

    async def cambiar_periodicidad(self, suscripcion_id: UUID, periodicidad: Periodicidad) -> None:
        await self._ejecutar(
            "UPDATE suscripciones SET periodicidad = %s WHERE id = %s",
            (periodicidad, suscripcion_id),
        )

    async def fijar_fin_prueba(self, suscripcion_id: UUID, fin_prueba: date | None) -> None:
        await self._ejecutar(
            "UPDATE suscripciones SET fin_prueba = %s WHERE id = %s", (fin_prueba, suscripcion_id)
        )

    async def cancelar(self, suscripcion_id: UUID, motivo: str, cuando: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE suscripciones
               SET estado = 'CANCELADA', cancelada_en = %s, motivo_cancelacion = %s
             WHERE id = %s
            """,
            (cuando, motivo, suscripcion_id),
        )

    async def reactivar(self, nueva: NuevaReactivacion) -> None:
        await self._ejecutar(
            """
            INSERT INTO reactivaciones_suscripcion (suscripcion_id, cancelada_en,
                   motivo_cancelacion, motivo, inicio_cobro, reactivada_por_id, reactivada_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                nueva.suscripcion_id,
                nueva.cancelada_en,
                nueva.motivo_cancelacion,
                nueva.motivo,
                nueva.inicio_cobro,
                nueva.reactivada_por_id,
                nueva.reactivada_en,
            ),
        )
        await self._ejecutar(
            """
            UPDATE suscripciones
               SET estado = %s, cancelada_en = NULL, motivo_cancelacion = NULL,
                   reanudada_desde = %s
             WHERE id = %s
            """,
            (nueva.estado, nueva.reanudada_desde, nueva.suscripcion_id),
        )

    async def cobrables(self) -> Sequence[UUID]:
        filas = await self._todos(
            "SELECT id FROM suscripciones WHERE estado <> 'CANCELADA' ORDER BY creada_en"
        )
        return [f["id"] for f in filas]

    # -- conjuntos sin suscripción -------------------------------------------------------

    async def parametros(self) -> ParametrosSuscripcion:
        # Los valores por defecto son los de la tabla (migración 0032).
        await self._ejecutar(
            "INSERT INTO parametros_suscripcion DEFAULT VALUES ON CONFLICT (unica) DO NOTHING"
        )
        fila = await self._uno_obligatorio(
            "SELECT dias_gracia_sin_suscripcion, dias_aviso_fin_gracia FROM parametros_suscripcion"
        )
        return ParametrosSuscripcion(**fila)

    async def guardar_parametros(
        self, parametros: ParametrosSuscripcion, usuario_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO parametros_suscripcion (dias_gracia_sin_suscripcion,
                   dias_aviso_fin_gracia, actualizado_por_id, actualizado_en)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (unica) DO UPDATE SET
                dias_gracia_sin_suscripcion = EXCLUDED.dias_gracia_sin_suscripcion,
                dias_aviso_fin_gracia = EXCLUDED.dias_aviso_fin_gracia,
                actualizado_por_id = EXCLUDED.actualizado_por_id,
                actualizado_en = EXCLUDED.actualizado_en
            """,
            (
                parametros.dias_gracia_sin_suscripcion,
                parametros.dias_aviso_fin_gracia,
                usuario_id,
                cuando,
            ),
        )

    async def creado_el(self, conjunto_id: UUID) -> date | None:
        # La sesión usa la zona horaria de operación: el ``::date`` es la fecha local.
        fila = await self._uno(
            "SELECT creado_en::date AS creado_el FROM conjuntos WHERE id = %s", (conjunto_id,)
        )
        return fila["creado_el"] if fila else None

    async def sin_suscripcion(self) -> Sequence[ConjuntoSinSuscripcion]:
        filas = await self._todos(
            """
            SELECT c.id, c.nombre, c.creado_en::date AS creado_el FROM conjuntos c
             WHERE c.activo
               AND NOT EXISTS (SELECT 1 FROM suscripciones s WHERE s.conjunto_id = c.id)
             ORDER BY c.nombre
            """
        )
        return [
            ConjuntoSinSuscripcion(id=f["id"], nombre=f["nombre"], creado_el=f["creado_el"])
            for f in filas
        ]

    async def registrar_aviso_gracia(
        self, conjunto_id: UUID, motivo: str, gracia_hasta: date, cuando: datetime
    ) -> bool:
        return (
            await self._ejecutar(
                """
                INSERT INTO avisos_gracia_suscripcion (conjunto_id, motivo, gracia_hasta,
                       avisado_en)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (conjunto_id, motivo, gracia_hasta, cuando),
            )
            > 0
        )

    # -- condiciones negociadas ----------------------------------------------------------

    async def condiciones(self, suscripcion_id: UUID) -> Sequence[CondicionNegociada]:
        filas = await self._todos(
            """
            SELECT cn.*, u.nombre_completo AS aprobada_por_nombre
              FROM condiciones_negociadas cn JOIN usuarios u ON u.id = cn.aprobada_por_id
             WHERE cn.suscripcion_id = %s
             ORDER BY cn.vigente_desde DESC, cn.tipo
            """,
            (suscripcion_id,),
        )
        return [_condicion(f) for f in filas]

    async def crear_condicion(self, nueva: NuevaCondicion) -> CondicionNegociada:
        fila = await self._uno_obligatorio(
            """
            WITH nueva AS (
                INSERT INTO condiciones_negociadas (suscripcion_id, tipo, valor, vigente_desde,
                       vigente_hasta, motivo, aprobada_por_id, registrada_en)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
            )
            SELECT nueva.*, u.nombre_completo AS aprobada_por_nombre
              FROM nueva JOIN usuarios u ON u.id = nueva.aprobada_por_id
            """,
            (
                nueva.suscripcion_id,
                nueva.tipo,
                nueva.valor,
                nueva.vigente_desde,
                nueva.vigente_hasta,
                nueva.motivo,
                nueva.aprobada_por_id,
                nueva.registrada_en,
            ),
        )
        return _condicion(fila)

    async def terminar_condicion(self, condicion_id: UUID, hasta: date) -> None:
        await self._ejecutar(
            "UPDATE condiciones_negociadas SET vigente_hasta = %s WHERE id = %s",
            (hasta, condicion_id),
        )

    # -- facturas ------------------------------------------------------------------------

    async def viviendas_activas(self, conjunto_id: UUID) -> int:
        fila = await self._uno_obligatorio(
            """
            SELECT count(*) AS n FROM unidades
             WHERE conjunto_id = %s AND activa AND tipo IN ('APARTAMENTO', 'CASA')
            """,
            (conjunto_id,),
        )
        return int(fila["n"])

    async def bloquear_facturacion(self) -> None:
        await self._uno_obligatorio(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0)) IS NULL AS bloqueado",
            (_CANDADO_CONSECUTIVO,),
        )

    async def crear_factura(self, nueva: NuevaFacturaSuscripcion) -> FacturaSuscripcion:
        # El consecutivo es de toda la plataforma: quien emite toma antes el candado
        # transaccional (``bloquear_facturacion``); aquí se toma también por si acaso (es
        # reentrante dentro de la misma transacción).
        await self.bloquear_facturacion()
        liquidacion = nueva.liquidacion
        pagada = liquidacion.valor_total == 0
        fila = await self._uno_obligatorio(
            """
            INSERT INTO facturas_suscripcion (numero, suscripcion_id, conjunto_id, periodo_desde,
                   periodo_hasta, periodicidad, cantidad_viviendas, valor_base, descuentos,
                   valor_total, fecha_emision, fecha_vencimiento, estado, emitida_en, emisor)
            SELECT coalesce(max(numero), 0) + 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                   %s, %s, %s
              FROM facturas_suscripcion
            RETURNING id
            """,
            (
                nueva.suscripcion_id,
                nueva.conjunto_id,
                nueva.periodo_desde,
                nueva.periodo_hasta,
                nueva.periodicidad,
                liquidacion.cantidad_viviendas,
                liquidacion.valor_base,
                Jsonb(
                    [
                        {"concepto": p.concepto, "valor": p.valor, "negociado": p.negociado}
                        for p in liquidacion.pasos
                    ]
                ),
                liquidacion.valor_total,
                nueva.fecha_emision,
                nueva.fecha_vencimiento,
                EstadoFacturaSuscripcion.PAGADA if pagada else EstadoFacturaSuscripcion.PENDIENTE,
                nueva.emitida_en,
                Jsonb(_emisor_json(nueva.emisor)),
            ),
        )
        creada = await self.factura(fila["id"])
        if creada is None:
            raise LookupError("La factura recién creada no existe")
        return creada

    async def factura(
        self, factura_id: UUID, *, bloquear: bool = False
    ) -> FacturaSuscripcion | None:
        bloqueo = " FOR UPDATE OF f" if bloquear else ""
        fila = await self._uno(f"{_FACTURA} WHERE f.id = %s{bloqueo}", (factura_id,))
        return _factura(fila) if fila else None

    async def facturas(
        self, *, suscripcion_id: UUID | None = None, conjunto_id: UUID | None = None
    ) -> Sequence[FacturaSuscripcion]:
        filas = await self._todos(
            f"""
            {_FACTURA}
             WHERE (%(suscripcion)s::uuid IS NULL OR f.suscripcion_id = %(suscripcion)s)
               AND (%(conjunto)s::uuid IS NULL OR f.conjunto_id = %(conjunto)s)
             ORDER BY f.periodo_desde DESC, f.numero DESC
            """,
            {"suscripcion": suscripcion_id, "conjunto": conjunto_id},
        )
        return [_factura(f) for f in filas]

    async def vencer_facturas(self, suscripcion_id: UUID, hoy: date) -> int:
        return await self._ejecutar(
            """
            UPDATE facturas_suscripcion SET estado = 'VENCIDA'
             WHERE suscripcion_id = %s AND estado = 'PENDIENTE' AND fecha_vencimiento < %s
               AND valor_pagado < valor_total
            """,
            (suscripcion_id, hoy),
        )

    async def vencidas_con_saldo(self, suscripcion_id: UUID) -> Sequence[FacturaSuscripcion]:
        filas = await self._todos(
            f"""
            {_FACTURA}
             WHERE f.suscripcion_id = %s AND f.estado = 'VENCIDA'
             ORDER BY f.fecha_vencimiento
            """,
            (suscripcion_id,),
        )
        return [_factura(f) for f in filas]

    async def anular_factura(self, factura_id: UUID, motivo: str, cuando: datetime) -> None:
        await self._ejecutar(
            """
            UPDATE facturas_suscripcion
               SET estado = 'ANULADA', anulada_en = %s, motivo_anulacion = %s
             WHERE id = %s
            """,
            (cuando, motivo, factura_id),
        )

    async def abonar(self, factura_id: UUID, monto: int) -> FacturaSuscripcion:
        await self._ejecutar(
            """
            UPDATE facturas_suscripcion
               SET valor_pagado = valor_pagado + %(monto)s,
                   estado = CASE WHEN valor_pagado + %(monto)s = valor_total THEN 'PAGADA'
                                 ELSE estado END
             WHERE id = %(factura)s
            """,
            {"monto": monto, "factura": factura_id},
        )
        factura = await self.factura(factura_id)
        if factura is None:
            raise LookupError("La factura abonada no existe")
        return factura

    # -- pagos y métricas ----------------------------------------------------------------

    async def crear_pago(self, nuevo: NuevoPagoSuscripcion) -> PagoSuscripcion:
        fila = await self._uno_obligatorio(
            """
            WITH nuevo AS (
                INSERT INTO pagos_suscripcion (factura_id, monto, metodo, referencia, fecha_pago,
                       registrado_por_id, registrado_en)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING *
            )
            SELECT nuevo.*, u.nombre_completo AS registrado_por_nombre
              FROM nuevo JOIN usuarios u ON u.id = nuevo.registrado_por_id
            """,
            (
                nuevo.factura_id,
                nuevo.monto,
                nuevo.metodo,
                nuevo.referencia,
                nuevo.fecha_pago,
                nuevo.registrado_por_id,
                nuevo.registrado_en,
            ),
        )
        return _pago(fila)

    async def referencia_usada(self, metodo: MetodoPagoSuscripcion, referencia: str) -> bool:
        fila = await self._uno_obligatorio(
            """
            SELECT EXISTS (
                SELECT 1 FROM pagos_suscripcion
                 WHERE metodo = %s AND upper(btrim(referencia)) = upper(btrim(%s))
            ) AS usada
            """,
            (metodo, referencia),
        )
        return bool(fila["usada"])

    async def pagos(self, factura_id: UUID) -> Sequence[PagoSuscripcion]:
        filas = await self._todos(
            """
            SELECT p.*, u.nombre_completo AS registrado_por_nombre
              FROM pagos_suscripcion p JOIN usuarios u ON u.id = p.registrado_por_id
             WHERE p.factura_id = %s
             ORDER BY p.fecha_pago, p.registrado_en
            """,
            (factura_id,),
        )
        return [_pago(f) for f in filas]

    async def metricas(self, desde_mes: date, hasta_mes: date) -> MetricasPlataforma:
        totales = await self._uno_obligatorio(
            """
            SELECT
                (SELECT count(*) FROM conjuntos WHERE activo) AS conjuntos_activos,
                (SELECT count(*) FROM unidades u JOIN conjuntos c ON c.id = u.conjunto_id
                  WHERE c.activo AND u.activa AND u.tipo IN ('APARTAMENTO', 'CASA'))
                    AS viviendas_totales,
                (SELECT coalesce(sum(valor_total - valor_pagado), 0) FROM facturas_suscripcion
                  WHERE estado = 'VENCIDA') AS saldo_vencido,
                (SELECT coalesce(sum(monto), 0) FROM pagos_suscripcion
                  WHERE fecha_pago BETWEEN %(desde)s AND %(hasta)s) AS recaudado_mes,
                (SELECT coalesce(sum(CASE WHEN f.periodicidad = 'ANUAL'
                                          THEN f.valor_total / 12.0 ELSE f.valor_total END), 0)
                   FROM suscripciones s
                   JOIN LATERAL (
                        SELECT valor_total, periodicidad FROM facturas_suscripcion
                         WHERE suscripcion_id = s.id AND estado <> 'ANULADA'
                         ORDER BY periodo_desde DESC LIMIT 1
                   ) f ON true
                  WHERE s.estado = ANY(%(recurrentes)s)) AS ingresos_recurrentes
            """,
            {"desde": desde_mes, "hasta": hasta_mes, "recurrentes": list(_RECURRENTES)},
        )
        sin_suscripcion = await self.sin_suscripcion()
        por_estado = await self._todos(
            "SELECT estado, count(*) AS n FROM suscripciones GROUP BY estado"
        )
        return MetricasPlataforma(
            conjuntos_activos=int(totales["conjuntos_activos"]),
            viviendas_totales=int(totales["viviendas_totales"]),
            suscripciones={EstadoSuscripcion(f["estado"]): int(f["n"]) for f in por_estado},
            ingresos_recurrentes_mensuales=Decimal(totales["ingresos_recurrentes"]).quantize(
                Decimal(1)
            ),
            saldo_vencido=int(totales["saldo_vencido"]),
            recaudado_mes=int(totales["recaudado_mes"]),
            sin_suscripcion=tuple(sin_suscripcion),
        )
