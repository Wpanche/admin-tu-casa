"""Plazos de retención de datos.

Los valores viven en la base (migración 0036), con los valores por defecto de la política de
tuCasa: el conjunto ajusta los suyos en la sección «Retención de datos» de su configuración y
el SUPER_ADMIN los de la plataforma. Las tareas periódicas leen el valor vigente en cada
corrida.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

# Rango admitido de cualquier plazo, en días (el mismo CHECK de la base, migración 0036).
MIN_DIAS_RETENCION = 1
MAX_DIAS_RETENCION = 3650


@dataclass(frozen=True, slots=True)
class RetencionConjunto:
    """Plazos que decide cada conjunto."""

    conjunto_id: UUID
    # Días que un emprendimiento rechazado o retirado conserva sus canales de contacto y sus
    # fotos; después se borran y quedan el nombre, la categoría, el estado y el motivo.
    dias_emprendimientos_cerrados: int


@dataclass(frozen=True, slots=True)
class RetencionPlataforma:
    """Plazos que fija tuCasa para todos los conjuntos."""

    # Eventos cerrados con las apps de domicilios y marcas de pedidos cancelados.
    dias_eventos_domicilios: int
    # Asunto y cuerpo de los correos ya despachados (se conservan estado, destinatario, tipo y
    # fechas como evidencia del envío).
    dias_cuerpo_correos: int
    # Avisos push cerrados.
    dias_avisos_push: int
    # ``None`` mientras rijan los valores por defecto de la migración.
    actualizado_por_id: UUID | None = None
    actualizado_en: datetime | None = None
