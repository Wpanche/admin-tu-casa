"""Repositorio PostgreSQL de los informes de transparencia y de las cifras agregadas que los
componen. Ninguna consulta devuelve nombres, documentos ni unidades: solo totales y conteos."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from app.domain.enums import EstadoHallazgo, SeveridadHallazgo, TipoInforme
from app.domain.transparencia import (
    EjecucionCategoria,
    HallazgoPublicado,
    InformeTransparencia,
    ResumenControl,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase


def _informe(f: Fila) -> InformeTransparencia:
    return InformeTransparencia(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        tipo=TipoInforme(f["tipo"]),
        periodo=f["periodo"],
        datos=f["datos"],
        publicado_en=f["publicado_en"],
        enviado_a_propietarios=f["enviado_a_propietarios"],
    )


def _conteo(filas: Sequence[Fila]) -> dict[str, int]:
    return {str(f["clave"]): int(f["n"]) for f in filas}


class RepositorioInformesPostgres(RepositorioBase):
    async def crear(
        self,
        conjunto_id: UUID,
        tipo: TipoInforme,
        periodo: str,
        datos: Mapping[str, object],
        publicado_en: datetime,
    ) -> InformeTransparencia | None:
        fila = await self._uno(
            """
            INSERT INTO informes_transparencia (conjunto_id, tipo, periodo, datos, publicado_en)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (conjunto_id, tipo, periodo) DO NOTHING
            RETURNING *
            """,
            (conjunto_id, tipo, periodo, Jsonb(dict(datos)), publicado_en),
        )
        return _informe(fila) if fila else None

    async def por_id(self, conjunto_id: UUID, informe_id: UUID) -> InformeTransparencia | None:
        fila = await self._uno(
            "SELECT * FROM informes_transparencia WHERE conjunto_id = %s AND id = %s",
            (conjunto_id, informe_id),
        )
        return _informe(fila) if fila else None

    async def listar(self, conjunto_id: UUID) -> Sequence[InformeTransparencia]:
        filas = await self._todos(
            """
            SELECT * FROM informes_transparencia WHERE conjunto_id = %s
             ORDER BY periodo DESC, tipo
            """,
            (conjunto_id,),
        )
        return [_informe(f) for f in filas]

    async def existe(self, conjunto_id: UUID, tipo: TipoInforme, periodo: str) -> bool:
        fila = await self._uno(
            """
            SELECT 1 FROM informes_transparencia
             WHERE conjunto_id = %s AND tipo = %s AND periodo = %s
            """,
            (conjunto_id, tipo, periodo),
        )
        return fila is not None

    async def marcar_enviado(self, informe_id: UUID) -> None:
        await self._ejecutar(
            "UPDATE informes_transparencia SET enviado_a_propietarios = true WHERE id = %s",
            (informe_id,),
        )

    async def ejecucion_egresos(
        self, conjunto_id: UUID, desde: date, hasta: date
    ) -> Sequence[EjecucionCategoria]:
        filas = await self._todos(
            """
            SELECT c.nombre, COALESCE(sum(e.valor), 0) AS pagado, count(e.id) AS egresos,
                   p.valor AS presupuesto
              FROM categorias_egreso c
              LEFT JOIN egresos e
                     ON e.categoria_id = c.id AND e.estado <> 'ANULADO'
                    AND e.pagado_en IS NOT NULL AND e.fecha_pago BETWEEN %(desde)s AND %(hasta)s
              LEFT JOIN presupuestos_egreso p
                     ON p.categoria_id = c.id AND p.anio = extract(year FROM %(desde)s::date)
             WHERE c.conjunto_id = %(conjunto)s
             GROUP BY c.id, c.nombre, p.valor
            HAVING count(e.id) > 0 OR p.valor IS NOT NULL
             ORDER BY c.nombre
            """,
            {"conjunto": conjunto_id, "desde": desde, "hasta": hasta},
        )
        return [
            EjecucionCategoria(
                categoria=f["nombre"],
                pagado=int(f["pagado"]),
                egresos=int(f["egresos"]),
                presupuesto_anual=int(f["presupuesto"]) if f["presupuesto"] is not None else None,
            )
            for f in filas
        ]

    async def resumen_control(self, conjunto_id: UUID, desde: date, hasta: date) -> ResumenControl:
        rango = {"conjunto": conjunto_id, "desde": desde, "hasta": hasta}
        alertas = await self._todos(
            """
            SELECT tipo AS clave, count(*) AS n FROM alertas_control
             WHERE conjunto_id = %(conjunto)s AND fecha BETWEEN %(desde)s AND %(hasta)s
             GROUP BY tipo
            """,
            rango,
        )
        hallazgos = await self._todos(
            """
            SELECT estado AS clave, count(*) AS n FROM hallazgos_auditoria
             WHERE conjunto_id = %(conjunto)s AND creado_en::date BETWEEN %(desde)s AND %(hasta)s
             GROUP BY estado
            """,
            rango,
        )
        publicados = await self._todos(
            """
            SELECT numero, titulo, severidad, estado FROM hallazgos_auditoria
             WHERE conjunto_id = %(conjunto)s AND publicado_a_propietarios
               AND publicado_en::date BETWEEN %(desde)s AND %(hasta)s
             ORDER BY numero
            """,
            rango,
        )
        turnos = await self._todos(
            """
            SELECT estado AS clave, count(*) AS n FROM turnos_auditoria
             WHERE conjunto_id = %(conjunto)s AND inicio BETWEEN %(desde)s AND %(hasta)s
             GROUP BY estado
            """,
            rango,
        )
        aprobacion = await self._todos(
            """
            SELECT CASE WHEN NOT urgente THEN 'APROBADO_CONSEJO' ELSE estado END AS clave,
                   count(*) AS n
              FROM egresos
             WHERE conjunto_id = %(conjunto)s AND estado <> 'ANULADO' AND pagado_en IS NOT NULL
               AND fecha_pago BETWEEN %(desde)s AND %(hasta)s
             GROUP BY 1
            """,
            rango,
        )
        return ResumenControl(
            alertas=_conteo(alertas),
            hallazgos=_conteo(hallazgos),
            publicados=[
                HallazgoPublicado(
                    numero=f["numero"],
                    titulo=f["titulo"],
                    severidad=SeveridadHallazgo(f["severidad"]),
                    estado=EstadoHallazgo(f["estado"]),
                )
                for f in publicados
            ],
            turnos=_conteo(turnos),
            egresos_aprobacion=_conteo(aprobacion),
        )
