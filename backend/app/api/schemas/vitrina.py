"""Esquemas de la vitrina pública del conjunto (portal y público)."""

from datetime import date, datetime
from uuid import UUID

from pydantic import Field

from app.api.schemas.anuncios import AnuncioPublicoSalida
from app.api.schemas.base import Esquema
from app.api.schemas.licitaciones import LicitacionPublicaSalida
from app.application.anuncios import AnuncioConFotos
from app.application.licitaciones import LicitacionPublica
from app.application.vitrina import VistaVitrina, VitrinaPublica
from app.domain.entidades import Documento
from app.domain.enums import CategoriaDocumento
from app.domain.vitrina import DatosVacante, FotoVitrina, TipoContrato, Vacante


class VitrinaEntrada(Esquema):
    direccion_web: str = Field(min_length=3, max_length=60)
    publicada: bool
    descripcion: str = Field(max_length=4000)
    servicios: list[str] = Field(max_length=30)
    mostrar_direccion: bool
    correo_contacto: str | None = Field(default=None, max_length=254)
    telefono_contacto: str | None = Field(default=None, max_length=20)
    # Una línea por franja de atención de la administración.
    horario_atencion: list[str] = Field(default_factory=list, max_length=20)
    sector: str = Field(default="", max_length=1500)
    # Ids de documentos del conjunto (reglamento, manual de convivencia) que se publican.
    documentos_publicos: list[UUID] = Field(default_factory=list, max_length=20)
    # Color principal de la página («#1565c0»); vacío deja el verde de tuCasa.
    color_principal: str | None = Field(default=None, max_length=20)


class OrdenFotosEntrada(Esquema):
    ids: list[UUID] = Field(max_length=50)


class VacanteEntrada(Esquema):
    cargo: str = Field(max_length=120)
    descripcion: str = Field(max_length=4000)
    tipo_contrato: TipoContrato
    salario: int | None = Field(default=None, gt=0, le=1_000_000_000)
    como_postular: str = Field(max_length=500)
    cierra: date

    def datos(self) -> DatosVacante:
        return DatosVacante(
            self.cargo,
            self.descripcion,
            self.tipo_contrato,
            self.salario,
            self.como_postular,
            self.cierra,
        )


class FotoSalida(Esquema):
    id: UUID
    descripcion: str

    @classmethod
    def desde(cls, f: FotoVitrina) -> "FotoSalida":
        return cls(id=f.id, descripcion=f.descripcion)


class VacantePublicaSalida(Esquema):
    id: UUID
    cargo: str
    descripcion: str
    tipo_contrato: TipoContrato
    salario: int | None
    como_postular: str
    cierra: date

    @classmethod
    def desde(cls, v: Vacante) -> "VacantePublicaSalida":
        d = v.datos
        return cls(
            id=v.id,
            cargo=d.cargo,
            descripcion=d.descripcion,
            tipo_contrato=d.tipo_contrato,
            salario=d.salario,
            como_postular=d.como_postular,
            cierra=d.cierra,
        )


class VacanteSalida(VacantePublicaSalida):
    cerrada_en: datetime | None
    creada_en: datetime

    @classmethod
    def desde(cls, v: Vacante) -> "VacanteSalida":
        base = VacantePublicaSalida.desde(v)
        return cls(**base.model_dump(), cerrada_en=v.cerrada_en, creada_en=v.creada_en)


def _version(archivo_id: UUID | None) -> str | None:
    """La versión de una imagen es su archivo: al cambiarla, el enlace cambia y la caché no
    la retiene."""
    return archivo_id.hex[:16] if archivo_id else None


class DocumentoPublicoSalida(Esquema):
    id: UUID
    titulo: str
    categoria: CategoriaDocumento

    @classmethod
    def desde(cls, d: Documento) -> "DocumentoPublicoSalida":
        return cls(id=d.id, titulo=d.titulo, categoria=d.categoria)


class VitrinaSalida(Esquema):
    nombre_conjunto: str
    direccion_conjunto: str
    ciudad: str
    direccion_web: str
    publicada: bool
    guardada: bool
    descripcion: str
    servicios: list[str]
    mostrar_direccion: bool
    correo_contacto: str | None
    telefono_contacto: str | None
    actualizada_en: datetime | None
    fotos: list[FotoSalida]
    vacantes: list[VacanteSalida]
    puede_editar: bool
    horario_atencion: list[str]
    sector: str
    documentos_publicos: list[UUID]
    # Documentos que la administración puede elegir para publicar.
    documentos_publicables: list[DocumentoPublicoSalida]
    color_principal: str | None
    # Versión de la imagen de portada (cambia con la imagen) o None si no tiene.
    banner_version: str | None

    @classmethod
    def desde(cls, v: VistaVitrina) -> "VitrinaSalida":
        vit = v.vitrina
        return cls(
            nombre_conjunto=v.conjunto.nombre,
            direccion_conjunto=v.conjunto.direccion,
            ciudad=v.conjunto.ciudad,
            direccion_web=vit.direccion_web,
            publicada=vit.publicada,
            guardada=vit.actualizada_en is not None,
            descripcion=vit.descripcion,
            servicios=list(vit.servicios),
            mostrar_direccion=vit.mostrar_direccion,
            correo_contacto=vit.correo_contacto,
            telefono_contacto=vit.telefono_contacto,
            actualizada_en=vit.actualizada_en,
            fotos=[FotoSalida.desde(f) for f in v.fotos],
            vacantes=[VacanteSalida.desde(x) for x in v.vacantes],
            puede_editar=v.puede_editar,
            horario_atencion=list(vit.horario_atencion),
            sector=vit.sector,
            documentos_publicos=list(vit.documentos_publicos),
            documentos_publicables=[
                DocumentoPublicoSalida.desde(d) for d in v.documentos_publicables
            ],
            color_principal=vit.color_principal,
            banner_version=_version(vit.banner_archivo_id),
        )


class VitrinaPublicaSalida(Esquema):
    """Lo que ve el público: sin ids internos del conjunto ni quién editó la página."""

    nombre: str
    ciudad: str
    direccion: str | None
    descripcion: str
    servicios: list[str]
    correo_contacto: str | None
    telefono_contacto: str | None
    fotos: list[FotoSalida]
    vacantes: list[VacantePublicaSalida]
    licitaciones: list[LicitacionPublicaSalida]
    anuncios: list[AnuncioPublicoSalida]
    horario_atencion: list[str]
    sector: str
    documentos: list[DocumentoPublicoSalida]
    color_principal: str | None
    # Versión de la imagen de portada (cambia con la imagen) o None si no tiene.
    banner_version: str | None
    # Versión del logo (cambia con la imagen) o None si el conjunto no tiene logo.
    logo_version: str | None

    @classmethod
    def desde(
        cls,
        p: VitrinaPublica,
        licitaciones: list[LicitacionPublica],
        anuncios: tuple[AnuncioConFotos, ...],
        logo_version: str | None,
    ) -> "VitrinaPublicaSalida":
        return cls(
            logo_version=logo_version,
            nombre=p.conjunto.nombre,
            ciudad=p.conjunto.ciudad,
            direccion=p.conjunto.direccion or None,
            descripcion=p.vitrina.descripcion,
            servicios=list(p.vitrina.servicios),
            correo_contacto=p.vitrina.correo_contacto,
            telefono_contacto=p.vitrina.telefono_contacto,
            fotos=[FotoSalida.desde(f) for f in p.fotos],
            vacantes=[VacantePublicaSalida.desde(v) for v in p.vacantes],
            licitaciones=[LicitacionPublicaSalida.desde(lic) for lic in licitaciones],
            anuncios=[AnuncioPublicoSalida.desde(a) for a in anuncios],
            horario_atencion=list(p.vitrina.horario_atencion),
            sector=p.vitrina.sector,
            documentos=[DocumentoPublicoSalida.desde(d) for d in p.documentos],
            color_principal=p.vitrina.color_principal,
            banner_version=_version(p.vitrina.banner_archivo_id),
        )
