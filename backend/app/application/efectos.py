"""Efectos externos que se ejecutan al final de un caso de uso.

La base de datos trabaja en una transacción que se revierte si algo falla; los servicios externos
(el proveedor de identidad) no. Por eso:

- Los cambios sobre cuentas que ya existen (habilitar, deshabilitar, cerrar sesiones) se acumulan
  y se ejecutan al final, cuando la base ya quedó como debe quedar.
- Las cuentas nuevas se crean de inmediato (se necesita su identificador para registrarlas) y se
  eliminan si el caso de uso falla después.
"""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

_log = logging.getLogger(__name__)

Efecto = Callable[[], Awaitable[None]]


class EfectosDiferidos:
    def __init__(self) -> None:
        self._al_confirmar: list[Efecto] = []
        self._al_revertir: list[Efecto] = []

    def al_confirmar(self, efecto: Efecto) -> None:
        """Efecto que se ejecuta cuando el caso de uso terminó bien."""
        self._al_confirmar.append(efecto)

    def al_revertir(self, efecto: Efecto) -> None:
        """Compensación que se ejecuta si el caso de uso falla."""
        self._al_revertir.append(efecto)

    async def confirmar(self) -> None:
        """Ejecuta los efectos pendientes. Si uno falla, las compensaciones siguen disponibles."""
        while self._al_confirmar:
            efecto = self._al_confirmar.pop(0)
            await efecto()
        self._al_revertir.clear()

    def marca(self) -> int:
        """Posición actual de las compensaciones (para revertir solo las posteriores)."""
        return len(self._al_revertir)

    async def revertir_desde(self, marca: int) -> None:
        """Ejecuta, de la última atrás, las compensaciones registradas después de ``marca`` (un
        punto de guardado que se revirtió); las anteriores siguen pendientes."""
        while len(self._al_revertir) > marca:
            compensacion = self._al_revertir.pop()
            try:
                await compensacion()
            except Exception:
                _log.exception("No se pudo compensar un efecto externo")

    async def revertir(self) -> None:
        """Descarta los efectos pendientes y ejecuta las compensaciones, de la última atrás."""
        self._al_confirmar.clear()
        while self._al_revertir:
            compensacion = self._al_revertir.pop()
            try:
                await compensacion()
            except Exception:
                # La compensación no debe ocultar el error original del caso de uso.
                _log.exception("No se pudo compensar un efecto externo")


@asynccontextmanager
async def efectos_diferidos() -> AsyncIterator[EfectosDiferidos]:
    """Ejecuta los efectos al salir sin errores; si algo falla, compensa y propaga el error."""
    efectos = EfectosDiferidos()
    try:
        yield efectos
        await efectos.confirmar()
    except BaseException:
        await efectos.revertir()
        raise
