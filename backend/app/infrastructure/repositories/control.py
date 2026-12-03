"""Repositorio PostgreSQL de las alertas de control."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from app.domain.enums import TipoAlertaControl
from app.domain.transparencia import AlertaControl, NuevaAlerta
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
