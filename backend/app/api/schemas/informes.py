"""Esquemas de los informes de transparencia."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.domain.enums import TipoInforme
from app.domain.transparencia import InformeTransparencia


class PublicacionInformeEntrada(Esquema):
    tipo: TipoInforme
    # AAAA-MM para el mensual; AAAA para el anual de asamblea.
    periodo: str = Field(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2]))?$")


class InformeSalida(Esquema):
    id: UUID
    tipo: TipoInforme
    periodo: str
    publicado_en: datetime
    enviado_a_propietarios: bool

    @classmethod
    def desde(cls, i: InformeTransparencia) -> "InformeSalida":
        return cls(
            id=i.id,
            tipo=i.tipo,
            periodo=i.periodo,
            publicado_en=i.publicado_en,
            enviado_a_propietarios=i.enviado_a_propietarios,
        )


class DetalleInformeSalida(InformeSalida):
    # Cifras agregadas tal como se publicaron (las claves ya están en camelCase).
    datos: dict[str, Any]

    @classmethod
    def detalle(cls, i: InformeTransparencia) -> "DetalleInformeSalida":
        return cls(
            id=i.id,
            tipo=i.tipo,
            periodo=i.periodo,
            publicado_en=i.publicado_en,
            enviado_a_propietarios=i.enviado_a_propietarios,
            datos=dict(i.datos),
        )
