"""Repositorio PostgreSQL de los cambios del consejo de administración."""

from collections.abc import Sequence
from datetime import date, datetime
from uuid import UUID

from app.domain.consejo import (
    CambioConsejo,
    EstadoCambioConsejo,
    NuevoCambioConsejo,
    RevisorCambioConsejo,
    VotoCambioConsejo,
    VotoConsejero,
)
from app.infrastructure.repositories.base import Fila, RepositorioBase

_CONSULTA = """
    SELECT c.*,
           COALESCE((
               SELECT jsonb_agg(jsonb_build_object(
                          'usuario_id', v.usuario_id, 'nombre', u.nombre_completo,
                          'voto', v.voto, 'comentario', v.comentario, 'votado_en', v.votado_en)
                      ORDER BY v.votado_en)
                 FROM votos_cambio_consejo v
                 JOIN usuarios u ON u.id = v.usuario_id
                WHERE v.cambio_id = c.id), '[]'::jsonb) AS votos
      FROM cambios_consejo c
"""


def _cambio(f: Fila) -> CambioConsejo:
    return CambioConsejo(
        id=f["id"],
        conjunto_id=f["conjunto_id"],
        acta_documento_id=f["acta_documento_id"],
        fecha_asamblea=f["fecha_asamblea"],
        periodo_hasta=f["periodo_hasta"],
        entrantes=tuple(f["entrantes"]),
        salientes=tuple(f["salientes"]),
        revisa=RevisorCambioConsejo(f["revisa"]),
        estado=EstadoCambioConsejo(f["estado"]),
        motivo_rechazo=f["motivo_rechazo"],
        propuesto_por_id=f["propuesto_por_id"],
        propuesto_en=f["propuesto_en"],
        resuelto_en=f["resuelto_en"],
        eleccion_id=f["eleccion_id"],
        votos=tuple(
            VotoConsejero(
                usuario_id=UUID(v["usuario_id"]),
                nombre_completo=v["nombre"],
                voto=VotoCambioConsejo(v["voto"]),
                comentario=v["comentario"],
                votado_en=datetime.fromisoformat(v["votado_en"]),
            )
            for v in f["votos"]
        ),
    )


class RepositorioCambiosConsejoPostgres(RepositorioBase):
    async def crear(self, nuevo: NuevoCambioConsejo) -> CambioConsejo:
        fila = await self._uno_obligatorio(
            """
            INSERT INTO cambios_consejo (conjunto_id, acta_documento_id, fecha_asamblea,
                                         periodo_hasta, entrantes, salientes, revisa,
                                         propuesto_por_id, propuesto_en, eleccion_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                nuevo.conjunto_id,
                nuevo.acta_documento_id,
                nuevo.fecha_asamblea,
                nuevo.periodo_hasta,
                list(nuevo.entrantes),
                list(nuevo.salientes),
                str(nuevo.revisa),
                nuevo.propuesto_por_id,
                nuevo.propuesto_en,
                nuevo.eleccion_id,
            ),
        )
        creado = await self.por_id(fila["id"])
        if creado is None:
            raise LookupError("El cambio de consejo recién creado no existe")
        return creado

    async def por_id(self, cambio_id: UUID, *, bloquear: bool = False) -> CambioConsejo | None:
        if bloquear:
            await self._ejecutar(
                "SELECT 1 FROM cambios_consejo WHERE id = %s FOR UPDATE", (cambio_id,)
            )
        fila = await self._uno(f"{_CONSULTA} WHERE c.id = %s", (cambio_id,))
        return _cambio(fila) if fila else None

    async def pendiente(self, conjunto_id: UUID) -> CambioConsejo | None:
        fila = await self._uno(
            f"{_CONSULTA} WHERE c.conjunto_id = %s AND c.estado = 'PENDIENTE'", (conjunto_id,)
        )
        return _cambio(fila) if fila else None

    async def de_conjunto(self, conjunto_id: UUID, limite: int) -> Sequence[CambioConsejo]:
        filas = await self._todos(
            f"{_CONSULTA} WHERE c.conjunto_id = %s ORDER BY c.propuesto_en DESC LIMIT %s",
            (conjunto_id, limite),
        )
        return [_cambio(f) for f in filas]

    async def ultimo_aprobado(self, conjunto_id: UUID) -> CambioConsejo | None:
        fila = await self._uno(
            f"""{_CONSULTA}
             WHERE c.conjunto_id = %s AND c.estado = 'APROBADO'
             ORDER BY c.resuelto_en DESC LIMIT 1""",
            (conjunto_id,),
        )
        return _cambio(fila) if fila else None

    async def pendientes(self) -> Sequence[CambioConsejo]:
        filas = await self._todos(
            f"{_CONSULTA} WHERE c.estado = 'PENDIENTE' ORDER BY c.propuesto_en"
        )
        return [_cambio(f) for f in filas]

    async def votar(
        self,
        cambio_id: UUID,
        usuario_id: UUID,
        voto: VotoCambioConsejo,
        comentario: str | None,
        ahora: datetime,
    ) -> None:
        await self._ejecutar(
            """
            INSERT INTO votos_cambio_consejo (cambio_id, usuario_id, voto, comentario, votado_en)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (cambio_id, usuario_id, str(voto), comentario, ahora),
        )

    async def resolver(
        self,
        cambio_id: UUID,
        estado: EstadoCambioConsejo,
        resuelto_por_id: UUID | None,
        ahora: datetime,
        motivo_rechazo: str | None = None,
    ) -> None:
        await self._ejecutar(
            """
            UPDATE cambios_consejo
               SET estado = %s, resuelto_por_id = %s, resuelto_en = %s, motivo_rechazo = %s
             WHERE id = %s AND estado = 'PENDIENTE'
            """,
            (str(estado), resuelto_por_id, ahora, motivo_rechazo, cambio_id),
        )

    async def periodos_vencidos(self, hoy: date) -> Sequence[CambioConsejo]:
        filas = await self._todos(
            f"""{_CONSULTA}
             WHERE c.estado = 'APROBADO'
               AND c.periodo_hasta < %s
               AND c.vencimiento_avisado_en IS NULL
               AND NOT EXISTS (
                   SELECT 1 FROM cambios_consejo o
                    WHERE o.conjunto_id = c.conjunto_id
                      AND (o.estado = 'PENDIENTE'
                           OR (o.estado = 'APROBADO' AND o.resuelto_en > c.resuelto_en)))
             ORDER BY c.periodo_hasta""",
            (hoy,),
        )
        return [_cambio(f) for f in filas]

    async def marcar_vencimiento_avisado(self, cambio_id: UUID, ahora: datetime) -> None:
        await self._ejecutar(
            "UPDATE cambios_consejo SET vencimiento_avisado_en = %s WHERE id = %s",
            (ahora, cambio_id),
        )
