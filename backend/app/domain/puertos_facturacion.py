"""Puerto del proveedor tecnológico de facturación electrónica (README, 6.22)."""

from collections.abc import Sequence
from typing import Protocol

from app.domain.facturacion_electronica import (
    CuentaFacturacion,
    RangoNumeracion,
    RespuestaProveedor,
)


class ProveedorFacturacion(Protocol):
    """Emite facturas y notas crédito ante la DIAN a nombre del conjunto.

    Las operaciones de emisión no lanzan errores por fallas del proveedor: devuelven la
    respuesta (o el error de red) para que el dominio decida si se reintenta.
    """

    async def emitir_factura(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor: ...

    async def emitir_nota_credito(
        self, cuenta: CuentaFacturacion, cuerpo: dict[str, object]
    ) -> RespuestaProveedor: ...

    async def eliminar_factura(self, cuenta: CuentaFacturacion, referencia: str) -> None:
        """Borra del proveedor una factura no validada (rechazada o bloqueada)."""
        ...

    async def eliminar_nota_credito(self, cuenta: CuentaFacturacion, referencia: str) -> None: ...

    async def rangos(self, cuenta: CuentaFacturacion, documento: str) -> Sequence[RangoNumeracion]:
        """Rangos de numeración del facturador para un tipo de documento ("21" factura,
        "22" nota crédito). Lanza ``DatosInvalidos`` si las credenciales no sirven y
        ``ServicioNoDisponible`` si no hay comunicación."""
        ...
