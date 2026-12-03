"""Sección RECAUDO: canales de recaudo, cuenta Wompi y llave Bre-B (sección 6.12).

Todo cambio pasa por la aprobación del consejo. Los secretos de Wompi (llave privada,
secreto de eventos y secreto de integridad) se escriben en Secrets Manager al proponer
el cambio, cada propuesta en un secreto nuevo; la solicitud solo guarda su referencia y
los últimos caracteres de la llave. Al aprobarse, la configuración apunta al secreto
nuevo; mientras tanto sigue vigente el anterior.
"""

import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from email_validator import EmailNotValidError, validate_email

from app.application.configuracion.secciones import (
    ContextoCambio,
    Parametro,
    booleano,
    invalido,
    objeto,
    opcion,
    opciones,
    texto,
)
from app.domain.entidades import Cambio, Conjunto
from app.domain.enums import CanalCuotas, ModoWompi, SeccionConfiguracion, TipoLlaveBreB
from app.domain.parqueaderos import ConfiguracionRecaudo
from app.domain.puertos import AlmacenSecretos, Reloj, UnidadDeTrabajo

_PREFIJO = "recaudo."
_SECRETOS = "recaudo.wompi_secretos"
_CAMPOS_SECRETOS = frozenset({"llavePrivada", "secretoEventos", "secretoIntegridad"})
_NIT = re.compile(r"^[0-9]{6,12}(-[0-9])?$")
_CELULAR = re.compile(r"^3[0-9]{9}$")
_ALFANUMERICA = re.compile(r"^@?[A-Za-z0-9._-]{3,40}$")
_VALOR_WOMPI = re.compile(r"^[A-Za-z0-9_]{10,200}$")

# Prefijos de las llaves y secretos de Wompi según el modo.
_PREFIJOS_WOMPI: dict[ModoWompi, dict[str, str]] = {
    ModoWompi.PRUEBAS: {
        "llavePublica": "pub_test_",
        "llavePrivada": "prv_test_",
        "secretoEventos": "test_events_",
        "secretoIntegridad": "test_integrity_",
    },
    ModoWompi.PRODUCCION: {
        "llavePublica": "pub_prod_",
        "llavePrivada": "prv_prod_",
        "secretoEventos": "prod_events_",
        "secretoIntegridad": "prod_integrity_",
    },
}


def _modo_de(valor: str, campo: str) -> ModoWompi | None:
    for modo, prefijos in _PREFIJOS_WOMPI.items():
        if valor.startswith(prefijos[campo]):
            return modo
    return None


def _llave_publica(parametro: str, valor: object) -> str | None:
    llave = texto(parametro, valor, obligatorio=False)
    if llave is None:
        return None
    if not _VALOR_WOMPI.match(llave) or _modo_de(llave, "llavePublica") is None:
        raise invalido(parametro, "debe ser una llave pública de Wompi (pub_test_… o pub_prod_…)")
    return llave


def _pista(llave_privada: str) -> str:
    """Prefijo y últimos 4 caracteres, para reconocer la llave sin revelarla."""
    modo = _modo_de(llave_privada, "llavePrivada")
    prefijo = _PREFIJOS_WOMPI[modo]["llavePrivada"] if modo else ""
    return f"{prefijo}…{llave_privada[-4:]}"


def _nit(parametro: str, valor: object) -> str | None:
    nit = texto(parametro, valor, obligatorio=False, maximo=15)
    if nit is not None and not _NIT.match(nit):
        raise invalido(parametro, "NIT inválido")
    return nit


_Escritor = Callable[[ConfiguracionRecaudo, object], ConfiguracionRecaudo]
_CAMPOS: dict[
    str,
    tuple[
        str,
        Callable[[str, object], object],
        Callable[[ConfiguracionRecaudo], object],
        _Escritor,
    ],
] = {
    "canales_cuotas": (
        "Canales de pago de cuotas",
        lambda p, v: [c.value for c in opciones(p, v, CanalCuotas)],
        lambda c: [x.value for x in c.canales_cuotas],
        lambda c, v: replace(
            c, canales_cuotas=tuple(CanalCuotas(str(x)) for x in (v if isinstance(v, list) else []))
        ),
    ),
    "wompi_activo": (
        "Wompi habilitado",
        booleano,
        lambda c: c.wompi_activo,
        lambda c, v: replace(c, wompi_activo=bool(v)),
    ),
    "wompi_modo": (
        "Modo de Wompi",
        lambda p, v: opcion(p, v, ModoWompi).value,
        lambda c: c.wompi_modo.value,
        lambda c, v: replace(c, wompi_modo=ModoWompi(str(v))),
    ),
    "wompi_llave_publica": (
        "Llave pública de Wompi",
        _llave_publica,
        lambda c: c.wompi_llave_publica,
        lambda c, v: replace(c, wompi_llave_publica=None if v is None else str(v)),
    ),
    "breb_activo": (
        "Llave Bre-B habilitada",
        booleano,
        lambda c: c.breb_activo,
        lambda c, v: replace(c, breb_activo=bool(v)),
    ),
    "breb_tipo_llave": (
        "Tipo de llave Bre-B",
        lambda p, v: None if v is None else opcion(p, v, TipoLlaveBreB).value,
        lambda c: c.breb_tipo_llave.value if c.breb_tipo_llave else None,
        lambda c, v: replace(c, breb_tipo_llave=None if v is None else TipoLlaveBreB(str(v))),
    ),
    "breb_llave": (
        "Llave Bre-B",
        lambda p, v: texto(p, v, obligatorio=False, maximo=100),
        lambda c: c.breb_llave,
        lambda c, v: replace(c, breb_llave=None if v is None else str(v)),
    ),
    "breb_banco": (
        "Banco de la llave Bre-B",
        lambda p, v: texto(p, v, obligatorio=False, maximo=80),
        lambda c: c.breb_banco,
        lambda c, v: replace(c, breb_banco=None if v is None else str(v)),
    ),
    "breb_titular": (
        "Titular de la llave Bre-B",
        lambda p, v: texto(p, v, obligatorio=False, maximo=120),
        lambda c: c.breb_titular,
        lambda c, v: replace(c, breb_titular=None if v is None else str(v)),
    ),
    "breb_nit_titular": (
        "NIT del titular de la llave Bre-B",
        _nit,
        lambda c: c.breb_nit_titular,
        lambda c, v: replace(c, breb_nit_titular=None if v is None else str(v)),
    ),
}


def _con_cambios(
    configuracion: ConfiguracionRecaudo, cambios: Sequence[Cambio]
) -> ConfiguracionRecaudo:
    for cambio in cambios:
        if cambio.parametro == _SECRETOS:
            nuevo = cambio.nuevo if isinstance(cambio.nuevo, dict) else {}
            configuracion = replace(
                configuracion,
                wompi_secreto_ref=str(nuevo["referencia"]),
                wompi_secreto_pista=str(nuevo["pista"]),
            )
            continue
        campo = cambio.parametro.removeprefix(_PREFIJO)
        configuracion = _CAMPOS[campo][3](configuracion, cambio.nuevo)
    return configuracion


def _validar_llave_breb(llave: str, tipo: TipoLlaveBreB) -> bool:
    if tipo == TipoLlaveBreB.CELULAR:
        return bool(_CELULAR.match(llave))
    if tipo == TipoLlaveBreB.NIT:
        return bool(_NIT.match(llave))
    if tipo == TipoLlaveBreB.CORREO:
        try:
            validate_email(llave, check_deliverability=False)
        except EmailNotValidError:
            return False
        return True
    return bool(_ALFANUMERICA.match(llave))


def _validar(configuracion: ConfiguracionRecaudo) -> None:
    modo = configuracion.wompi_modo
    publica = configuracion.wompi_llave_publica
    if publica is not None and _modo_de(publica, "llavePublica") != modo:
        raise invalido(f"{_PREFIJO}wompi_llave_publica", f"no corresponde al modo {modo.value}")
    pista = configuracion.wompi_secreto_pista
    if pista is not None and _modo_de(pista, "llavePrivada") != modo:
        raise invalido(_SECRETOS, f"los secretos no corresponden al modo {modo.value}")
    if configuracion.wompi_activo and (publica is None or configuracion.wompi_secreto_ref is None):
        raise invalido(
            f"{_PREFIJO}wompi_activo", "registra la llave pública y los secretos de Wompi"
        )
    if CanalCuotas.WOMPI in configuracion.canales_cuotas and not configuracion.wompi_activo:
        raise invalido(f"{_PREFIJO}canales_cuotas", "Wompi no está habilitado")
    if configuracion.breb_activo:
        faltantes = [
            nombre
            for nombre, valor in (
                ("breb_llave", configuracion.breb_llave),
                ("breb_tipo_llave", configuracion.breb_tipo_llave),
                ("breb_banco", configuracion.breb_banco),
                ("breb_titular", configuracion.breb_titular),
            )
            if valor is None
        ]
        if faltantes:
            raise invalido(f"{_PREFIJO}{faltantes[0]}", "es obligatorio con la llave Bre-B activa")
    if CanalCuotas.LLAVE_BRE_B in configuracion.canales_cuotas and not configuracion.breb_activo:
        raise invalido(f"{_PREFIJO}canales_cuotas", "la llave Bre-B no está habilitada")
    llave, tipo = configuracion.breb_llave, configuracion.breb_tipo_llave
    if llave is not None and tipo is not None and not _validar_llave_breb(llave, tipo):
        raise invalido(f"{_PREFIJO}breb_llave", f"no es una llave {tipo.value} válida")


class SeccionRecaudo:
    seccion = SeccionConfiguracion.RECAUDO
    prefijo = _PREFIJO

    def __init__(self, secretos: AlmacenSecretos, reloj: Reloj) -> None:
        self._secretos = secretos
        self._reloj = reloj

    @staticmethod
    def _leer_secretos(valor: object) -> dict[str, str]:
        campos = objeto(_SECRETOS, valor, _CAMPOS_SECRETOS)
        valores: dict[str, str] = {}
        modos: set[ModoWompi] = set()
        for campo in sorted(_CAMPOS_SECRETOS):
            dato = texto(f"{_SECRETOS}.{campo}", campos.get(campo), obligatorio=True)
            if dato is None or not _VALOR_WOMPI.match(dato):
                raise invalido(f"{_SECRETOS}.{campo}", "formato inválido")
            modo = _modo_de(dato, campo)
            if modo is None:
                raise invalido(f"{_SECRETOS}.{campo}", "no es un valor de Wompi reconocible")
            modos.add(modo)
            valores[campo] = dato
        if len(modos) != 1:
            raise invalido(_SECRETOS, "todos los secretos deben ser del mismo modo")
        return valores

    async def preparar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, propuestas: Mapping[str, object]
    ) -> list[Cambio]:
        actual = await uow.configuracion_recaudo.obtener(contexto.conjunto.id)
        cambios: list[Cambio] = []
        # Los secretos se guardan al final, solo si todo lo demás es válido.
        secretos_propuestos: object | None = None
        for parametro, valor in propuestas.items():
            if parametro == _SECRETOS:
                secretos_propuestos = valor
                continue
            campo = parametro.removeprefix(_PREFIJO)
            if campo not in _CAMPOS:
                raise invalido(parametro, "parámetro desconocido")
            etiqueta, validar, leer, _ = _CAMPOS[campo]
            nuevo = validar(parametro, valor)
            anterior = leer(actual)
            if nuevo != anterior:
                cambios.append(Cambio(self.seccion, parametro, etiqueta, anterior, nuevo))
        if secretos_propuestos is None:
            _validar(_con_cambios(actual, cambios))
            return cambios
        valores = self._leer_secretos(secretos_propuestos)
        pista = _pista(valores["llavePrivada"])
        # Se valida todo antes de escribir el secreto, para no dejarlo huérfano por un error.
        _validar(
            replace(
                _con_cambios(actual, cambios),
                wompi_secreto_ref="(por guardar)",
                wompi_secreto_pista=pista,
            )
        )
        nombre = f"wompi/{contexto.conjunto.id}/{secrets.token_hex(8)}"
        referencia = await self._secretos.guardar(nombre, valores)
        cambios.append(
            Cambio(
                self.seccion,
                _SECRETOS,
                "Llave privada y secretos de Wompi",
                {"pista": actual.wompi_secreto_pista} if actual.wompi_secreto_pista else None,
                {"referencia": referencia, "pista": pista},
            )
        )
        return cambios

    async def aplicar(
        self, uow: UnidadDeTrabajo, contexto: ContextoCambio, cambios: Sequence[Cambio]
    ) -> None:
        actual = await uow.configuracion_recaudo.obtener(contexto.conjunto.id)
        nueva = replace(_con_cambios(actual, cambios), aprobada_en=self._reloj.ahora())
        _validar(nueva)
        await uow.configuracion_recaudo.guardar(nueva)

    async def instantanea(self, uow: UnidadDeTrabajo, conjunto: Conjunto) -> list[Parametro]:
        actual = await uow.configuracion_recaudo.obtener(conjunto.id)
        parametros = [
            Parametro(f"{_PREFIJO}{campo}", etiqueta, leer(actual))
            for campo, (etiqueta, _, leer, _) in _CAMPOS.items()
        ]
        # Los secretos nunca se muestran: solo la pista de la llave registrada.
        parametros.append(
            Parametro(
                _SECRETOS,
                "Llave privada y secretos de Wompi",
                {"pista": actual.wompi_secreto_pista} if actual.wompi_secreto_pista else None,
            )
        )
        return parametros
