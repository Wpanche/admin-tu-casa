"""Compromiso previo (commit-reveal) de los sorteos.

Antes de sortear se publica el hash de la semilla y de la lista de participantes::

    hash = SHA-256( semilla + "\\n" + lista canónica )   (UTF-8, hexadecimal en minúsculas)

La lista canónica tiene una entrada por línea, separadas por "\\n" y sin salto final, en el
orden exacto en que entran al algoritmo. La semilla es aleatoria y queda en secreto hasta el
sorteo; al sortear se usa esa misma semilla y se revela. Con la semilla y la lista publicadas
cualquiera recalcula el hash (comprueba que nada cambió después de publicarlo) y repite el
sorteo (comprueba el resultado). Nadie, tampoco la administración, puede escoger la semilla ni
cambiar la lista sin que el hash deje de coincidir.
"""

import hashlib
import hmac
from collections.abc import Iterable, Sequence
from uuid import UUID

ALGORITMO_COMPROMISO = "sha256(semilla + LF + lista canónica)"


def huella(semilla: str, lista_canonica: str) -> str:
    return hashlib.sha256(f"{semilla}\n{lista_canonica}".encode()).hexdigest()


def coincide(hash_publicado: str, semilla: str, lista_canonica: str) -> bool:
    return hmac.compare_digest(hash_publicado, huella(semilla, lista_canonica))


def unir(lineas: Iterable[str]) -> str:
    return "\n".join(lineas)


def lista_parqueaderos(participantes: Sequence[UUID], celdas: Sequence[UUID]) -> str:
    """Viviendas ordenadas por identificador y luego las celdas en el orden del algoritmo."""
    return unir(
        [f"vivienda:{u}" for u in sorted(participantes, key=str)] + [f"celda:{c}" for c in celdas]
    )
