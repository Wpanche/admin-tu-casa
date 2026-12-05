"""Sección ZONAS_COMUNES: zonas reservables y sus reglas de uso.

Parámetros:
    zonas.zona.<id>             {nombre, descripcion, capacidad, valorAlquiler,
                                 requiereAprobacion, bloquearSiEnMora, horarioApertura,
                                 horarioCierre, maxHoras, anticipacionDias, activa,
                                 esencial}
    zonas.zona.nueva.<clave>    los mismos campos (la zona nace activa)

Una zona con valor de alquiler o que requiere aprobación deja las reservas pendientes hasta
que la administración las confirma. Bloquear por mora es opcional por zona (Art. 30 Ley 675
no permite restringir servicios esenciales: las zonas comunes de recreo no lo son). Una zona
marcada como esencial no se bloquea por mora ni se restringe por una sanción de convivencia.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import time
from uuid import UUID

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    objeto,
    texto,
    uuid_de,
)
from app.domain.comunidad import DatosZona, ZonaComun
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo

_PREFIJO = "zonas."
_ZONA = "zonas.zona."
_ZONA_NUEVA = "zonas.zona.nueva."
_CLAVE = re.compile(r"^[a-z0-9-]{1,40}$")
_HORA = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
_CAMPOS = frozenset(
    {
        "nombre",
        "descripcion",
        "capacidad",
        "valorAlquiler",
        "requiereAprobacion",
        "bloquearSiEnMora",
        "horarioApertura",
        "horarioCierre",
        "maxHoras",
        "anticipacionDias",
        "activa",
        "esencial",
    }
)


def _hora(parametro: str, valor: object) -> time:
    if not isinstance(valor, str) or not _HORA.match(valor):
        raise invalido(parametro, "debe ser una hora HH:MM")
    return time.fromisoformat(valor)


def zona_json(datos: DatosZona) -> dict[str, object]:
    return {
        "nombre": datos.nombre,
        "descripcion": datos.descripcion,
        "capacidad": datos.capacidad,
        "valorAlquiler": datos.valor_alquiler,
        "requiereAprobacion": datos.requiere_aprobacion,
        "bloquearSiEnMora": datos.bloquear_si_en_mora,
        "horarioApertura": datos.horario_apertura.strftime("%H:%M"),
        "horarioCierre": datos.horario_cierre.strftime("%H:%M"),
        "maxHoras": datos.max_horas,
        "anticipacionDias": datos.anticipacion_dias,
        "activa": datos.activa,
        "esencial": datos.esencial,
    }


def zona_de(parametro: str, valor: object) -> DatosZona:
    campos = objeto(parametro, valor, _CAMPOS)
    apertura = _hora(f"{parametro}.horarioApertura", campos.get("horarioApertura"))
    cierre = _hora(f"{parametro}.horarioCierre", campos.get("horarioCierre"))
    if cierre <= apertura:
        raise invalido(f"{parametro}.horarioCierre", "debe ser posterior a la hora de apertura")
    max_horas = entero(f"{parametro}.maxHoras", campos.get("maxHoras"), 1, 24)
    jornada = (cierre.hour * 60 + cierre.minute) - (apertura.hour * 60 + apertura.minute)
    if max_horas * 60 > jornada:
        raise invalido(f"{parametro}.maxHoras", "supera las horas en que la zona está abierta")
    esencial = booleano(f"{parametro}.esencial", campos.get("esencial", False))
    bloquear = booleano(f"{parametro}.bloquearSiEnMora", campos.get("bloquearSiEnMora"))
    if esencial and bloquear:
        raise invalido(f"{parametro}.bloquearSiEnMora", "una zona esencial no se bloquea por mora")
    return DatosZona(
        nombre=texto(f"{parametro}.nombre", campos.get("nombre"), obligatorio=True, maximo=100)
        or "",
        descripcion=texto(
            f"{parametro}.descripcion", campos.get("descripcion"), obligatorio=False, maximo=1000
        ),
        capacidad=entero(f"{parametro}.capacidad", campos.get("capacidad"), 1, 5000),
        valor_alquiler=entero(f"{parametro}.valorAlquiler", campos.get("valorAlquiler", 0), 0),
        requiere_aprobacion=booleano(
            f"{parametro}.requiereAprobacion", campos.get("requiereAprobacion")
        ),
        bloquear_si_en_mora=bloquear,
        horario_apertura=apertura,
        horario_cierre=cierre,
        max_horas=max_horas,
        anticipacion_dias=entero(
            f"{parametro}.anticipacionDias", campos.get("anticipacionDias"), 1, 365
        ),
        activa=booleano(f"{parametro}.activa", campos.get("activa", True)),
        esencial=esencial,
    )


class SeccionZonasComunes:
    seccion = SeccionConfiguracion.ZONAS_COMUNES
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        zonas = {z.id: z for z in await uow.zonas.listar(contexto.conjunto.id, False)}
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            if not parametro.startswith(_ZONA):
                raise invalido(parametro, "parámetro desconocido")
            cambio = self._cambio(parametro, valor, zonas)
            if cambio is not None:
                cambios.append(cambio)
        _validar_nombres(zonas.values(), cambios)
        return cambios

    def _cambio(
        self, parametro: str, valor: object, zonas: Mapping[UUID, ZonaComun]
    ) -> Cambio | None:
        if parametro.startswith(_ZONA_NUEVA):
            if not _CLAVE.match(parametro.removeprefix(_ZONA_NUEVA)):
                raise invalido(parametro, "clave inválida (minúsculas, números y guiones)")
            datos = zona_de(parametro, valor)
            if not datos.activa:
                raise invalido(parametro, "una zona nueva debe estar activa")
            return Cambio(
                self.seccion, parametro, f"Nueva zona: {datos.nombre}", None, zona_json(datos)
            )
        zona = zonas.get(uuid_de(parametro, parametro.removeprefix(_ZONA)))
        if zona is None:
            raise invalido(parametro, "la zona no existe")
        datos = zona_de(parametro, valor)
        if datos == zona.datos:
            return None
        return Cambio(
            self.seccion,
            parametro,
            f"Zona: {zona.nombre}",
            zona_json(zona.datos),
            zona_json(datos),
        )

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        for cambio in cambios:
            datos = zona_de(cambio.parametro, cambio.nuevo)
            if cambio.parametro.startswith(_ZONA_NUEVA):
                await uow.zonas.crear(conjunto_id, datos)
            else:
                await uow.zonas.actualizar(
                    conjunto_id, UUID(cambio.parametro.removeprefix(_ZONA)), datos
                )

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        return [
            Parametro(f"{_ZONA}{z.id}", f"Zona: {z.nombre}", zona_json(z.datos))
            for z in await uow.zonas.listar(conjunto.id, False)
        ]


def _validar_nombres(zonas: Iterable[ZonaComun], cambios: Sequence[Cambio]) -> None:
    actuales = {f"{_ZONA}{z.id}": z.datos for z in zonas}
    for cambio in cambios:
        actuales[cambio.parametro] = zona_de(cambio.parametro, cambio.nuevo)
    nombres: set[str] = set()
    for parametro, datos in actuales.items():
        if not datos.activa:
            continue
        clave = datos.nombre.casefold()
        if clave in nombres:
            raise invalido(parametro, f"ya existe una zona activa llamada {datos.nombre}")
        nombres.add(clave)
