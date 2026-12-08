"""Primeros pasos: lo que falta para que la plataforma o un conjunto queden listos.

Cada paso se calcula a partir de los datos reales; no se guarda ningún avance aparte.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class PasoPlataforma(StrEnum):
    POLITICA_PUBLICADA = "POLITICA_PUBLICADA"
    POLITICA_ACEPTADA = "POLITICA_ACEPTADA"
    TARIFA_BASE = "TARIFA_BASE"
    DATOS_FACTURACION = "DATOS_FACTURACION"
    TASA_REFERENCIA = "TASA_REFERENCIA"
    PRIMER_CONJUNTO = "PRIMER_CONJUNTO"
    ADMINISTRADORES = "ADMINISTRADORES"


class PasoConjunto(StrEnum):
    UNIDADES = "UNIDADES"
    COEFICIENTES = "COEFICIENTES"
    PROPIETARIOS = "PROPIETARIOS"
    ADMINISTRADOR = "ADMINISTRADOR"
    CONSEJO = "CONSEJO"
    REVISOR_FISCAL = "REVISOR_FISCAL"
    RECAUDO = "RECAUDO"
    OPERACION = "OPERACION"


class EstadoPaso(StrEnum):
    HECHO = "HECHO"
    EN_CURSO = "EN_CURSO"
    PENDIENTE = "PENDIENTE"


class ResponsablePaso(StrEnum):
    """Quién puede completar el paso: tuCasa (SUPER_ADMIN) o el administrador del conjunto."""

    TUCASA = "TUCASA"
    ADMINISTRADOR = "ADMINISTRADOR"


@dataclass(frozen=True, slots=True)
class Paso:
    clave: str
    estado: EstadoPaso
    obligatorio: bool
    responsable: ResponsablePaso
    # Avance parcial cuando el paso cubre varios elementos (p. ej., unidades con propietario).
    hechos: int | None = None
    total: int | None = None


def paso(
    clave: str,
    hecho: bool,
    responsable: ResponsablePaso,
    *,
    obligatorio: bool = True,
    en_curso: bool = False,
    hechos: int | None = None,
    total: int | None = None,
) -> Paso:
    if hecho:
        estado = EstadoPaso.HECHO
    elif en_curso:
        estado = EstadoPaso.EN_CURSO
    else:
        estado = EstadoPaso.PENDIENTE
    return Paso(clave, estado, obligatorio, responsable, hechos, total)


def completos(pasos: Sequence[Paso]) -> bool:
    """Todos los pasos obligatorios están hechos."""
    return all(p.estado == EstadoPaso.HECHO for p in pasos if p.obligatorio)
