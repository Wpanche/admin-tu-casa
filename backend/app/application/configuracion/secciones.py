"""Contrato de las secciones del motor de configuración.

Cada sección sabe validar los parámetros que le pertenecen, mostrar su estado actual y
aplicar los cambios aprobados. El motor no conoce los detalles de ninguna sección: para
agregar una nueva basta con implementar ``ManejadorSeccion`` y registrarla (abierto/cerrado).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol
from uuid import UUID

from app.core.errores import DatosInvalidos
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import EtapaConjunto, SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo


@dataclass(frozen=True, slots=True)
class Parametro:
    """Valor vigente de un parámetro, para mostrar la configuración."""

    parametro: str
    etiqueta: str
    valor: object


@dataclass(frozen=True, slots=True)
class ContextoCambio:
    conjunto: Conjunto
    usuario_id: UUID

    @property
    def en_operacion(self) -> bool:
        return self.conjunto.etapa == EtapaConjunto.EN_OPERACION


class ManejadorSeccion(Protocol):
    @property
    def seccion(self) -> SeccionConfiguracion: ...

    @property
    def prefijo(self) -> str:
        """Prefijo de los parámetros de la sección, por ejemplo ``general.``."""
        ...

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        """Valida las propuestas y devuelve los cambios reales (omite los que no cambian nada)."""
        ...

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None: ...

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]: ...


def invalido(parametro: str, mensaje: str) -> DatosInvalidos:
    return DatosInvalidos("PARAMETRO_INVALIDO", f"{parametro}: {mensaje}")


def texto(parametro: str, valor: object, *, obligatorio: bool, maximo: int = 200) -> str | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obligatorio:
            raise invalido(parametro, "es obligatorio")
        return None
    if not isinstance(valor, str):
        raise invalido(parametro, "debe ser texto")
    limpio = valor.strip()
    if len(limpio) > maximo:
        raise invalido(parametro, f"admite máximo {maximo} caracteres")
    return limpio


def booleano(parametro: str, valor: object) -> bool:
    if not isinstance(valor, bool):
        raise invalido(parametro, "debe ser verdadero o falso")
    return valor


_CUATRO_DECIMALES = Decimal("0.0001")
_MAXIMO_COEFICIENTE = Decimal(100)


def coeficiente(parametro: str, valor: object) -> Decimal:
    """Coeficiente de copropiedad en porcentaje, mayor que 0 y hasta 100, con 4 decimales."""
    if isinstance(valor, bool) or not isinstance(valor, str | int | float):
        raise invalido(parametro, "debe ser un número")
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except InvalidOperation as error:
        raise invalido(parametro, "debe ser un número") from error
    if not numero.is_finite() or numero <= 0 or numero > _MAXIMO_COEFICIENTE:
        raise invalido(parametro, "debe ser mayor que 0 y máximo 100")
    if numero != numero.quantize(_CUATRO_DECIMALES):
        raise invalido(parametro, "admite máximo 4 decimales")
    return numero.quantize(_CUATRO_DECIMALES)


def uuid_de(parametro: str, valor: str) -> UUID:
    try:
        return UUID(valor)
    except ValueError as error:
        raise invalido(parametro, "identificador inválido") from error
