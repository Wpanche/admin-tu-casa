"""Sección CONVIVENCIA: plazos del proceso y conductas sancionables del reglamento.

Parámetros:
    convivencia.dias_descargos          días hábiles para presentar descargos
    convivencia.dias_recurso            días hábiles para interponer el recurso
    convivencia.conducta.<id>           {nombre, articulo, organoDecisor, valorMulta, activa,
                                         diasRestriccion}
    convivencia.conducta.nueva.<clave>  los mismos campos (la conducta nace activa)

La multa de una conducta no puede superar dos veces la cuota de administración mensual de la
unidad (Art. 59 Ley 675); como ese tope depende de la unidad, se valida al decidir el proceso.
``diasRestriccion`` (0 a 365) son los días en que la unidad sancionada no puede reservar zonas
comunes no esenciales (Art. 59 num. 3); 0 significa que la conducta no acarrea restricción.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    objeto,
    opcion,
    texto,
    uuid_de,
)
from app.domain.comunidad import Conducta, ConfiguracionConvivencia, DatosConducta
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import OrganoDecisor, SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo

_PREFIJO = "convivencia."
_CONDUCTA = "convivencia.conducta."
_CONDUCTA_NUEVA = "convivencia.conducta.nueva."
_CLAVE = re.compile(r"^[a-z0-9-]{1,40}$")
_CAMPOS_CONDUCTA = frozenset(
    {"nombre", "articulo", "organoDecisor", "valorMulta", "activa", "diasRestriccion"}
)
_PLAZOS = {
    "dias_descargos": "Días hábiles para presentar descargos",
    "dias_recurso": "Días hábiles para interponer el recurso",
}


def conducta_json(datos: DatosConducta) -> dict[str, object]:
    return {
        "nombre": datos.nombre,
        "articulo": datos.articulo,
        "organoDecisor": datos.organo_decisor.value,
        "valorMulta": datos.valor_multa,
        "activa": datos.activa,
        "diasRestriccion": datos.dias_restriccion,
    }


def conducta_de(parametro: str, valor: object) -> DatosConducta:
    campos = objeto(parametro, valor, _CAMPOS_CONDUCTA)
    return DatosConducta(
        nombre=texto(f"{parametro}.nombre", campos.get("nombre"), obligatorio=True, maximo=200)
        or "",
        articulo=texto(f"{parametro}.articulo", campos.get("articulo"), obligatorio=True, maximo=80)
        or "",
        organo_decisor=opcion(
            f"{parametro}.organoDecisor", campos.get("organoDecisor"), OrganoDecisor
        ),
        valor_multa=entero(f"{parametro}.valorMulta", campos.get("valorMulta"), 0),
        activa=booleano(f"{parametro}.activa", campos.get("activa", True)),
        dias_restriccion=entero(
            f"{parametro}.diasRestriccion", campos.get("diasRestriccion", 0), 0, 365
        ),
    )


def _plazo(configuracion: ConfiguracionConvivencia, campo: str) -> int:
    return configuracion.dias_descargos if campo == "dias_descargos" else configuracion.dias_recurso


class SeccionConvivencia:
    seccion = SeccionConfiguracion.CONVIVENCIA
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actual = await uow.convivencia.configuracion(conjunto_id)
        conductas = {c.id: c for c in await uow.convivencia.conductas(conjunto_id)}
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if parametro.startswith(_CONDUCTA):
                cambio = self._cambio_conducta(parametro, valor, conductas)
            else:
                campo = parametro.removeprefix(_PREFIJO)
                if campo not in _PLAZOS:
                    raise invalido(parametro, "parámetro desconocido")
                nuevo = entero(parametro, valor, 1, 30)
                anterior = _plazo(actual, campo)
                cambio = (
                    Cambio(self.seccion, parametro, _PLAZOS[campo], anterior, nuevo)
                    if nuevo != anterior
                    else None
                )
            if cambio is not None:
                cambios.append(cambio)
        _validar_nombres(conductas.values(), cambios)
        return cambios

    def _cambio_conducta(
        self, parametro: str, valor: object, conductas: Mapping[UUID, Conducta]
    ) -> Cambio | None:
        if parametro.startswith(_CONDUCTA_NUEVA):
            if not _CLAVE.match(parametro.removeprefix(_CONDUCTA_NUEVA)):
                raise invalido(parametro, "clave inválida (minúsculas, números y guiones)")
            datos = conducta_de(parametro, valor)
            if not datos.activa:
                raise invalido(parametro, "una conducta nueva debe estar activa")
            return Cambio(
                self.seccion,
                parametro,
                f"Nueva conducta: {datos.nombre}",
                None,
                conducta_json(datos),
            )
        conducta = conductas.get(uuid_de(parametro, parametro.removeprefix(_CONDUCTA)))
        if conducta is None:
            raise invalido(parametro, "la conducta no existe")
        datos = conducta_de(parametro, valor)
        if datos == conducta.datos:
            return None
        return Cambio(
            self.seccion,
            parametro,
            f"Conducta: {conducta.datos.nombre}",
            conducta_json(conducta.datos),
            conducta_json(datos),
        )

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        configuracion = await uow.convivencia.configuracion(conjunto_id)
        plazos = False
        for cambio in cambios:
            parametro = cambio.parametro
            if parametro.startswith(_CONDUCTA_NUEVA):
                await uow.convivencia.crear_conducta(
                    conjunto_id, conducta_de(parametro, cambio.nuevo)
                )
            elif parametro.startswith(_CONDUCTA):
                await uow.convivencia.actualizar_conducta(
                    conjunto_id,
                    UUID(parametro.removeprefix(_CONDUCTA)),
                    conducta_de(parametro, cambio.nuevo),
                )
            else:
                plazos = True
                dias = int(str(cambio.nuevo))
                configuracion = (
                    replace(configuracion, dias_descargos=dias)
                    if parametro.endswith("dias_descargos")
                    else replace(configuracion, dias_recurso=dias)
                )
        if plazos:
            await uow.convivencia.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.convivencia.configuracion(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _plazo(actual, campo))
            for campo, etiqueta in _PLAZOS.items()
        ]
        parametros.extend(
            Parametro(f"{_CONDUCTA}{c.id}", f"Conducta: {c.datos.nombre}", conducta_json(c.datos))
            for c in await uow.convivencia.conductas(conjunto.id)
        )
        return parametros


def _validar_nombres(conductas: Iterable[Conducta], cambios: Sequence[Cambio]) -> None:
    actuales = {f"{_CONDUCTA}{c.id}": c.datos for c in conductas}
    for cambio in cambios:
        if cambio.parametro.startswith(_CONDUCTA):
            actuales[cambio.parametro] = conducta_de(cambio.parametro, cambio.nuevo)
    nombres: set[str] = set()
    for parametro, datos in actuales.items():
        if not datos.activa:
            continue
        clave = datos.nombre.casefold()
        if clave in nombres:
            raise invalido(parametro, f"ya existe una conducta activa llamada {datos.nombre}")
        nombres.add(clave)
