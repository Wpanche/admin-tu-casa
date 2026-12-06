from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.api.schemas.base import Esquema
from app.domain.retencion import MAX_DIAS_RETENCION, MIN_DIAS_RETENCION, RetencionPlataforma

Dias = Annotated[int, Field(ge=MIN_DIAS_RETENCION, le=MAX_DIAS_RETENCION, strict=True)]


class RetencionPlataformaEntrada(Esquema):
    """Plazos de retención de la plataforma, en días (1 a 3650)."""

    dias_eventos_domicilios: Dias
    dias_cuerpo_correos: Dias
    dias_avisos_push: Dias

    def a_retencion(self) -> RetencionPlataforma:
        return RetencionPlataforma(
            dias_eventos_domicilios=self.dias_eventos_domicilios,
            dias_cuerpo_correos=self.dias_cuerpo_correos,
            dias_avisos_push=self.dias_avisos_push,
        )


class RetencionPlataformaSalida(Esquema):
    dias_eventos_domicilios: int
    dias_cuerpo_correos: int
    dias_avisos_push: int
    # ``None`` mientras rijan los valores por defecto.
    actualizado_en: datetime | None

    @classmethod
    def desde(cls, r: RetencionPlataforma) -> "RetencionPlataformaSalida":
        return cls(
            dias_eventos_domicilios=r.dias_eventos_domicilios,
            dias_cuerpo_correos=r.dias_cuerpo_correos,
            dias_avisos_push=r.dias_avisos_push,
            actualizado_en=r.actualizado_en,
        )
