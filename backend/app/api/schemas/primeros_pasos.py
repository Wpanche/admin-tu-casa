from collections.abc import Sequence

from app.api.schemas.base import Esquema
from app.domain.primeros_pasos import EstadoPaso, Paso, ResponsablePaso, completos


class PrimerPasoSalida(Esquema):
    clave: str
    estado: EstadoPaso
    obligatorio: bool
    responsable: ResponsablePaso
    hechos: int | None
    total: int | None

    @classmethod
    def desde(cls, paso: Paso) -> "PrimerPasoSalida":
        return cls(
            clave=paso.clave,
            estado=paso.estado,
            obligatorio=paso.obligatorio,
            responsable=paso.responsable,
            hechos=paso.hechos,
            total=paso.total,
        )


class PrimerosPasosSalida(Esquema):
    completos: bool
    pasos: list[PrimerPasoSalida]

    @classmethod
    def desde(cls, pasos: Sequence[Paso]) -> "PrimerosPasosSalida":
        return cls(completos=completos(pasos), pasos=[PrimerPasoSalida.desde(p) for p in pasos])
