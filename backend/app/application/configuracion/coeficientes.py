"""Sección COEFICIENTES: alta y baja de unidades y sus coeficientes de copropiedad.

Parámetros:
    unidad.<id>.coeficiente           número (porcentaje con 4 decimales)
    unidad.<id>.activa                verdadero o falso
    unidad.nueva.<torre>|<número>     {"tipo": ..., "coeficiente": ...}
"""

from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    coeficiente,
    invalido,
    texto,
    uuid_de,
)
from app.core.errores import Conflicto, DatosInvalidos
from app.domain.entidades import Cambio, Conjunto, NuevaUnidad, Unidad
from app.domain.enums import SeccionConfiguracion, TipoUnidad
from app.domain.puertos import UnidadDeTrabajo

CIEN = Decimal("100.0000")
_PREFIJO = "unidad."
_NUEVA = "unidad.nueva."


def etiqueta_unidad(torre: str, numero: str) -> str:
    return f"{torre} {numero}".strip()


def suma_coeficientes(unidades: Iterable[Unidad]) -> Decimal:
    return sum((u.coeficiente for u in unidades if u.activa), Decimal("0.0000"))


SEPARADOR_UBICACION = "|"


def validar_ubicacion(torre: str, numero: str) -> None:
    """La torre y el número no admiten «|»: separa la torre del número en los parámetros."""
    if SEPARADOR_UBICACION in torre or SEPARADOR_UBICACION in numero:
        raise DatosInvalidos(
            "UBICACION_INVALIDA", "La torre y el número de la unidad no admiten el carácter «|»"
        )


def parametro_nueva(torre: str, numero: str) -> str:
    validar_ubicacion(torre, numero)
    return f"{_NUEVA}{torre}{SEPARADOR_UBICACION}{numero}"


def _ubicacion(parametro: str) -> tuple[str, str]:
    torre, separador, numero = parametro.removeprefix(_NUEVA).partition(SEPARADOR_UBICACION)
    torre_limpia = texto(parametro, torre, obligatorio=False, maximo=40) or ""
    numero_limpio = texto(parametro, numero, obligatorio=True, maximo=40) if separador else None
    if numero_limpio is None:
        raise invalido(parametro, "use unidad.nueva.<torre>|<número>")
    if SEPARADOR_UBICACION in numero_limpio:
        raise invalido(parametro, "la torre y el número no admiten el carácter «|»")
    return torre_limpia, numero_limpio


def _datos_nueva(parametro: str, valor: object) -> tuple[TipoUnidad, Decimal]:
    if not isinstance(valor, dict):
        raise invalido(parametro, "debe indicar tipo y coeficiente")
    try:
        tipo = TipoUnidad(str(valor.get("tipo")))
    except ValueError as error:
        raise invalido(parametro, "tipo de unidad inválido") from error
    return tipo, coeficiente(parametro, valor.get("coeficiente"))


async def _exigir_sin_ocupantes(uow: UnidadDeTrabajo, unidad: Unidad) -> None:
    if await uow.membresias.buscar(
        unidad.conjunto_id, unidad_id=unidad.id, incluir_fuera_de_vigencia=True
    ):
        raise Conflicto(
            "UNIDAD_CON_OCUPANTES",
            f"La unidad {etiqueta_unidad(unidad.torre_bloque, unidad.numero)} tiene residentes "
            "activos; termínalos antes de darla de baja",
        )


class SeccionCoeficientes:
    seccion = SeccionConfiguracion.COEFICIENTES
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        unidades = {u.id: u for u in await uow.unidades.listar(contexto.conjunto.id)}
        ocupadas = {(u.torre_bloque, u.numero) for u in unidades.values()}
        # Proyección del estado final: (coeficiente, activa) por unidad.
        proyeccion = {u.id: (u.coeficiente, u.activa) for u in unidades.values()}
        nuevas: list[Decimal] = []
        cambios: list[Cambio] = []

        for parametro, valor in propuestas.items():
            if parametro.startswith(_NUEVA):
                torre, numero = _ubicacion(parametro)
                if (torre, numero) in ocupadas:
                    raise Conflicto(
                        "UNIDAD_EXISTENTE",
                        f"Ya existe la unidad {etiqueta_unidad(torre, numero)}",
                    )
                ocupadas.add((torre, numero))
                tipo, coef = _datos_nueva(parametro, valor)
                nuevas.append(coef)
                cambios.append(
                    Cambio(
                        self.seccion,
                        parametro_nueva(torre, numero),
                        f"Nueva unidad {etiqueta_unidad(torre, numero)}",
                        None,
                        {"tipo": str(tipo), "coeficiente": str(coef)},
                    )
                )
                continue

            identificador, _, campo = parametro.removeprefix(_PREFIJO).partition(".")
            unidad = unidades.get(uuid_de(parametro, identificador))
            if unidad is None:
                raise invalido(parametro, "la unidad no existe en este conjunto")
            nombre = etiqueta_unidad(unidad.torre_bloque, unidad.numero)
            coef_actual, activa_actual = proyeccion[unidad.id]
            if campo == "coeficiente":
                coef = coeficiente(parametro, valor)
                proyeccion[unidad.id] = (coef, activa_actual)
                if coef != unidad.coeficiente:
                    cambios.append(
                        Cambio(
                            self.seccion,
                            parametro,
                            f"Coeficiente de {nombre}",
                            str(unidad.coeficiente),
                            str(coef),
                        )
                    )
            elif campo == "activa":
                activa = booleano(parametro, valor)
                proyeccion[unidad.id] = (coef_actual, activa)
                if activa != unidad.activa:
                    if not activa:
                        await _exigir_sin_ocupantes(uow, unidad)
                    cambios.append(
                        Cambio(
                            self.seccion,
                            parametro,
                            f"{nombre} activa",
                            unidad.activa,
                            activa,
                        )
                    )
            else:
                raise invalido(parametro, "parámetro desconocido")

        if contexto.en_operacion and cambios:
            suma = sum((c for c, activa in proyeccion.values() if activa), Decimal(0)) + sum(
                nuevas, Decimal(0)
            )
            if suma != CIEN:
                raise DatosInvalidos(
                    "SUMA_COEFICIENTES",
                    "Los coeficientes de las unidades activas deben sumar 100; "
                    f"quedarían en {suma}",
                )
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        for cambio in cambios:
            if cambio.parametro.startswith(_NUEVA):
                torre, numero = _ubicacion(cambio.parametro)
                tipo, coef = _datos_nueva(cambio.parametro, cambio.nuevo)
                if await uow.unidades.por_ubicacion(conjunto_id, torre, numero) is not None:
                    raise Conflicto(
                        "UNIDAD_EXISTENTE",
                        f"Ya existe la unidad {etiqueta_unidad(torre, numero)}",
                    )
                await uow.unidades.crear(NuevaUnidad(conjunto_id, torre, numero, tipo, coef))
                continue
            identificador, _, campo = cambio.parametro.removeprefix(_PREFIJO).partition(".")
            unidad_id = UUID(identificador)
            if campo == "coeficiente":
                await uow.unidades.cambiar_coeficiente(
                    conjunto_id, unidad_id, coeficiente(cambio.parametro, cambio.nuevo)
                )
            else:
                activa = booleano(cambio.parametro, cambio.nuevo)
                unidad = await uow.unidades.por_id(conjunto_id, unidad_id)
                if unidad is not None and not activa:
                    await _exigir_sin_ocupantes(uow, unidad)
                await uow.unidades.cambiar_activa(conjunto_id, unidad_id, activa)

    async def validar_estado_final(self, uow: UnidadDeTrabajo, contexto: ContextoCambio) -> None:
        """En operación, los coeficientes de las unidades activas deben sumar 100."""
        if not contexto.en_operacion:
            return
        unidades = [u for u in await uow.unidades.listar(contexto.conjunto.id) if u.activa]
        suma = suma_coeficientes(unidades)
        if not unidades or suma != CIEN:
            raise DatosInvalidos(
                "SUMA_COEFICIENTES",
                f"Los coeficientes de las unidades activas deben sumar 100; quedarían en {suma}",
            )

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        parametros: list[Parametro] = []
        for u in await uow.unidades.listar(conjunto.id):
            nombre = etiqueta_unidad(u.torre_bloque, u.numero)
            parametros.append(
                Parametro(
                    f"{_PREFIJO}{u.id}.coeficiente", f"Coeficiente de {nombre}", str(u.coeficiente)
                )
            )
            parametros.append(Parametro(f"{_PREFIJO}{u.id}.activa", f"{nombre} activa", u.activa))
        return parametros
