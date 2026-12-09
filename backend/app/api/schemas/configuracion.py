"""Esquemas del motor de configuración, la edición de unidades y la importación CSV."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, JsonValue, StringConstraints

from app.api.schemas.base import Esquema
from app.application.configuracion.motor import ConfiguracionVigente
from app.application.importacion import AccionFila, AnalisisImportacion
from app.domain.entidades import SolicitudCambio, Torre
from app.domain.enums import (
    EstadoSolicitud,
    EtapaConjunto,
    SeccionConfiguracion,
    TipoSolicitud,
    TipoUnidad,
    Voto,
)

Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
# «|» separa la torre del número en los parámetros del motor: no se admite en ninguno de los dos.
SIN_SEPARADOR = r"^[^|]*$"
Ubicacion = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=40, pattern=SIN_SEPARADOR)
]


class CambioSalida(Esquema):
    seccion: SeccionConfiguracion
    parametro: str
    etiqueta: str
    anterior: JsonValue
    nuevo: JsonValue


class AprobadorSalida(Esquema):
    usuario_id: UUID
    nombre: str
    voto: Voto | None
    comentario: str | None
    votado_en: datetime | None


class SolicitudSalida(Esquema):
    id: UUID
    tipo: TipoSolicitud
    estado: EstadoSolicitud
    motivo: str
    propuesta_por_id: UUID
    propuesta_por_nombre: str
    creada_en: datetime
    expira_en: datetime | None
    resuelta_en: datetime | None
    aplicada_en: datetime | None
    motivo_resolucion: str | None
    cambios: list[CambioSalida]
    aprobadores: list[AprobadorSalida]

    @classmethod
    def desde(cls, s: SolicitudCambio) -> "SolicitudSalida":
        return cls(
            id=s.id,
            tipo=s.tipo,
            estado=s.estado,
            motivo=s.motivo,
            propuesta_por_id=s.propuesta_por_id,
            propuesta_por_nombre=s.propuesta_por_nombre,
            creada_en=s.creada_en,
            expira_en=s.expira_en,
            resuelta_en=s.resuelta_en,
            aplicada_en=s.aplicada_en,
            motivo_resolucion=s.motivo_resolucion,
            cambios=[
                CambioSalida(
                    seccion=c.seccion,
                    parametro=c.parametro,
                    etiqueta=c.etiqueta,
                    anterior=c.anterior,
                    nuevo=c.nuevo,
                )
                for c in s.cambios
            ],
            aprobadores=[
                AprobadorSalida(
                    usuario_id=a.usuario_id,
                    nombre=a.nombre,
                    voto=a.voto,
                    comentario=a.comentario,
                    votado_en=a.votado_en,
                )
                for a in s.aprobadores
            ],
        )


class ParametroSalida(Esquema):
    parametro: str
    etiqueta: str
    valor: JsonValue
    pendiente: bool


class SeccionSalida(Esquema):
    seccion: SeccionConfiguracion
    parametros: list[ParametroSalida]


class ConfiguracionSalida(Esquema):
    etapa: EtapaConjunto
    suma_coeficientes: str
    coeficientes_completos: bool
    secciones: list[SeccionSalida]
    solicitud_operacion: SolicitudSalida | None

    @classmethod
    def desde(cls, c: ConfiguracionVigente) -> "ConfiguracionSalida":
        return cls(
            etapa=c.conjunto.etapa,
            suma_coeficientes=c.suma_coeficientes,
            coeficientes_completos=c.suma_coeficientes == "100.0000",
            secciones=[
                SeccionSalida(
                    seccion=s.seccion,
                    parametros=[
                        ParametroSalida(
                            parametro=p.parametro,
                            etiqueta=p.etiqueta,
                            valor=p.valor,
                            pendiente=p.parametro in c.parametros_pendientes,
                        )
                        for p in s.parametros
                    ],
                )
                for s in c.secciones
            ],
            solicitud_operacion=(
                SolicitudSalida.desde(c.solicitud_operacion) if c.solicitud_operacion else None
            ),
        )


class CambioEntrada(Esquema):
    parametro: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    valor: JsonValue


class PropuestaEntrada(Esquema):
    motivo: Motivo
    cambios: list[CambioEntrada] = Field(min_length=1, max_length=5000)


class MotivoEntrada(Esquema):
    motivo: Motivo


class VotoEntrada(Esquema):
    voto: Voto
    comentario: Motivo | None = None


class UnidadEdicionEntrada(Esquema):
    torre_bloque: Ubicacion = ""
    numero: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=40, pattern=SIN_SEPARADOR
        ),
    ]
    tipo: TipoUnidad


class TorreSalida(Esquema):
    nombre: str
    unidades: int

    @classmethod
    def desde(cls, torre: Torre) -> "TorreSalida":
        return cls(nombre=torre.nombre, unidades=torre.unidades)


class RenombrarTorreEntrada(Esquema):
    # El nombre actual puede venir de antes de esta regla; el nuevo ya no admite «|».
    actual: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
    nueva: Ubicacion


class RenombradoSalida(Esquema):
    unidades: int


class FilaImportacionSalida(Esquema):
    linea: int
    torre: str
    numero: str
    tipo: str
    coeficiente: str
    accion: AccionFila
    errores: list[str]
    unidad_id: UUID | None


class FilasHojaSalida(Esquema):
    filas: list[list[str]]


class ImportacionSalida(Esquema):
    valido: bool
    errores_generales: list[str]
    suma_actual: str
    suma_proyectada: str
    filas: list[FilaImportacionSalida]

    @classmethod
    def desde(cls, a: AnalisisImportacion) -> "ImportacionSalida":
        return cls(
            valido=a.valido,
            errores_generales=a.errores_generales,
            suma_actual=str(a.suma_actual),
            suma_proyectada=str(a.suma_proyectada),
            filas=[
                FilaImportacionSalida(
                    linea=f.linea,
                    torre=f.torre,
                    numero=f.numero,
                    tipo=f.tipo,
                    coeficiente=f.coeficiente,
                    accion=f.accion,
                    errores=list(f.errores),
                    unidad_id=f.unidad.id if f.unidad else None,
                )
                for f in a.filas
            ],
        )


class ImportacionAplicadaSalida(Esquema):
    solicitud: SolicitudSalida | None
    tipos_corregidos: int
