"""Contrato de las secciones del motor de configuración.

Cada sección sabe validar los parámetros que le pertenecen, mostrar su estado actual y
aplicar los cambios aprobados. El motor no conoce los detalles de ninguna sección: para
agregar una nueva basta con implementar ``ManejadorSeccion`` y registrarla (abierto/cerrado).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.application.efectos import EfectosDiferidos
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
    # Efectos externos (cuentas de usuario) que se ejecutan solo si el cambio queda aplicado.
    efectos: EfectosDiferidos = field(default_factory=EfectosDiferidos)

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


@runtime_checkable
class ValidadorEstadoFinal(Protocol):
    """Sección con reglas globales que deben cumplirse después de aplicar sus cambios.

    El motor la invoca dentro de la transacción, con los cambios ya aplicados: si la regla no se
    cumple (por ejemplo, porque otra solicitud aprobada antes cambió el estado), la solicitud no
    se aplica.
    """

    async def validar_estado_final(self, uow: UnidadDeTrabajo, contexto: ContextoCambio) -> None:
        """Lanza ``DatosInvalidos`` o ``Conflicto`` si el estado resultante no es válido."""
        ...


# Llaves de los valores de una solicitud que nunca se copian a la auditoría.
_LLAVES_SECRETAS = frozenset({"referencia"})
_PALABRAS_SECRETAS = ("secret", "contrasena", "password", "privad", "token")
OCULTO = "[oculto]"


def _es_secreta(llave: str) -> bool:
    minuscula = llave.lower()
    return llave in _LLAVES_SECRETAS or any(p in minuscula for p in _PALABRAS_SECRETAS)


def enmascarar(valor: object) -> object:
    """Copia del valor sin secretos ni referencias a secretos, para la auditoría."""
    if isinstance(valor, Mapping):
        return {str(k): OCULTO if _es_secreta(str(k)) else enmascarar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [enmascarar(v) for v in valor]
    return valor


def cambios_para_auditoria(cambios: Sequence[Cambio]) -> list[dict[str, object]]:
    """Antes y después de cada parámetro, con los secretos enmascarados."""
    return [
        {
            "parametro": c.parametro,
            "anterior": OCULTO
            if _es_secreta(c.parametro) and c.anterior is not None
            else enmascarar(c.anterior),
            "nuevo": OCULTO
            if _es_secreta(c.parametro) and c.nuevo is not None
            else enmascarar(c.nuevo),
        }
        for c in cambios
    ]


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


def entero(parametro: str, valor: object, minimo: int, maximo: int | None = None) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise invalido(parametro, "debe ser un número entero")
    if valor < minimo or (maximo is not None and valor > maximo):
        rango = f"entre {minimo} y {maximo}" if maximo is not None else f"mínimo {minimo}"
        raise invalido(parametro, f"debe estar {rango}")
    return valor


def opcion[E: StrEnum](parametro: str, valor: object, tipo: type[E]) -> E:
    try:
        return tipo(str(valor))
    except ValueError as error:
        opciones = ", ".join(tipo)
        raise invalido(parametro, f"debe ser uno de: {opciones}") from error


def opciones[E: StrEnum](parametro: str, valor: object, tipo: type[E]) -> list[E]:
    """Lista sin repetidos, en el orden de la enumeración."""
    if not isinstance(valor, list):
        raise invalido(parametro, "debe ser una lista")
    elegidas = {opcion(parametro, v, tipo) for v in valor}
    return [e for e in tipo if e in elegidas]


def objeto(parametro: str, valor: object, campos: frozenset[str]) -> dict[str, object]:
    if not isinstance(valor, dict) or not all(isinstance(k, str) for k in valor):
        raise invalido(parametro, "debe ser un objeto")
    sobrantes = set(valor) - campos
    if sobrantes:
        raise invalido(parametro, f"campos desconocidos: {', '.join(sorted(sobrantes))}")
    return {str(k): v for k, v in valor.items()}
