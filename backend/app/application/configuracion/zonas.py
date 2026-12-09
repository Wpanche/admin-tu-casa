"""Sección ZONAS_COMUNES: zonas reservables y sus reglas de uso.

Parámetros:
    zonas.horas_vencimiento_pendiente   horas (1 a 720) que una reserva puede esperar el pago o
                                        la aprobación antes de vencerse (por defecto 48)
    zonas.max_reservas_activas          reservas activas (1 a 50) que una unidad puede tener en
                                        una misma zona (por defecto 2)
    zonas.horas_pago_externo            horas (1 a 168) que tiene un externo para pagar una
                                        reserva aprobada de una zona o una celda (por defecto 24)
    zonas.tramos_devolucion             política de devolución al cancelar una reserva pagada:
                                        [{horasMinimas, porcentaje}] (por defecto, un tramo
                                        desde 0 horas con el 100 %, la devolución completa)
    zonas.zona.<id>             {nombre, descripcion, capacidad, valorAlquiler,
                                 requiereAprobacion, bloquearSiEnMora, horarioApertura,
                                 horarioCierre, maxHoras, anticipacionDias, activa,
                                 esencial, alquilerExternos, valorExternos}
    zonas.zona.nueva.<clave>    los mismos campos (la zona nace activa)

Una zona con valor de alquiler o que requiere aprobación deja las reservas pendientes hasta
que la administración las confirma. Bloquear por mora es opcional por zona (Art. 30 Ley 675
no permite restringir servicios esenciales: las zonas comunes de recreo no lo son). Una zona
marcada como esencial no se bloquea por mora ni se restringe por una sanción de convivencia.
Con ``alquilerExternos`` la zona se ofrece en la página pública a quien no vive en el conjunto,
por ``valorExternos`` la franja (0: sin cobro); una zona esencial no se alquila a externos.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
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
from app.domain.comunidad import (
    MAX_HORAS_TRAMO,
    ConfiguracionZonas,
    DatosZona,
    TramoDevolucion,
    ZonaComun,
    errores_tramos,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import SeccionConfiguracion
from app.domain.puertos import UnidadDeTrabajo

_PREFIJO = "zonas."
_ZONA = "zonas.zona."
_ZONA_NUEVA = "zonas.zona.nueva."
_TRAMOS = "zonas.tramos_devolucion"
_ETIQUETA_TRAMOS = "Devolución al cancelar una reserva pagada"
_CAMPOS_TRAMO = frozenset({"horasMinimas", "porcentaje"})
_CLAVE = re.compile(r"^[a-z0-9-]{1,40}$")
_HORA = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
# Reglas generales: etiqueta y rango de cada una.
_REGLAS: dict[str, tuple[str, int, int]] = {
    "horas_vencimiento_pendiente": ("Horas para confirmar una reserva pendiente", 1, 720),
    "max_reservas_activas": ("Reservas activas por unidad en una misma zona", 1, 50),
    "horas_pago_externo": ("Horas para que un externo pague una reserva aprobada", 1, 168),
}


def _regla(configuracion: ConfiguracionZonas, campo: str) -> int:
    valor: int = getattr(configuracion, campo)
    return valor


def _con_regla(configuracion: ConfiguracionZonas, campo: str, valor: int) -> ConfiguracionZonas:
    if campo == "horas_vencimiento_pendiente":
        return replace(configuracion, horas_vencimiento_pendiente=valor)
    if campo == "max_reservas_activas":
        return replace(configuracion, max_reservas_activas=valor)
    return replace(configuracion, horas_pago_externo=valor)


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
        "alquilerExternos",
        "valorExternos",
    }
)


def _hora(parametro: str, valor: object) -> time:
    if not isinstance(valor, str) or not _HORA.match(valor):
        raise invalido(parametro, "debe ser una hora HH:MM")
    return time.fromisoformat(valor)


def tramos_json(tramos: Sequence[TramoDevolucion]) -> list[dict[str, object]]:
    return [{"horasMinimas": t.horas_minimas, "porcentaje": t.porcentaje} for t in sorted(tramos)]


def tramos_de(parametro: str, valor: object) -> tuple[TramoDevolucion, ...]:
    """Lista de tramos ordenada por horas mínimas; sin horas repetidas, porcentajes de 0 a 100
    y con un tramo desde 0 horas."""
    if not isinstance(valor, list):
        raise invalido(parametro, "debe ser una lista de tramos")
    tramos = []
    for indice, crudo in enumerate(valor):
        campos = objeto(f"{parametro}[{indice}]", crudo, _CAMPOS_TRAMO)
        tramos.append(
            TramoDevolucion(
                horas_minimas=entero(
                    f"{parametro}[{indice}].horasMinimas",
                    campos.get("horasMinimas"),
                    0,
                    MAX_HORAS_TRAMO,
                ),
                porcentaje=entero(
                    f"{parametro}[{indice}].porcentaje", campos.get("porcentaje"), 0, 100
                ),
            )
        )
    errores = errores_tramos(tramos)
    if errores:
        raise invalido(parametro, "; ".join(errores))
    return tuple(sorted(tramos))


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
        "alquilerExternos": datos.externos,
        "valorExternos": datos.valor_externos,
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
    externos = booleano(f"{parametro}.alquilerExternos", campos.get("alquilerExternos", False))
    if esencial and externos:
        raise invalido(
            f"{parametro}.alquilerExternos", "una zona esencial no se alquila a externos"
        )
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
        externos=externos,
        valor_externos=entero(f"{parametro}.valorExternos", campos.get("valorExternos", 0), 0),
    )


class SeccionZonasComunes:
    seccion = SeccionConfiguracion.ZONAS_COMUNES
    prefijo = _PREFIJO

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        zonas = {z.id: z for z in await uow.zonas.listar(contexto.conjunto.id, False)}
        actual = await uow.zonas.configuracion(contexto.conjunto.id)
        cambios: list[Cambio] = []
        for parametro, valor in propuestas.items():
            campo = parametro.removeprefix(_PREFIJO)
            if campo in _REGLAS:
                etiqueta, minimo, maximo = _REGLAS[campo]
                nuevo = entero(parametro, valor, minimo, maximo)
                anterior = _regla(actual, campo)
                cambio = (
                    Cambio(self.seccion, parametro, etiqueta, anterior, nuevo)
                    if nuevo != anterior
                    else None
                )
            elif parametro == _TRAMOS:
                tramos = tramos_de(parametro, valor)
                cambio = (
                    Cambio(
                        self.seccion,
                        parametro,
                        _ETIQUETA_TRAMOS,
                        tramos_json(actual.tramos_devolucion),
                        tramos_json(tramos),
                    )
                    if tramos != tuple(sorted(actual.tramos_devolucion))
                    else None
                )
            elif parametro.startswith(_ZONA):
                cambio = self._cambio(parametro, valor, zonas)
            else:
                raise invalido(parametro, "parámetro desconocido")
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
        configuracion = await uow.zonas.configuracion(conjunto_id)
        reglas = False
        for cambio in cambios:
            campo = cambio.parametro.removeprefix(_PREFIJO)
            if cambio.parametro == _TRAMOS:
                reglas = True
                configuracion = replace(
                    configuracion, tramos_devolucion=tramos_de(cambio.parametro, cambio.nuevo)
                )
                continue
            if campo in _REGLAS:
                reglas = True
                configuracion = _con_regla(configuracion, campo, int(str(cambio.nuevo)))
                continue
            datos = zona_de(cambio.parametro, cambio.nuevo)
            if cambio.parametro.startswith(_ZONA_NUEVA):
                await uow.zonas.crear(conjunto_id, datos)
            else:
                await uow.zonas.actualizar(
                    conjunto_id, UUID(cambio.parametro.removeprefix(_ZONA)), datos
                )
        if reglas:
            await uow.zonas.guardar_configuracion(configuracion)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.zonas.configuracion(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, _regla(actual, campo))
            for campo, (etiqueta, _, _) in _REGLAS.items()
        ]
        parametros.append(
            Parametro(_TRAMOS, _ETIQUETA_TRAMOS, tramos_json(actual.tramos_devolucion))
        )
        parametros.extend(
            Parametro(f"{_ZONA}{z.id}", f"Zona: {z.nombre}", zona_json(z.datos))
            for z in await uow.zonas.listar(conjunto.id, False)
        )
        return parametros


def _validar_nombres(zonas: Iterable[ZonaComun], cambios: Sequence[Cambio]) -> None:
    actuales = {f"{_ZONA}{z.id}": z.datos for z in zonas}
    for cambio in cambios:
        if cambio.parametro.startswith(_ZONA):
            actuales[cambio.parametro] = zona_de(cambio.parametro, cambio.nuevo)
    nombres: set[str] = set()
    for parametro, datos in actuales.items():
        if not datos.activa:
            continue
        clave = datos.nombre.casefold()
        if clave in nombres:
            raise invalido(parametro, f"ya existe una zona activa llamada {datos.nombre}")
        nombres.add(clave)
