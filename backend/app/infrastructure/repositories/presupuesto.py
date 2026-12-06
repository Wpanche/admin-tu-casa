"""Repositorio PostgreSQL de presupuestos: otros ingresos del borrador, versiones aprobadas
por la asamblea y movimientos de egresos del año para medir la ejecución."""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.presupuesto import (
    IngresoPresupuesto,
    MovimientosCategoria,
    NuevoPresupuestoAprobado,
    PresupuestoAprobado,
    Proyecto,
    RubroGasto,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase
from app.infrastructure.repositories.registros import _archivo, _columnas_archivo

_CONSULTA_VERSIONES = f"""
    SELECT p.*, u.nombre_completo AS aprobado_por_nombre, {_columnas_archivo("a", "acta_")}
      FROM presupuestos_aprobados p
      JOIN usuarios u ON u.id = p.aprobado_por_id
      JOIN archivos a ON a.id = p.acta_archivo_id
"""


def _version(f: Fila) -> PresupuestoAprobado:
    return PresupuestoAprobado(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        anio=f["anio"],
        version=f["version"],
        fecha_asamblea=f["fecha_asamblea"],
        acta=_archivo(f, "acta_"),
        proyecto=Proyecto(
            gastos=tuple(
                RubroGasto(UUID(g["categoriaId"]), g["nombre"], int(g["valor"]))
                for g in f["gastos"]
            ),
            ingresos=tuple(IngresoPresupuesto(i["nombre"], int(i["valor"])) for i in f["ingresos"]),
            porcentaje_fondo=Decimal(f["porcentaje_fondo"]),
        ),
        cuota_mensual=int(f["cuota_mensual"]),
        observaciones=f["observaciones"],
        aprobado_por_nombre=f["aprobado_por_nombre"],
        aprobado_en=f["aprobado_en"],
    )


class RepositorioPresupuestosPostgres(RepositorioBase):
    async def ingresos(self, conjunto_id: UUID, anio: int) -> Sequence[IngresoPresupuesto]:
        filas = await self._todos(
            "SELECT nombre, valor FROM ingresos_presupuesto "
            "WHERE conjunto_id = %s AND anio = %s ORDER BY lower(nombre)",
            (conjunto_id, anio),
        )
        return [IngresoPresupuesto(f["nombre"], int(f["valor"])) for f in filas]

    async def reemplazar_ingresos(
        self, conjunto_id: UUID, anio: int, ingresos: Sequence[IngresoPresupuesto]
    ) -> None:
        await self._ejecutar(
            "DELETE FROM ingresos_presupuesto WHERE conjunto_id = %s AND anio = %s",
            (conjunto_id, anio),
        )
        for ingreso in ingresos:
            await self._ejecutar(
                "INSERT INTO ingresos_presupuesto (conjunto_id, anio, nombre, valor) "
                "VALUES (%s, %s, %s, %s)",
                (conjunto_id, anio, ingreso.nombre, ingreso.valor),
            )

    async def versiones(self, conjunto_id: UUID, anio: int) -> Sequence[PresupuestoAprobado]:
        filas = await self._todos(
            f"{_CONSULTA_VERSIONES} WHERE p.conjunto_id = %s AND p.anio = %s "
            "ORDER BY p.version DESC",
            (conjunto_id, anio),
        )
        return [_version(f) for f in filas]

    async def aprobar(self, nuevo: NuevoPresupuestoAprobado) -> PresupuestoAprobado:
        proyecto = nuevo.proyecto
        fila = await self._uno_obligatorio(
            """
            INSERT INTO presupuestos_aprobados (
                conjunto_id, anio, version, fecha_asamblea, acta_archivo_id, gastos, ingresos,
                porcentaje_fondo, cuota_mensual, observaciones, aprobado_por_id, aprobado_en)
            SELECT %(conjunto)s, %(anio)s, COALESCE(max(version), 0) + 1, %(fecha)s, %(acta)s,
                   %(gastos)s, %(ingresos)s, %(fondo)s, %(cuota)s, %(observaciones)s,
                   %(por)s, %(en)s
              FROM presupuestos_aprobados
             WHERE conjunto_id = %(conjunto)s AND anio = %(anio)s
            RETURNING id
            """,
            {
                "conjunto": nuevo.conjunto_id,
                "anio": nuevo.anio,
                "fecha": nuevo.fecha_asamblea,
                "acta": nuevo.acta_archivo_id,
                "gastos": Jsonb(
                    [
                        {"categoriaId": str(g.categoria_id), "nombre": g.nombre, "valor": g.valor}
                        for g in proyecto.gastos
                    ]
                ),
                "ingresos": Jsonb(
                    [{"nombre": i.nombre, "valor": i.valor} for i in proyecto.ingresos]
                ),
                "fondo": proyecto.porcentaje_fondo,
                "cuota": proyecto.cuota_mensual,
                "observaciones": nuevo.observaciones,
                "por": nuevo.aprobado_por_id,
                "en": nuevo.aprobado_en,
            },
        )
        creada = await self._uno_obligatorio(
            f"{_CONSULTA_VERSIONES} WHERE p.id = %s", (fila["id"],)
        )
        return _version(creada)

    async def movimientos(
        self, conjunto_id: UUID, anio: int, hasta: date, anio_en_curso: int
    ) -> Mapping[UUID, MovimientosCategoria]:
        filas = await self._todos(
            """
            SELECT c.id, c.nombre,
                   COALESCE(jsonb_object_agg(p.mes, p.valor) FILTER (WHERE p.mes IS NOT NULL),
                            '{}') AS pagado,
                   COALESCE(max(o.comprometido), 0) AS comprometido,
                   COALESCE(max(o.en_tramite), 0) AS en_tramite
              FROM categorias_egreso c
              LEFT JOIN (
                    SELECT categoria_id, extract(month FROM fecha_pago)::int AS mes,
                           sum(valor) AS valor
                      FROM egresos
                     WHERE conjunto_id = %(conjunto)s AND estado <> 'ANULADO'
                       AND pagado_en IS NOT NULL
                       AND fecha_pago BETWEEN make_date(%(anio)s, 1, 1) AND %(hasta)s
                     GROUP BY categoria_id, mes
              ) p ON p.categoria_id = c.id
              LEFT JOIN (
                    SELECT categoria_id,
                           sum(valor) FILTER (WHERE estado = 'APROBADO') AS comprometido,
                           sum(valor) FILTER (WHERE estado = 'PENDIENTE_APROBACION')
                               AS en_tramite
                      FROM egresos
                     WHERE conjunto_id = %(conjunto)s
                       AND greatest(extract(year FROM fecha)::int, %(en_curso)s) = %(anio)s
                     GROUP BY categoria_id
              ) o ON o.categoria_id = c.id
             WHERE c.conjunto_id = %(conjunto)s
             GROUP BY c.id, c.nombre
            """,
            {"conjunto": conjunto_id, "anio": anio, "hasta": hasta, "en_curso": anio_en_curso},
        )
        return {
            f["id"]: MovimientosCategoria(
                nombre=f["nombre"],
                pagado_por_mes={int(mes): int(valor) for mes, valor in f["pagado"].items()},
                comprometido=int(f["comprometido"]),
                en_tramite=int(f["en_tramite"]),
            )
            for f in filas
        }

    async def bloquear_categoria(self, conjunto_id: UUID, categoria_id: UUID) -> None:
        await self._uno_obligatorio(
            "SELECT id FROM categorias_egreso WHERE conjunto_id = %s AND id = %s FOR UPDATE",
            (conjunto_id, categoria_id),
        )
