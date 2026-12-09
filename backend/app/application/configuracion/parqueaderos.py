"""Sección PARQUEADEROS: modalidad, reglas, celdas y cobro a visitantes.

Parámetros:
    parqueaderos.<regla>                  modalidad, horas máximas, préstamo, cobro…
    parqueaderos.tarifa.<TIPO_VEHICULO>   {activa, minutosGratis, valorHora, topeDiario}
    parqueaderos.celda.<id>               {codigo, zona, tipoVehiculo, categoria,
                                           unidadPrivadaId, activo, reservableExternos}
    parqueaderos.celda.nueva.<CODIGO>     {zona, tipoVehiculo, categoria, unidadPrivadaId,
                                           reservableExternos}
    parqueaderos.valor_dia_externo        valor por día de una celda de visitantes reservada
                                          por un externo (0: sin cobro)
    parqueaderos.max_dias_externo         días seguidos (1 a 30) que un externo puede reservar
    parqueaderos.cupo_sorteo_<tipo>       vehículos de ese tipo (0 a 10) que una unidad inscribe
                                          al sorteo: carro, moto y bicicleta
    parqueaderos.excluir_morosos_sorteo   las unidades con saldo vencido no entran al sorteo

Las celdas nuevas se crean con un parámetro por celda, así la importación por Excel es
una propuesta más que el consejo revisa antes de aplicarse.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime
from uuid import UUID

from app.application.configuracion.coeficientes import etiqueta_unidad
from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    entero,
    invalido,
    objeto,
    opcion,
    opciones,
    texto,
    uuid_de,
)
from app.core.errores import Conflicto
from app.core.hojas import ColumnaPlantilla, libro_plantilla
from app.domain.entidades import Cambio, Conjunto, Unidad
from app.domain.enums import (
    CATEGORIAS_POR_MODALIDAD,
    CategoriaParqueadero,
    EstadoPrestamo,
    MetodoCobroParqueadero,
    ModalidadParqueadero,
    ModoInicioCobro,
    SeccionConfiguracion,
    TipoUnidad,
    TipoVehiculo,
    UnidadCobro,
)
from app.domain.parqueaderos import (
    MAX_HORAS_VISITANTE,
    ConfiguracionParqueaderos,
    DatosCelda,
    DatosTarifa,
)
from app.domain.puertos import Reloj, UnidadDeTrabajo

_PREFIJO = "parqueaderos."
_TARIFA = "parqueaderos.tarifa."
_CELDA = "parqueaderos.celda."
_CELDA_NUEVA = "parqueaderos.celda.nueva."
_CODIGO = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,19}$")
_MAX_MINUTOS_GRATIS = 1440

_Escritor = Callable[[ConfiguracionParqueaderos, object], ConfiguracionParqueaderos]
_CAMPOS: dict[
    str,
    tuple[
        str,
        Callable[[str, object], object],
        Callable[[ConfiguracionParqueaderos], object],
        _Escritor,
    ],
] = {
    "modalidad": (
        "Modalidad de parqueaderos",
        lambda p, v: opcion(p, v, ModalidadParqueadero).value,
        lambda c: c.modalidad.value,
        lambda c, v: replace(c, modalidad=ModalidadParqueadero(str(v))),
    ),
    "horas_max_visitante": (
        "Horas máximas de un visitante",
        lambda p, v: entero(p, v, 1, MAX_HORAS_VISITANTE),
        lambda c: c.horas_max_visitante,
        lambda c, v: replace(c, horas_max_visitante=int(str(v))),
    ),
    "permite_prestamo": (
        "Las celdas comunales vacías se pueden usar para visitantes",
        booleano,
        lambda c: c.permite_prestamo,
        lambda c, v: replace(c, permite_prestamo=bool(v)),
    ),
    "minutos_vigencia_aviso_llegada": (
        "Minutos de vigencia del aviso «voy llegando»",
        lambda p, v: entero(p, v, 5, 180),
        lambda c: c.minutos_vigencia_aviso_llegada,
        lambda c, v: replace(c, minutos_vigencia_aviso_llegada=int(str(v))),
    ),
    "cobro_activo": (
        "Se cobra el parqueadero a los visitantes",
        booleano,
        lambda c: c.cobro_activo,
        lambda c, v: replace(c, cobro_activo=bool(v)),
    ),
    "modo_inicio_cobro": (
        "Inicio del cobro",
        lambda p, v: opcion(p, v, ModoInicioCobro).value,
        lambda c: c.modo_inicio_cobro.value,
        lambda c, v: replace(c, modo_inicio_cobro=ModoInicioCobro(str(v))),
    ),
    "unidad_cobro": (
        "Unidad de cobro",
        lambda p, v: opcion(p, v, UnidadCobro).value,
        lambda c: c.unidad_cobro.value,
        lambda c, v: replace(c, unidad_cobro=UnidadCobro(str(v))),
    ),
    "minutos_fraccion": (
        "Minutos de cada fracción",
        lambda p, v: None if v is None else entero(p, v, 1, 60),
        lambda c: c.minutos_fraccion,
        lambda c, v: replace(c, minutos_fraccion=None if v is None else int(str(v))),
    ),
    "valor_dia_externo": (
        "Valor por día de una celda reservada por un externo",
        lambda p, v: entero(p, v, 0),
        lambda c: c.valor_dia_externo,
        lambda c, v: replace(c, valor_dia_externo=int(str(v))),
    ),
    "max_dias_externo": (
        "Días seguidos que un externo puede reservar una celda",
        lambda p, v: entero(p, v, 1, 30),
        lambda c: c.max_dias_externo,
        lambda c, v: replace(c, max_dias_externo=int(str(v))),
    ),
    "cupo_sorteo_carro": (
        "Carros por unidad en el sorteo",
        lambda p, v: entero(p, v, 0, 10),
        lambda c: c.cupo_sorteo_carro,
        lambda c, v: replace(c, cupo_sorteo_carro=int(str(v))),
    ),
    "cupo_sorteo_moto": (
        "Motos por unidad en el sorteo",
        lambda p, v: entero(p, v, 0, 10),
        lambda c: c.cupo_sorteo_moto,
        lambda c, v: replace(c, cupo_sorteo_moto=int(str(v))),
    ),
    "cupo_sorteo_bicicleta": (
        "Bicicletas por unidad en el sorteo",
        lambda p, v: entero(p, v, 0, 10),
        lambda c: c.cupo_sorteo_bicicleta,
        lambda c, v: replace(c, cupo_sorteo_bicicleta=int(str(v))),
    ),
    "excluir_morosos_sorteo": (
        "Las unidades con saldo vencido no entran al sorteo",
        booleano,
        lambda c: c.excluir_morosos_sorteo,
        lambda c, v: replace(c, excluir_morosos_sorteo=bool(v)),
    ),
    "metodos_permitidos": (
        "Métodos de pago del parqueadero",
        lambda p, v: [m.value for m in opciones(p, v, MetodoCobroParqueadero)],
        lambda c: [m.value for m in c.metodos_permitidos],
        lambda c, v: replace(
            c,
            metodos_permitidos=tuple(
                MetodoCobroParqueadero(str(m)) for m in (v if isinstance(v, list) else [])
            ),
        ),
    ),
}

_CAMPOS_TARIFA = frozenset({"activa", "minutosGratis", "valorHora", "topeDiario"})
_CAMPOS_CELDA = frozenset(
    {
        "codigo",
        "zona",
        "tipoVehiculo",
        "categoria",
        "unidadPrivadaId",
        "activo",
        "reservableExternos",
    }
)


# -- conversión entre parámetros JSON y entidades --------------------------------------


def _tarifa_json(datos: DatosTarifa | None) -> dict[str, object] | None:
    if datos is None:
        return None
    return {
        "activa": datos.activa,
        "minutosGratis": datos.minutos_gratis,
        "valorHora": datos.valor_hora,
        "topeDiario": datos.tope_diario,
    }


def _tarifa_de(parametro: str, valor: object) -> DatosTarifa:
    campos = objeto(parametro, valor, _CAMPOS_TARIFA)
    tope = campos.get("topeDiario")
    return DatosTarifa(
        activa=booleano(f"{parametro}.activa", campos.get("activa")),
        minutos_gratis=entero(
            f"{parametro}.minutosGratis", campos.get("minutosGratis"), 0, _MAX_MINUTOS_GRATIS
        ),
        valor_hora=entero(f"{parametro}.valorHora", campos.get("valorHora"), 0),
        tope_diario=None if tope is None else entero(f"{parametro}.topeDiario", tope, 1),
    )


def _celda_json(datos: DatosCelda) -> dict[str, object]:
    return {
        "codigo": datos.codigo,
        "zona": datos.zona,
        "tipoVehiculo": datos.tipo_vehiculo.value,
        "categoria": datos.categoria.value,
        "unidadPrivadaId": str(datos.unidad_privada_id) if datos.unidad_privada_id else None,
        "activo": datos.activo,
        "reservableExternos": datos.reservable_externos,
    }


def _codigo(parametro: str, valor: object) -> str:
    codigo = (texto(parametro, valor, obligatorio=True, maximo=20) or "").upper()
    if not _CODIGO.match(codigo):
        raise invalido(parametro, "el código admite letras, números y guiones (máximo 20)")
    return codigo


def _celda_de(parametro: str, valor: object, codigo: str | None) -> DatosCelda:
    """Datos de una celda; si ``codigo`` viene en el nombre del parámetro, se usa ese."""
    campos = objeto(parametro, valor, _CAMPOS_CELDA)
    privada = campos.get("unidadPrivadaId")
    activo = campos.get("activo", True)
    categoria = opcion(f"{parametro}.categoria", campos.get("categoria"), CategoriaParqueadero)
    externos = booleano(f"{parametro}.reservableExternos", campos.get("reservableExternos", False))
    if externos and categoria != CategoriaParqueadero.VISITANTE:
        raise invalido(
            f"{parametro}.reservableExternos", "solo una celda de visitantes se reserva a externos"
        )
    return DatosCelda(
        codigo=codigo or _codigo(f"{parametro}.codigo", campos.get("codigo")),
        zona=texto(f"{parametro}.zona", campos.get("zona"), obligatorio=True, maximo=60) or "",
        tipo_vehiculo=opcion(f"{parametro}.tipoVehiculo", campos.get("tipoVehiculo"), TipoVehiculo),
        categoria=categoria,
        unidad_privada_id=(
            None if privada in (None, "") else uuid_de(f"{parametro}.unidadPrivadaId", str(privada))
        ),
        activo=booleano(f"{parametro}.activo", activo),
        reservable_externos=externos,
    )


def _con_cambios(
    configuracion: ConfiguracionParqueaderos, cambios: Sequence[Cambio]
) -> ConfiguracionParqueaderos:
    for cambio in cambios:
        campo = cambio.parametro.removeprefix(_PREFIJO)
        if campo in _CAMPOS:
            configuracion = _CAMPOS[campo][3](configuracion, cambio.nuevo)
    return configuracion


class SeccionParqueaderos:
    seccion = SeccionConfiguracion.PARQUEADEROS
    prefijo = _PREFIJO

    def __init__(self, reloj: Reloj) -> None:
        self._reloj = reloj

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        conjunto_id = contexto.conjunto.id
        actual = await uow.configuracion_parqueaderos.obtener(conjunto_id)
        tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(
            conjunto_id, self._reloj.ahora()
        )
        celdas = {c.id: c for c in await uow.parqueaderos.listar(conjunto_id, solo_activos=False)}
        cambios: list[Cambio] = []
        finales: dict[str, tuple[UUID | None, DatosCelda]] = {
            str(c.id): (c.id, c.datos) for c in celdas.values()
        }
        tarifas_finales = {tipo: t.datos for tipo, t in tarifas.items()}

        for parametro, valor in propuestas.items():
            if parametro.startswith(_CELDA_NUEVA):
                codigo = _codigo(parametro, parametro.removeprefix(_CELDA_NUEVA))
                datos = _celda_de(parametro, valor, codigo)
                if not datos.activo:
                    raise invalido(parametro, "una celda nueva debe estar activa")
                finales[f"nueva:{codigo}"] = (None, datos)
                cambios.append(
                    Cambio(
                        self.seccion,
                        f"{_CELDA_NUEVA}{codigo}",
                        f"Nueva celda {codigo}",
                        None,
                        _celda_json(datos),
                    )
                )
            elif parametro.startswith(_CELDA):
                celda_id = uuid_de(parametro, parametro.removeprefix(_CELDA))
                celda = celdas.get(celda_id)
                if celda is None:
                    raise invalido(parametro, "la celda no existe")
                datos = _celda_de(parametro, valor, None)
                if datos == celda.datos:
                    continue
                if not datos.activo and celda.datos.activo:
                    await self._exigir_desocupada(uow, conjunto_id, celda_id, parametro)
                finales[str(celda_id)] = (celda_id, datos)
                cambios.append(
                    Cambio(
                        self.seccion,
                        parametro,
                        f"Celda {celda.codigo}",
                        _celda_json(celda.datos),
                        _celda_json(datos),
                    )
                )
            elif parametro.startswith(_TARIFA):
                tipo = opcion(parametro, parametro.removeprefix(_TARIFA), TipoVehiculo)
                datos_tarifa = _tarifa_de(parametro, valor)
                anterior = tarifas_finales.get(tipo)
                if anterior == datos_tarifa:
                    continue
                tarifas_finales[tipo] = datos_tarifa
                cambios.append(
                    Cambio(
                        self.seccion,
                        f"{_TARIFA}{tipo.value}",
                        f"Tarifa de visitantes ({tipo.value.lower()})",
                        _tarifa_json(anterior),
                        _tarifa_json(datos_tarifa),
                    )
                )
            else:
                campo = parametro.removeprefix(_PREFIJO)
                if campo not in _CAMPOS:
                    raise invalido(parametro, "parámetro desconocido")
                etiqueta, validar, leer, _ = _CAMPOS[campo]
                nuevo = validar(parametro, valor)
                anterior_valor = leer(actual)
                if nuevo != anterior_valor:
                    cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior_valor, nuevo))

        final = _con_cambios(actual, cambios)
        _validar_reglas(final, tarifas_finales)
        await _validar_celdas(uow, conjunto_id, final.modalidad, list(finales.values()))
        return cambios

    @staticmethod
    async def _exigir_desocupada(
        uow: UnidadDeTrabajo, conjunto_id: UUID, celda_id: UUID, parametro: str
    ) -> None:
        if await uow.ocupaciones.abierta_de_celda(conjunto_id, celda_id) is not None:
            raise Conflicto(
                "CELDA_OCUPADA", f"{parametro}: la celda está ocupada; libérala antes de retirarla"
            )

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        conjunto_id = contexto.conjunto.id
        ahora = self._reloj.ahora()
        configuracion = await uow.configuracion_parqueaderos.obtener(conjunto_id)
        await uow.configuracion_parqueaderos.guardar(_con_cambios(configuracion, cambios))
        for cambio in cambios:
            parametro = cambio.parametro
            if parametro.startswith(_CELDA_NUEVA):
                codigo = parametro.removeprefix(_CELDA_NUEVA)
                if await uow.parqueaderos.por_codigo(conjunto_id, codigo) is not None:
                    raise Conflicto("CODIGO_REPETIDO", f"Ya existe la celda {codigo}")
                await uow.parqueaderos.crear(
                    conjunto_id, _celda_de(parametro, cambio.nuevo, codigo)
                )
            elif parametro.startswith(_CELDA):
                celda_id = UUID(parametro.removeprefix(_CELDA))
                datos = _celda_de(parametro, cambio.nuevo, None)
                if not datos.activo:
                    await self._retirar(uow, conjunto_id, celda_id, parametro, ahora)
                await uow.parqueaderos.actualizar(conjunto_id, celda_id, datos)
            elif parametro.startswith(_TARIFA):
                await uow.configuracion_parqueaderos.registrar_tarifa(
                    conjunto_id,
                    TipoVehiculo(parametro.removeprefix(_TARIFA)),
                    _tarifa_de(parametro, cambio.nuevo),
                    ahora,
                    contexto.usuario_id,
                )
        final = await uow.configuracion_parqueaderos.obtener(conjunto_id)
        tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(conjunto_id, ahora)
        _validar_reglas(final, {t: v.datos for t, v in tarifas.items()})
        celdas = await uow.parqueaderos.listar(conjunto_id, solo_activos=False)
        await _validar_celdas(uow, conjunto_id, final.modalidad, [(c.id, c.datos) for c in celdas])

    async def _retirar(
        self,
        uow: UnidadDeTrabajo,
        conjunto_id: UUID,
        celda_id: UUID,
        parametro: str,
        cuando: datetime,
    ) -> None:
        """Al retirar una celda se cierran su asignación y su préstamo vigentes."""
        await self._exigir_desocupada(uow, conjunto_id, celda_id, parametro)
        asignacion = await uow.parqueaderos.asignacion_vigente(conjunto_id, celda_id)
        if asignacion is not None:
            await uow.parqueaderos.terminar_asignacion(conjunto_id, asignacion.id, cuando)
        prestamo = await uow.ocupaciones.prestamo_activo(conjunto_id, celda_id)
        if prestamo is not None:
            await uow.ocupaciones.terminar_prestamo(
                conjunto_id, prestamo.id, EstadoPrestamo.CANCELADA, cuando
            )

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.configuracion_parqueaderos.obtener(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, _, leer, _) in _CAMPOS.items()
        ]
        tarifas = await uow.configuracion_parqueaderos.tarifas_vigentes(
            conjunto.id, self._reloj.ahora()
        )
        parametros.extend(
            Parametro(
                f"{_TARIFA}{tipo.value}",
                f"Tarifa de visitantes ({tipo.value.lower()})",
                _tarifa_json(tarifas[tipo].datos if tipo in tarifas else None),
            )
            for tipo in TipoVehiculo
        )
        parametros.extend(
            Parametro(f"{_CELDA}{celda.id}", f"Celda {celda.codigo}", _celda_json(celda.datos))
            for celda in await uow.parqueaderos.listar(conjunto.id, solo_activos=False)
        )
        return parametros


def _validar_reglas(
    configuracion: ConfiguracionParqueaderos, tarifas: Mapping[TipoVehiculo, DatosTarifa]
) -> None:
    if configuracion.unidad_cobro == UnidadCobro.FRACCION_MINUTOS and (
        configuracion.minutos_fraccion is None
    ):
        raise invalido(f"{_PREFIJO}minutos_fraccion", "indica los minutos de cada fracción")
    if configuracion.cobro_activo:
        if not configuracion.habilitado:
            raise invalido(f"{_PREFIJO}cobro_activo", "el conjunto no tiene parqueaderos")
        if not configuracion.metodos_permitidos:
            raise invalido(f"{_PREFIJO}metodos_permitidos", "elige al menos un método de pago")
        if not any(t.activa for t in tarifas.values()):
            raise invalido(f"{_PREFIJO}cobro_activo", "define la tarifa de al menos un vehículo")


async def _validar_celdas(
    uow: UnidadDeTrabajo,
    conjunto_id: UUID,
    modalidad: ModalidadParqueadero,
    celdas: Sequence[tuple[UUID | None, DatosCelda]],
) -> None:
    permitidas = CATEGORIAS_POR_MODALIDAD[modalidad]
    codigos: set[str] = set()
    privadas: set[UUID] = set()
    for _, datos in celdas:
        if datos.codigo in codigos:
            raise Conflicto("CODIGO_REPETIDO", f"El código {datos.codigo} está repetido")
        codigos.add(datos.codigo)
        if not datos.activo:
            continue
        if datos.categoria not in permitidas:
            raise invalido(
                f"{_CELDA}{datos.codigo}",
                f"la modalidad {modalidad.value} no admite celdas {datos.categoria.value}",
            )
        if datos.unidad_privada_id is None:
            continue
        if datos.categoria != CategoriaParqueadero.PRIVADO:
            raise invalido(
                f"{_CELDA}{datos.codigo}", "solo una celda PRIVADO puede ser una unidad privada"
            )
        if datos.unidad_privada_id in privadas:
            raise invalido(
                f"{_CELDA}{datos.codigo}", "la unidad privada ya corresponde a otra celda"
            )
        privadas.add(datos.unidad_privada_id)
        unidad = await uow.unidades.por_id(conjunto_id, datos.unidad_privada_id)
        if unidad is None or not unidad.activa or unidad.tipo != TipoUnidad.PARQUEADERO:
            raise invalido(
                f"{_CELDA}{datos.codigo}",
                "la unidad privada debe ser una unidad PARQUEADERO activa",
            )


def plantilla_celdas(modalidad: ModalidadParqueadero, unidades: Sequence[Unidad]) -> bytes:
    """Plantilla de Excel para cargar celdas: listas con los tipos de vehículo, las categorías
    que admite la modalidad y las unidades tipo parqueadero activas del conjunto."""
    categorias = tuple(
        c.value for c in CategoriaParqueadero if c in CATEGORIAS_POR_MODALIDAD[modalidad]
    )
    parqueaderos = tuple(
        sorted(
            etiqueta_unidad(u.torre_bloque, u.numero)
            for u in unidades
            if u.activa and u.tipo == TipoUnidad.PARQUEADERO
        )
    )
    columnas = (
        ColumnaPlantilla(
            "codigo", "Código de la celda: letras, números y guiones (máximo 20), p. ej. S1-012."
        ),
        ColumnaPlantilla("zona", "Zona o nivel donde está la celda, p. ej. Sótano 1.", ancho=20),
        ColumnaPlantilla(
            "tipo_vehiculo", "Elige de la lista.", opciones=tuple(t.value for t in TipoVehiculo)
        ),
        ColumnaPlantilla(
            "categoria",
            "Elige de la lista; solo aparecen las que admite la modalidad del conjunto.",
            opciones=categorias,
            ancho=22,
        ),
        ColumnaPlantilla(
            "unidad_privada",
            "Opcional, solo para celdas PRIVADO: la unidad tipo parqueadero a la que corresponde.",
            opciones=parqueaderos,
            ancho=18,
        ),
    )
    instrucciones = (
        "Llena una fila por celda en la hoja «Datos»; no cambies el encabezado.",
        "Guarda el archivo como Excel (.xlsx) y súbelo en Configuración → Parqueaderos. "
        "Las celdas se agregan al borrador y se envían en una sola solicitud.",
    )
    return libro_plantilla(columnas, instrucciones)
