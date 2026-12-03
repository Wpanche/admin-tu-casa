"""Sección GENERAL: datos de identificación del conjunto."""

import re
from collections.abc import Callable, Mapping, Sequence

from email_validator import EmailNotValidError, validate_email

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    invalido,
    texto,
)
from app.core.errores import Conflicto
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo

_NIT = re.compile(r"^[0-9]{6,12}(-[0-9])?$")
_TELEFONO = re.compile(r"^\+?[0-9 ]{7,20}$")


def _nit(parametro: str, valor: object) -> str | None:
    limpio = texto(parametro, valor, obligatorio=True)
    if limpio is None or not _NIT.match(limpio):
        raise invalido(
            parametro, "NIT inválido (solo números, con dígito de verificación opcional)"
        )
    return limpio


def _telefono(parametro: str, valor: object) -> str | None:
    limpio = texto(parametro, valor, obligatorio=False)
    if limpio is not None and not _TELEFONO.match(limpio):
        raise invalido(parametro, "teléfono inválido")
    return limpio


def _email(parametro: str, valor: object) -> str | None:
    limpio = texto(parametro, valor, obligatorio=False)
    if limpio is None:
        return None
    try:
        return validate_email(limpio, check_deliverability=False).normalized
    except EmailNotValidError as error:
        raise invalido(parametro, "correo inválido") from error


def _obligatorio(parametro: str, valor: object) -> str | None:
    return texto(parametro, valor, obligatorio=True)


# campo → (etiqueta, validador, lector del valor vigente)
_CAMPOS: dict[
    str, tuple[str, Callable[[str, object], str | None], Callable[[Conjunto], str | None]]
] = {
    "nombre": ("Nombre del conjunto", _obligatorio, lambda c: c.nombre),
    "nit": ("NIT", _nit, lambda c: c.nit),
    "direccion": ("Dirección", _obligatorio, lambda c: c.direccion),
    "ciudad": ("Ciudad", _obligatorio, lambda c: c.ciudad),
    "telefono": ("Teléfono", _telefono, lambda c: c.telefono),
    "email_administracion": (
        "Correo de la administración",
        _email,
        lambda c: c.email_administracion,
    ),
}


class SeccionGeneral:
    seccion = SeccionConfiguracion.GENERAL
    prefijo = "general."

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(self.prefijo)
            if campo not in _CAMPOS:
                raise invalido(parametro, "parámetro desconocido")
            etiqueta, validar, leer = _CAMPOS[campo]
            nuevo = validar(parametro, valor)
            anterior = leer(contexto.conjunto)
            if nuevo == anterior:
                continue
            if campo == "nit" and nuevo is not None:
                otro = await uow.conjuntos.por_nit(nuevo)
                if otro is not None and otro.id != contexto.conjunto.id:
                    raise Conflicto("NIT_EXISTENTE", "Ya existe un conjunto con ese NIT")
            cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        actual = await uow.conjuntos.por_id(contexto.conjunto.id)
        if actual is None or not cambios:
            return
        valores: dict[str, str | None] = {
            campo: leer(actual) for campo, (_, _, leer) in _CAMPOS.items()
        }
        for cambio in cambios:
            nuevo = cambio.nuevo
            valores[cambio.parametro.removeprefix(self.prefijo)] = (
                str(nuevo) if nuevo is not None else None
            )
        await uow.conjuntos.actualizar_general(
            actual.id,
            nombre=str(valores["nombre"]),
            nit=str(valores["nit"]),
            direccion=str(valores["direccion"]),
            ciudad=str(valores["ciudad"]),
            telefono=valores["telefono"],
            email_administracion=valores["email_administracion"],
        )

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        return [
            Parametro(f"{self.prefijo}{campo}", etiqueta, leer(conjunto))
            for campo, (etiqueta, _, leer) in _CAMPOS.items()
        ]
