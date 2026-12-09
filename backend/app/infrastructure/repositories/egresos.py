"""Repositorio PostgreSQL de egresos: configuración, categorías con presupuesto, egresos y
votos del consejo."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.enums import DecisionVoto, EstadoEgreso, MedioPagoEgreso, ReglaAprobacion
from app.domain.transparencia import (
    CategoriaEgreso,
    ConfiguracionEgresos,
    DatosCategoriaEgreso,
    DatosEgreso,
    Egreso,
    EnvioEgreso,
    NuevoEgreso,
    PagoEgreso,
    VotoEgreso,
)
from app.infrastructure.repositories.base import Fila, Filtros
from app.infrastructure.repositories.comunidad import RepositorioConConsecutivos

_CONSULTA_EGRESOS = """
    SELECT e.*, c.nombre AS categoria_nombre, p.nombre AS proveedor_nombre,
           p.nit AS proveedor_nit, a.hash_sha256 AS soporte_hash,
           u.nombre_completo AS registrado_por_nombre
      FROM egresos e
      JOIN categorias_egreso c ON c.id = e.categoria_id
      JOIN proveedores p ON p.id = e.proveedor_id
      JOIN archivos a ON a.id = e.soporte_archivo_id
      JOIN usuarios u ON u.id = e.registrado_por_id
"""

# Estados que cuentan para el acumulado por proveedor (enviados y no descartados).
_VIGENTES = (
    "'PENDIENTE_APROBACION', 'APROBADO', 'PAGADO', 'PENDIENTE_RATIFICACION', 'RATIFICADO', "
    "'NO_RATIFICADO'"
)


def _egreso(f: Fila) -> Egreso:
    return Egreso(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        anio=f["anio"],
        numero=f["numero"],
        datos=DatosEgreso(
            fecha=f["fecha"],
            categoria_id=f["categoria_id"],
            proveedor_id=f["proveedor_id"],
            contrato_id=f["contrato_id"],
            descripcion=f["descripcion"],
            valor=int(f["valor"]),
            medio_pago=MedioPagoEgreso(f["medio_pago"]),
        ),
        categoria_nombre=f["categoria_nombre"],
        proveedor_nombre=f["proveedor_nombre"],
        proveedor_nit=f["proveedor_nit"],
        soporte_archivo_id=f["soporte_archivo_id"],
        soporte_hash=f["soporte_hash"],
        comprobante_archivo_id=f["comprobante_archivo_id"],
        movimiento_bancario_id=f["movimiento_bancario_id"],
        urgente=f["urgente"],
        motivo_urgencia=f["motivo_urgencia"],
        regla_aprobacion=(
            ReglaAprobacion(f["regla_aprobacion"]) if f["regla_aprobacion"] else None
        ),
        aprobadores_requeridos=tuple(f["aprobadores_requeridos"] or ()),
        valor_acumulado=(int(f["valor_acumulado"]) if f["valor_acumulado"] is not None else None),
        estado=EstadoEgreso(f["estado"]),
        enviado_en=f["enviado_en"],
        recordado_en=f["recordado_en"],
        resuelto_en=f["resuelto_en"],
        fecha_pago=f["fecha_pago"],
        pagado_en=f["pagado_en"],
        pagado_por_id=f["pagado_por_id"],
        retenciones=int(f["retenciones"]),
        motivo_anulacion=f["motivo_anulacion"],
        anulado_en=f["anulado_en"],
        registrado_por_id=f["registrado_por_id"],
        registrado_por_nombre=f["registrado_por_nombre"],
        registrado_en=f["registrado_en"],
    )


class RepositorioEgresosPostgres(RepositorioConConsecutivos):
    # -- configuración y categorías -----------------------------------------------------

    async def configuracion(self, conjunto_id: UUID) -> ConfiguracionEgresos:
        f = await self._uno_obligatorio(
            "SELECT * FROM configuracion_egresos WHERE conjunto_id = %s", (conjunto_id,)
        )
        return ConfiguracionEgresos(
            conjunto_id=f["conjunto_id"],
            umbral_unanimidad=int(f["umbral_unanimidad"]),
            dias_recordatorio=f["dias_recordatorio"],
            permite_urgentes=f["permite_urgentes"],
            tope_urgente=int(f["tope_urgente"]),
            dias_aviso_vencimiento=f["dias_aviso_vencimiento"],
            licitacion_min_propuestas=f["licitacion_min_propuestas"],
            umbral_licitacion=int(f["umbral_licitacion"]),
        )

    async def guardar_configuracion(self, configuracion: ConfiguracionEgresos) -> None:
        await self._ejecutar(
            """
            UPDATE configuracion_egresos
               SET umbral_unanimidad = %s, dias_recordatorio = %s, permite_urgentes = %s,
                   tope_urgente = %s, dias_aviso_vencimiento = %s,
                   licitacion_min_propuestas = %s, umbral_licitacion = %s
             WHERE conjunto_id = %s
            """,
            (
                configuracion.umbral_unanimidad,
                configuracion.dias_recordatorio,
                configuracion.permite_urgentes,
                configuracion.tope_urgente,
                configuracion.dias_aviso_vencimiento,
                configuracion.licitacion_min_propuestas,
                configuracion.umbral_licitacion,
                configuracion.conjunto_id,
            ),
        )

    async def categorias(self, conjunto_id: UUID) -> Sequence[CategoriaEgreso]:
        filas = await self._todos(
            """
            SELECT c.id, c.conjunto_id, c.nombre, c.activa,
                   coalesce(jsonb_object_agg(p.anio, p.valor) FILTER (WHERE p.anio IS NOT NULL),
                            '{}') AS presupuestos
              FROM categorias_egreso c
              LEFT JOIN presupuestos_egreso p ON p.categoria_id = c.id
             WHERE c.conjunto_id = %s
             GROUP BY c.id
             ORDER BY c.activa DESC, c.nombre
            """,
            (conjunto_id,),
        )
        return [
            CategoriaEgreso(
                id=f["id"],
                conjunto_id=f["conjunto_id"],
                datos=DatosCategoriaEgreso(
                    nombre=f["nombre"],
                    activa=f["activa"],
                    presupuestos={int(k): int(v) for k, v in f["presupuestos"].items()},
                ),
            )
            for f in filas
        ]

    async def _guardar_presupuestos(
        self, conjunto_id: UUID, categoria_id: UUID, datos: DatosCategoriaEgreso
    ) -> None:
        await self._ejecutar(
            "DELETE FROM presupuestos_egreso WHERE categoria_id = %s AND conjunto_id = %s",
            (categoria_id, conjunto_id),
        )
        for anio, valor in sorted(datos.presupuestos.items()):
            await self._ejecutar(
                "INSERT INTO presupuestos_egreso (categoria_id, conjunto_id, anio, valor) "
                "VALUES (%s, %s, %s, %s)",
                (categoria_id, conjunto_id, anio, valor),
            )

    async def crear_categoria(
        self, conjunto_id: UUID, datos: DatosCategoriaEgreso
    ) -> CategoriaEgreso:
        f = await self._uno_obligatorio(
            "INSERT INTO categorias_egreso (conjunto_id, nombre, activa) VALUES (%s, %s, %s) "
            "RETURNING id",
            (conjunto_id, datos.nombre, datos.activa),
        )
        await self._guardar_presupuestos(conjunto_id, f["id"], datos)
        return CategoriaEgreso(id=f["id"], conjunto_id=conjunto_id, datos=datos)

    async def actualizar_categoria(
        self, conjunto_id: UUID, categoria_id: UUID, datos: DatosCategoriaEgreso
    ) -> None:
        await self._ejecutar(
            "UPDATE categorias_egreso SET nombre = %s, activa = %s "
            "WHERE id = %s AND conjunto_id = %s",
            (datos.nombre, datos.activa, categoria_id, conjunto_id),
        )
        await self._guardar_presupuestos(conjunto_id, categoria_id, datos)

    # -- egresos ------------------------------------------------------------------------

    async def crear(self, nuevo: NuevoEgreso) -> Egreso:
        datos = nuevo.datos
        anio = datos.fecha.year
        numero = await self._siguiente_consecutivo(nuevo.conjunto_id, "EGRESO", anio)
        f = await self._uno_obligatorio(
            """
            INSERT INTO egresos (conjunto_id, anio, numero, fecha, categoria_id, proveedor_id,
                contrato_id, descripcion, valor, medio_pago, soporte_archivo_id, estado,
                registrado_por_id, registrado_en, actualizado_en)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'BORRADOR', %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                anio,
                numero,
                datos.fecha,
                datos.categoria_id,
                datos.proveedor_id,
                datos.contrato_id,
                datos.descripcion,
                datos.valor,
                str(datos.medio_pago),
                nuevo.soporte_archivo_id,
                nuevo.registrado_por_id,
                nuevo.registrado_en,
                nuevo.registrado_en,
            ),
        )
        egreso = await self.por_id(nuevo.conjunto_id, f["id"])
        if egreso is None:
            raise LookupError("El egreso recién creado no existe")
        return egreso

    async def por_id(
        self, conjunto_id: UUID, egreso_id: UUID, *, bloquear: bool = False
    ) -> Egreso | None:
        bloqueo = " FOR UPDATE OF e" if bloquear else ""
        f = await self._uno(
            f"{_CONSULTA_EGRESOS} WHERE e.id = %s AND e.conjunto_id = %s{bloqueo}",
            (egreso_id, conjunto_id),
        )
        return _egreso(f) if f else None

    async def listar(
        self,
        conjunto_id: UUID,
        *,
        estados: frozenset[EstadoEgreso] | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> Sequence[Egreso]:
        filtros = Filtros("e.conjunto_id = %s", conjunto_id)
        if estados:
            filtros.y("e.estado = ANY(%s)", [str(e) for e in estados])
        if desde is not None:
            filtros.y("e.fecha >= %s", desde)
        if hasta is not None:
            filtros.y("e.fecha <= %s", hasta)
        filas = await self._todos(
            f"{_CONSULTA_EGRESOS} WHERE {filtros.sql} "
            "ORDER BY e.fecha DESC, e.anio DESC, e.numero DESC LIMIT 2000",
            filtros.parametros,
        )
        return [_egreso(f) for f in filas]

    async def acumulado_proveedor(
        self,
        conjunto_id: UUID,
        proveedor_id: UUID,
        fecha: date,
        dias: int,
        enviados_desde: datetime,
        excluir: UUID,
    ) -> int:
        # El proveedor queda bloqueado hasta el fin de la transacción: un segundo envío al
        # mismo proveedor espera y ve el primero ya sumado.
        await self._uno_obligatorio(
            "SELECT id FROM proveedores WHERE conjunto_id = %s AND id = %s FOR UPDATE",
            (conjunto_id, proveedor_id),
        )
        f = await self._uno_obligatorio(
            f"""
            SELECT coalesce(sum(valor), 0) AS total FROM egresos
             WHERE conjunto_id = %(conjunto)s AND proveedor_id = %(proveedor)s
               AND id <> %(excluir)s AND estado IN ({_VIGENTES})
               AND (fecha BETWEEN %(fecha)s::date - %(dias)s AND %(fecha)s::date + %(dias)s
                    OR enviado_en >= %(desde)s)
            """,
            {
                "conjunto": conjunto_id,
                "proveedor": proveedor_id,
                "excluir": excluir,
                "fecha": fecha,
                "dias": dias,
                "desde": enviados_desde,
            },
        )
        return int(f["total"])

    async def urgentes_proveedor(
        self, conjunto_id: UUID, proveedor_id: UUID, pagados_desde: date, excluir: UUID
    ) -> int:
        await self._uno_obligatorio(
            "SELECT id FROM proveedores WHERE conjunto_id = %s AND id = %s FOR UPDATE",
            (conjunto_id, proveedor_id),
        )
        f = await self._uno_obligatorio(
            """
            SELECT coalesce(sum(valor), 0) AS total FROM egresos
             WHERE conjunto_id = %s AND proveedor_id = %s AND id <> %s AND urgente
               AND estado IN ('PENDIENTE_RATIFICACION', 'RATIFICADO', 'NO_RATIFICADO')
               AND fecha_pago >= %s
            """,
            (conjunto_id, proveedor_id, excluir, pagados_desde),
        )
        return int(f["total"])

    async def enviar(self, conjunto_id: UUID, egreso_id: UUID, envio: EnvioEgreso) -> None:
        await self._ejecutar(
            """
            UPDATE egresos
               SET estado = %s, regla_aprobacion = %s, aprobadores_requeridos = %s,
                   valor_acumulado = %s, urgente = %s, motivo_urgencia = %s, enviado_en = %s,
                   actualizado_en = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                str(envio.estado),
                str(envio.regla),
                list(envio.aprobadores),
                envio.valor_acumulado,
                envio.urgente,
                envio.motivo_urgencia,
                envio.cuando,
                envio.cuando,
                egreso_id,
                conjunto_id,
            ),
        )

    async def resolver(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, cuando: datetime
    ) -> None:
        await self._ejecutar(
            "UPDATE egresos SET estado = %s, resuelto_en = %s, actualizado_en = %s "
            "WHERE id = %s AND conjunto_id = %s",
            (str(estado), cuando, cuando, egreso_id, conjunto_id),
        )

    async def pagar(
        self, conjunto_id: UUID, egreso_id: UUID, estado: EstadoEgreso, pago: PagoEgreso
    ) -> None:
        await self._ejecutar(
            """
            UPDATE egresos
               SET estado = %s, fecha_pago = %s, comprobante_archivo_id = %s,
                   movimiento_bancario_id = %s, retenciones = %s, pagado_por_id = %s,
                   pagado_en = %s, actualizado_en = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (
                str(estado),
                pago.fecha_pago,
                pago.comprobante_archivo_id,
                pago.movimiento_bancario_id,
                pago.retenciones,
                pago.pagado_por_id,
                pago.cuando,
                pago.cuando,
                egreso_id,
                conjunto_id,
            ),
        )

    async def ligar_movimiento(
        self, conjunto_id: UUID, egreso_id: UUID, movimiento_id: UUID
    ) -> None:
        await self._ejecutar(
            "UPDATE egresos SET movimiento_bancario_id = %s WHERE id = %s AND conjunto_id = %s",
            (movimiento_id, egreso_id, conjunto_id),
        )

    async def anular(
        self, conjunto_id: UUID, egreso_id: UUID, motivo: str, usuario_id: UUID, cuando: datetime
    ) -> None:
        await self._ejecutar(
            """
            UPDATE egresos
               SET estado = 'ANULADO', motivo_anulacion = %s, anulado_por_id = %s,
                   anulado_en = %s, actualizado_en = %s
             WHERE id = %s AND conjunto_id = %s
            """,
            (motivo, usuario_id, cuando, cuando, egreso_id, conjunto_id),
        )

    # -- votos --------------------------------------------------------------------------

    async def votar(
        self,
        conjunto_id: UUID,
        egreso_id: UUID,
        consejero_id: UUID,
        decision: DecisionVoto,
        comentario: str | None,
        cuando: datetime,
    ) -> bool:
        f = await self._uno(
            """
            INSERT INTO aprobaciones_egreso (egreso_id, conjunto_id, consejero_id, decision,
                comentario, fecha)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (egreso_id, consejero_id) DO NOTHING
            RETURNING egreso_id
            """,
            (egreso_id, conjunto_id, consejero_id, str(decision), comentario, cuando),
        )
        return f is not None

    async def votos(self, egreso_id: UUID) -> Sequence[VotoEgreso]:
        filas = await self._todos(
            """
            SELECT a.egreso_id, a.consejero_id, u.nombre_completo AS consejero_nombre,
                   a.decision, a.comentario, a.fecha
              FROM aprobaciones_egreso a
              JOIN usuarios u ON u.id = a.consejero_id
             WHERE a.egreso_id = %s
             ORDER BY a.fecha
            """,
            (egreso_id,),
        )
        return [
            VotoEgreso(
                egreso_id=f["egreso_id"],
                consejero_id=f["consejero_id"],
                consejero_nombre=f["consejero_nombre"],
                decision=DecisionVoto(f["decision"]),
                comentario=f["comentario"],
                fecha=f["fecha"],
            )
            for f in filas
        ]

    async def en_votacion(self) -> Sequence[Egreso]:
        filas = await self._todos(
            f"{_CONSULTA_EGRESOS} WHERE e.estado IN "
            "('PENDIENTE_APROBACION', 'PENDIENTE_RATIFICACION') ORDER BY e.enviado_en LIMIT 1000"
        )
        return [_egreso(f) for f in filas]

    async def marcar_recordado(self, egreso_id: UUID, cuando: datetime) -> None:
        await self._ejecutar(
            "UPDATE egresos SET recordado_en = %s WHERE id = %s", (cuando, egreso_id)
        )

    async def con_movimiento(self, conjunto_id: UUID, movimiento_id: UUID) -> Egreso | None:
        f = await self._uno(
            f"{_CONSULTA_EGRESOS} WHERE e.conjunto_id = %s AND e.movimiento_bancario_id = %s "
            "AND e.estado <> 'ANULADO'",
            (conjunto_id, movimiento_id),
        )
        return _egreso(f) if f else None

    async def con_soporte(self, conjunto_id: UUID, hash_sha256: str) -> Sequence[Egreso]:
        filas = await self._todos(
            f"{_CONSULTA_EGRESOS} WHERE e.conjunto_id = %s AND a.hash_sha256 = %s "
            "AND e.estado <> 'ANULADO' ORDER BY e.registrado_en",
            (conjunto_id, hash_sha256),
        )
        return [_egreso(f) for f in filas]
