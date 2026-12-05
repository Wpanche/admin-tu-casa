"""Esquemas de la Fase 18: integración abierta de domicilios."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, StringConstraints

from app.api.schemas.base import Esquema
from app.application.domicilios import AppConSecreto, DatosEspera, DatosIngreso, ResultadoEvento
from app.domain.domicilios import (
    AppDomicilios,
    AppEnConjunto,
    DomicilioEsperado,
    EventoDomicilios,
    Vinculacion,
)
from app.domain.enums import (
    DireccionEvento,
    EstadoAppDomicilios,
    EstadoDomicilio,
    EstadoEventoDomicilios,
    OrigenDomicilio,
)

NombreApp = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
UrlEventos = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^https://\S{4,300}$")
]
TextoCorto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Documento = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]
Placa = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)]

# -- plataforma ---------------------------------------------------------------------------


class AppDomiciliosEntrada(Esquema):
    nombre: NombreApp
    url_eventos: UrlEventos


class AppDomiciliosSalida(Esquema):
    id: UUID
    nombre: str
    url_eventos: str
    # Últimos caracteres del secreto vigente; el secreto completo solo se muestra una vez.
    secreto_pista: str
    estado: EstadoAppDomicilios
    creado_en: datetime

    @classmethod
    def desde(cls, a: AppDomicilios) -> "AppDomiciliosSalida":
        return cls(
            id=a.id,
            nombre=a.nombre,
            url_eventos=a.url_eventos,
            secreto_pista=a.secreto_pista,
            estado=a.estado,
            creado_en=a.creado_en,
        )


class AppConSecretoSalida(Esquema):
    app: AppDomiciliosSalida
    secreto: str

    @classmethod
    def desde(cls, a: AppConSecreto) -> "AppConSecretoSalida":
        return cls(app=AppDomiciliosSalida.desde(a.app), secreto=a.secreto)


class EventoDomiciliosSalida(Esquema):
    id: UUID
    app_id: UUID
    app_nombre: str
    direccion: DireccionEvento
    evento_id: str
    tipo: str
    estado: EstadoEventoDomicilios
    intentos: int
    error: str | None
    creado_en: datetime
    actualizado_en: datetime

    @classmethod
    def desde(cls, e: EventoDomicilios) -> "EventoDomiciliosSalida":
        return cls(
            id=e.id,
            app_id=e.app_id,
            app_nombre=e.app_nombre,
            direccion=e.direccion,
            evento_id=e.evento_id,
            tipo=e.tipo,
            estado=e.estado,
            intentos=e.intentos,
            error=e.error,
            creado_en=e.creado_en,
            actualizado_en=e.actualizado_en,
        )


# -- conjunto -----------------------------------------------------------------------------


class AppEnConjuntoSalida(Esquema):
    id: UUID
    nombre: str
    aceptada: bool

    @classmethod
    def desde(cls, a: AppEnConjunto) -> "AppEnConjuntoSalida":
        return cls(id=a.id, nombre=a.nombre, aceptada=a.aceptada)


class VinculacionEntrada(Esquema):
    unidad_id: UUID
    app_id: UUID
    consentimiento: bool


class VinculacionSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    app_id: UUID
    app_nombre: str
    estado: Literal["PENDIENTE", "VINCULADA"]
    codigo_vence_en: datetime | None
    vinculada_en: datetime | None

    @classmethod
    def desde(cls, v: Vinculacion) -> "VinculacionSalida":
        return cls(
            id=v.id,
            unidad_id=v.unidad_id,
            unidad_etiqueta=v.unidad_etiqueta,
            app_id=v.app_id,
            app_nombre=v.app_nombre,
            estado="VINCULADA" if v.vinculada_en else "PENDIENTE",
            codigo_vence_en=v.codigo_vence_en,
            vinculada_en=v.vinculada_en,
        )


class CodigoVinculacionSalida(Esquema):
    vinculacion: VinculacionSalida
    # Se muestra una sola vez; el residente lo escribe en la app.
    codigo: str


class EsperaEntrada(Esquema):
    unidad_id: UUID
    aplicacion: TextoCorto | None = None
    comercio: TextoCorto | None = None
    desde: AwareDatetime
    hasta: AwareDatetime

    def a_datos(self) -> DatosEspera:
        return DatosEspera(self.unidad_id, self.aplicacion, self.comercio, self.desde, self.hasta)


class IngresoDomicilioEntrada(Esquema):
    documento_verificado: bool
    nombre: TextoCorto | None = None
    documento: Documento | None = None
    placa: Placa | None = None

    def a_datos(self) -> DatosIngreso:
        return DatosIngreso(self.documento_verificado, self.nombre, self.documento, self.placa)


class DomicilioSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    origen: OrigenDomicilio
    aplicacion: str | None
    comercio: str | None
    domiciliario_nombre: str | None
    # Solo para la portería, que lo compara con la cédula física.
    domiciliario_documento: str | None
    placa: str | None
    llegada_estimada: datetime | None
    desde: datetime
    vence_en: datetime
    estado: EstadoDomicilio
    registro_acceso_id: UUID | None

    @classmethod
    def desde_dominio(cls, d: DomicilioEsperado, ver_documento: bool) -> "DomicilioSalida":
        return cls(
            id=d.id,
            unidad_id=d.unidad_id,
            unidad_etiqueta=d.unidad_etiqueta,
            origen=d.origen,
            aplicacion=d.aplicacion,
            comercio=d.comercio,
            domiciliario_nombre=d.domiciliario_nombre,
            domiciliario_documento=d.domiciliario_documento if ver_documento else None,
            placa=d.placa,
            llegada_estimada=d.llegada_estimada,
            desde=d.desde,
            vence_en=d.vence_en,
            estado=d.estado,
            registro_acceso_id=d.registro_acceso_id,
        )


# -- integración ----------------------------------------------------------------------------


class CanjeSalida(Esquema):
    identificador_entrega: str


class ResultadoEventoSalida(Esquema):
    resultado: str
    motivo: str | None

    @classmethod
    def desde(cls, r: ResultadoEvento) -> "ResultadoEventoSalida":
        return cls(resultado=r.resultado, motivo=r.motivo)
