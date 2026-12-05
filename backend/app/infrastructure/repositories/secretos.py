"""Referencias a Secrets Manager que todavía se usan.

Una referencia está en uso si la guarda la configuración vigente (Wompi, Factus, apps de
domicilios) o una solicitud de cambio que aún no se aplicó: la propuesta crea el secreto antes
de que el consejo la apruebe.
"""

from collections.abc import Sequence

from app.infrastructure.repositories.base import RepositorioBase


class RepositorioReferenciasSecretosPostgres(RepositorioBase):
    async def en_uso(self, referencias: Sequence[str]) -> frozenset[str]:
        filas = await self._todos(
            """
            SELECT r FROM unnest(%s::text[]) AS r
             WHERE EXISTS (SELECT 1 FROM configuracion_recaudo WHERE wompi_secreto_ref = r)
                OR EXISTS (SELECT 1 FROM configuracion_contable WHERE factus_secreto_ref = r)
                OR EXISTS (SELECT 1 FROM proveedores_domicilios WHERE secreto_ref = r)
                OR EXISTS (SELECT 1 FROM solicitudes_cambio s
                            WHERE (s.estado = 'PENDIENTE'
                                   OR (s.estado = 'APROBADA' AND s.aplicada_en IS NULL))
                              AND strpos(s.cambios::text, r) > 0)
            """,
            (list(referencias),),
        )
        return frozenset(f["r"] for f in filas)
