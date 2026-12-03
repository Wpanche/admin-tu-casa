"""Escritores de la exportación contable para cada software (CSV, Siigo, World Office, Helisa)."""

from app.domain.enums import FormatoContable
from app.domain.puertos_transparencia import EscritorContable
from app.infrastructure.contabilidad.csv_generico import EscritorCsv
from app.infrastructure.contabilidad.helisa import EscritorHelisa
from app.infrastructure.contabilidad.siigo import EscritorSiigo
from app.infrastructure.contabilidad.world_office import EscritorWorldOffice


def escritores() -> dict[FormatoContable, EscritorContable]:
    todos: tuple[EscritorContable, ...] = (
        EscritorCsv(),
        EscritorSiigo(),
        EscritorWorldOffice(),
        EscritorHelisa(),
    )
    return {e.formato: e for e in todos}
