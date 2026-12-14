"""Vitrina pública del conjunto (README, 6.28).

Es la página sin login que el conjunto publica en el dominio principal de tuCasa
(``/c/<direccion_web>``): ficha con descripción, servicios y fotos, contacto y vacantes de
empleo. Nada sale al público hasta que la administración la publica.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from app.core.errores import DatosInvalidos

MAX_FOTOS = 12
MAX_SERVICIOS = 30
MAX_LARGO_SERVICIO = 80
MIN_DESCRIPCION_PUBLICAR = 40
MAX_DESCRIPCION = 4000
MAX_DESCRIPCION_FOTO = 150
MAX_HORARIO = 7
MAX_LARGO_HORARIO = 80
MAX_SECTOR = 1500
MAX_DOCUMENTOS_PUBLICOS = 10
MAX_LEMA = 140
ANIO_CONSTRUCCION_MINIMO = 1900
# WhatsApp: indicativo del país y número, solo dígitos (como lo piden los enlaces wa.me).
LARGO_WHATSAPP = (8, 15)
# Un número colombiano sin indicativo tiene 10 cifras: celular (3xx) o fijo (60x).
_CIFRAS_NUMERO_CO = 10


def _numero_colombiano(digitos: str) -> bool:
    return len(digitos) == _CIFRAS_NUMERO_CO and digitos.startswith(("3", "60"))


LARGO_CARGO = (3, 120)
LARGO_DESCRIPCION_VACANTE = (10, MAX_DESCRIPCION)
LARGO_COMO_POSTULAR = (5, 500)
_DIRECCION_WEB = re.compile(r"^[a-z0-9]([a-z0-9-]{1,58}[a-z0-9])$")
# Las mismas reglas que los CHECK de la tabla vitrinas (migración 0038).
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_COLOR = re.compile(r"^#[0-9a-f]{6}$")
LARGO_TELEFONO = (7, 20)
# Teléfono de contacto: dígitos con espacios, guiones, puntos, paréntesis, un «+» inicial y,
# al final, una extensión («ext 12», «ext. 12» o «x12»).
_TELEFONO = re.compile(r"^\+?[0-9][0-9\s().-]*(?:\s*(?:ext\.?|x)\s*[0-9]{1,6})?$", re.IGNORECASE)
MIN_DIGITOS_TELEFONO = 7


class TipoContrato(StrEnum):
    TERMINO_INDEFINIDO = "TERMINO_INDEFINIDO"
    TERMINO_FIJO = "TERMINO_FIJO"
    OBRA_LABOR = "OBRA_LABOR"
    PRESTACION_SERVICIOS = "PRESTACION_SERVICIOS"
    MEDIO_TIEMPO = "MEDIO_TIEMPO"


@dataclass(frozen=True, slots=True)
class Vitrina:
    conjunto_id: UUID
    direccion_web: str
    publicada: bool
    descripcion: str
    servicios: tuple[str, ...]
    mostrar_direccion: bool
    correo_contacto: str | None
    telefono_contacto: str | None
    actualizada_en: datetime | None
    # Una línea por franja de atención de la administración.
    horario_atencion: tuple[str, ...] = ()
    # Cómo es el sector: transporte, comercio y lugares cercanos.
    sector: str = ""
    # Documentos del conjunto (reglamento, manual de convivencia) que se publican.
    documentos_publicos: tuple[UUID, ...] = ()
    # Color principal de la página («#1565c0»); None deja el verde de tuCasa.
    color_principal: str | None = None
    # Imagen de portada de la página (archivo del conjunto); None deja el fondo de color.
    banner_archivo_id: UUID | None = None
    # Frase corta bajo el nombre del conjunto en el encabezado de la página.
    lema: str | None = None
    # Foto de la galería elegida como portada; None deja la primera foto.
    foto_portada_id: UUID | None = None
    # WhatsApp de contacto: solo dígitos con indicativo («573001234567»).
    whatsapp_contacto: str | None = None
    anio_construccion: int | None = None
    # Si la página muestra cuántas viviendas tiene el conjunto.
    mostrar_total_unidades: bool = False
    # Si el portal interno del conjunto también usa el color de la página.
    usar_color_en_portal: bool = False


@dataclass(frozen=True, slots=True)
class FotoVitrina:
    id: UUID
    conjunto_id: UUID
    archivo_id: UUID
    descripcion: str
    orden: int
    tipo_contenido: str


@dataclass(frozen=True, slots=True)
class DatosVacante:
    cargo: str
    descripcion: str
    tipo_contrato: TipoContrato
    salario: int | None
    como_postular: str
    cierra: date


@dataclass(frozen=True, slots=True)
class Vacante:
    id: UUID
    conjunto_id: UUID
    datos: DatosVacante
    cerrada_en: datetime | None
    creada_en: datetime

    def abierta(self, hoy: date) -> bool:
        return self.cerrada_en is None and self.datos.cierra >= hoy


def sugerir_direccion_web(nombre: str) -> str:
    """Dirección web a partir del nombre del conjunto: sin tildes, en minúsculas y con guiones."""
    ascii_ = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    partes = re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:60].strip("-")
    return partes if _DIRECCION_WEB.match(partes) else f"conjunto-{partes}".strip("-")[:60]


def validar_direccion_web(valor: str) -> str:
    direccion = valor.strip().lower()
    if not _DIRECCION_WEB.match(direccion):
        raise DatosInvalidos(
            "DIRECCION_WEB_INVALIDA",
            "La dirección web lleva de 3 a 60 letras minúsculas sin tildes, números o guiones, "
            "y no empieza ni termina en guion",
        )
    return direccion


def limpiar_servicios(servicios: list[str]) -> tuple[str, ...]:
    vistos: dict[str, str] = {}
    for servicio in servicios:
        texto = " ".join(servicio.split())
        if not texto:
            continue
        if len(texto) > MAX_LARGO_SERVICIO:
            raise DatosInvalidos(
                "SERVICIO_MUY_LARGO", f"Cada servicio admite máximo {MAX_LARGO_SERVICIO} caracteres"
            )
        vistos.setdefault(texto.lower(), texto)
    if len(vistos) > MAX_SERVICIOS:
        raise DatosInvalidos("DEMASIADOS_SERVICIOS", f"Se admiten máximo {MAX_SERVICIOS} servicios")
    return tuple(vistos.values())


def limpiar_horario(lineas: list[str]) -> tuple[str, ...]:
    """Franjas de atención sin líneas vacías ni repetidas, en el orden en que se escribieron."""
    vistas: dict[str, str] = {}
    for linea in lineas:
        texto = " ".join(linea.split())
        if not texto:
            continue
        if len(texto) > MAX_LARGO_HORARIO:
            raise DatosInvalidos(
                "HORARIO_MUY_LARGO",
                f"Cada línea del horario admite máximo {MAX_LARGO_HORARIO} caracteres",
            )
        vistas.setdefault(texto.lower(), texto)
    if len(vistas) > MAX_HORARIO:
        raise DatosInvalidos("HORARIO_MUY_LARGO", f"El horario admite máximo {MAX_HORARIO} líneas")
    return tuple(vistas.values())


def limpiar_color(color: str | None) -> str | None:
    """Color en hexadecimal de seis cifras y en minúsculas; vacío deja el color de tuCasa."""
    texto = (color or "").strip().lower()
    if not texto:
        return None
    if not _COLOR.match(texto):
        raise DatosInvalidos("COLOR_INVALIDO", "El color debe escribirse como #1a2b3c")
    return texto


def limpiar_lema(lema: str | None) -> str | None:
    """Lema en una sola línea, sin espacios repetidos; vacío lo quita."""
    texto = " ".join((lema or "").split())
    if not texto:
        return None
    if len(texto) > MAX_LEMA:
        raise DatosInvalidos("LEMA_MUY_LARGO", f"El lema admite máximo {MAX_LEMA} caracteres")
    return texto


def limpiar_whatsapp(numero: str | None) -> str | None:
    """Número de WhatsApp en solo dígitos con indicativo. Acepta espacios, guiones, puntos,
    paréntesis y un «+» inicial; un celular colombiano de 10 cifras recibe el indicativo 57."""
    texto = (numero or "").strip()
    if not texto:
        return None
    sin_mas = texto[1:] if texto.startswith("+") else texto
    digitos = re.sub(r"[\s().-]", "", sin_mas)
    if not digitos.isascii() or not digitos.isdigit():
        raise DatosInvalidos(
            "WHATSAPP_INVALIDO", "El WhatsApp solo lleva números, con o sin el indicativo +57"
        )
    if _numero_colombiano(digitos):
        if texto.startswith("+"):
            # «+300…» o «+601…» olvidó el 57: el enlace de WhatsApp quedaría roto.
            raise DatosInvalidos(
                "WHATSAPP_INVALIDO", "Después del + va el indicativo del país: +57 300 123 4567"
            )
        digitos = f"57{digitos}"
    if not LARGO_WHATSAPP[0] <= len(digitos) <= LARGO_WHATSAPP[1]:
        raise DatosInvalidos(
            "WHATSAPP_INVALIDO",
            "Escribe el WhatsApp con su indicativo, por ejemplo +57 300 123 4567",
        )
    return digitos


def validar_anio_construccion(anio: int | None, hoy: date) -> int | None:
    if anio is not None and not ANIO_CONSTRUCCION_MINIMO <= anio <= hoy.year:
        raise DatosInvalidos(
            "ANIO_CONSTRUCCION_INVALIDO",
            f"El año de construcción va de {ANIO_CONSTRUCCION_MINIMO} a {hoy.year}",
        )
    return anio


def limpiar_telefono_contacto(telefono: str | None) -> str | None:
    """Teléfono de contacto tal como se mostrará, sin espacios repetidos; vacío lo quita.

    Solo admite números con sus separadores habituales y una extensión al final: un texto libre
    («llámenos ya») no sirve para marcar.
    """
    texto = " ".join((telefono or "").split())
    if not texto:
        return None
    if not LARGO_TELEFONO[0] <= len(texto) <= LARGO_TELEFONO[1]:
        raise DatosInvalidos(
            "TELEFONO_INVALIDO",
            f"El teléfono de contacto debe tener entre {LARGO_TELEFONO[0]} y "
            f"{LARGO_TELEFONO[1]} caracteres",
        )
    principal = re.split(r"(?i)ext|x", texto)[0]
    if (
        not texto.isascii()
        or not _TELEFONO.match(texto)
        or sum(c.isdigit() for c in principal) < MIN_DIGITOS_TELEFONO
    ):
        raise DatosInvalidos(
            "TELEFONO_INVALIDO",
            "El teléfono de contacto solo lleva números, por ejemplo 601 234 5678 o "
            "+57 300 123 4567 (puede terminar en «ext 12»)",
        )
    return texto


def validar_contacto(correo: str | None) -> None:
    """El correo de contacto, si viene, debe poder usarse."""
    if correo is not None and not _CORREO.match(correo):
        raise DatosInvalidos("CORREO_INVALIDO", "Escribe un correo de contacto válido")


def exigir_publicable(vitrina: Vitrina) -> None:
    """Una vitrina publicada debe decir qué es el conjunto y cómo contactarlo."""
    if not vitrina.publicada:
        return
    if len(vitrina.descripcion.strip()) < MIN_DESCRIPCION_PUBLICAR:
        raise DatosInvalidos(
            "VITRINA_INCOMPLETA",
            "Para publicar, la descripción debe tener al menos "
            f"{MIN_DESCRIPCION_PUBLICAR} caracteres",
        )
    if not (vitrina.correo_contacto or vitrina.telefono_contacto or vitrina.whatsapp_contacto):
        raise DatosInvalidos(
            "VITRINA_SIN_CONTACTO",
            "Para publicar, registra un correo, un teléfono o un WhatsApp de contacto",
        )


def validar_vacante(datos: DatosVacante, hoy: date) -> DatosVacante:
    cargo = " ".join(datos.cargo.split())
    if not LARGO_CARGO[0] <= len(cargo) <= LARGO_CARGO[1]:
        raise DatosInvalidos("CARGO_INVALIDO", "El cargo lleva entre 3 y 120 caracteres")
    descripcion = datos.descripcion.strip()
    if not LARGO_DESCRIPCION_VACANTE[0] <= len(descripcion) <= LARGO_DESCRIPCION_VACANTE[1]:
        raise DatosInvalidos(
            "DESCRIPCION_INVALIDA", "La descripción lleva entre 10 y 4.000 caracteres"
        )
    como = datos.como_postular.strip()
    if not LARGO_COMO_POSTULAR[0] <= len(como) <= LARGO_COMO_POSTULAR[1]:
        raise DatosInvalidos(
            "COMO_POSTULAR_INVALIDO", "Indica cómo postularse (correo, teléfono o dirección)"
        )
    if datos.salario is not None and datos.salario <= 0:
        raise DatosInvalidos("SALARIO_INVALIDO", "El salario debe ser mayor que cero")
    if datos.cierra < hoy:
        raise DatosInvalidos("CIERRE_PASADO", "La fecha de cierre no puede ser anterior a hoy")
    return DatosVacante(cargo, descripcion, datos.tipo_contrato, datos.salario, como, datos.cierra)
