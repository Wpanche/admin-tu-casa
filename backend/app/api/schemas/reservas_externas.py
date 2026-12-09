"""Esquemas de las reservas de zonas y celdas para externos (README, 6.31)."""

from collections.abc import Sequence
from datetime import date, datetime, time
from uuid import UUID

from pydantic import Field

from app.api.schemas.base import Esquema
from app.application.reservas_externas import (
    ConsultaReservaExterna,
    EnlacePagoExterno,
    FranjaOcupadaExterna,
    LlaveBreB,
    OfertaExterna,
    PanelReservasExternas,
    SolicitudExterna,
)
from app.domain.comunidad import ZonaComun
from app.domain.enums import TipoDocumentoAdquiriente, TipoLlaveBreB, TipoVehiculo
from app.domain.parqueaderos import Parqueadero
from app.domain.reservas_externas import (
    CanceladaPor,
    EstadoPagoExterno,
    EstadoReservaExterna,
    MetodoPagoExterno,
    PagoReservaExterna,
    RecursoExterno,
    ReservaExterna,
    Solicitante,
)

# -- oferta pública ---------------------------------------------------------------------------


class ZonaExternaSalida(Esquema):
    id: UUID
    nombre: str
    descripcion: str | None
    capacidad: int
    valor: int
    horario_apertura: time
    horario_cierre: time
    max_horas: int
    anticipacion_dias: int

    @classmethod
    def desde(cls, z: ZonaComun) -> "ZonaExternaSalida":
        d = z.datos
        return cls(
            id=z.id,
            nombre=d.nombre,
            descripcion=d.descripcion,
            capacidad=d.capacidad,
            valor=d.valor_externos,
            horario_apertura=d.horario_apertura,
            horario_cierre=d.horario_cierre,
            max_horas=d.max_horas,
            anticipacion_dias=d.anticipacion_dias,
        )


class CeldaExternaSalida(Esquema):
    id: UUID
    codigo: str
    zona: str
    tipo_vehiculo: TipoVehiculo

    @classmethod
    def desde(cls, c: Parqueadero) -> "CeldaExternaSalida":
        return cls(id=c.id, codigo=c.codigo, zona=c.datos.zona, tipo_vehiculo=c.tipo_vehiculo)


class OfertaExternaSalida(Esquema):
    zonas: list[ZonaExternaSalida]
    celdas: list[CeldaExternaSalida]
    valor_dia_celda: int
    max_dias_celda: int
    wompi: bool
    breb: bool

    @classmethod
    def desde(cls, o: OfertaExterna) -> "OfertaExternaSalida":
        return cls(
            zonas=[ZonaExternaSalida.desde(z) for z in o.zonas],
            celdas=[CeldaExternaSalida.desde(c) for c in o.celdas],
            valor_dia_celda=o.valor_dia_celda,
            max_dias_celda=o.max_dias_celda,
            wompi=o.medios.wompi,
            breb=o.medios.breb is not None,
        )


class FranjaOcupadaExternaSalida(Esquema):
    desde: datetime
    hasta: datetime

    @classmethod
    def desde_franja(cls, f: FranjaOcupadaExterna) -> "FranjaOcupadaExternaSalida":
        return cls(desde=f.desde, hasta=f.hasta)


class SolicitudExternaEntrada(Esquema):
    recurso: RecursoExterno
    recurso_id: UUID
    fecha: date
    hora_inicio: time | None = None
    hora_fin: time | None = None
    asistentes: int | None = Field(default=None, ge=1, le=10000)
    dias: int | None = Field(default=None, ge=1, le=30)
    placa: str | None = Field(default=None, max_length=10)
    nombre: str = Field(max_length=120)
    tipo_documento: TipoDocumentoAdquiriente
    documento: str = Field(max_length=20)
    correo: str = Field(max_length=254)
    telefono: str = Field(max_length=20)
    observaciones: str | None = Field(default=None, max_length=1000)
    acepta_reglamento: bool
    autoriza_datos: bool

    def solicitud(self) -> SolicitudExterna:
        return SolicitudExterna(
            recurso=self.recurso,
            recurso_id=self.recurso_id,
            fecha=self.fecha,
            solicitante=Solicitante(
                nombre=self.nombre,
                tipo_documento=self.tipo_documento,
                documento=self.documento,
                correo=self.correo,
                telefono=self.telefono,
            ),
            observaciones=self.observaciones,
            acepta_reglamento=self.acepta_reglamento,
            autoriza_datos=self.autoriza_datos,
            hora_inicio=self.hora_inicio,
            hora_fin=self.hora_fin,
            asistentes=self.asistentes,
            dias=self.dias,
            placa=self.placa,
        )


class SolicitudExternaCreadaSalida(Esquema):
    """El token es el enlace del externo (también le llega por correo)."""

    token: str
    estado: EstadoReservaExterna


# -- reserva ------------------------------------------------------------------------------------


class PagoExternoSalida(Esquema):
    id: UUID
    metodo: MetodoPagoExterno
    monto: int
    estado: EstadoPagoExterno
    referencia_transferencia: str | None
    motivo_rechazo: str | None
    creado_en: datetime

    @classmethod
    def desde(cls, p: PagoReservaExterna) -> "PagoExternoSalida":
        return cls(
            id=p.id,
            metodo=p.metodo,
            monto=p.monto,
            estado=p.estado,
            referencia_transferencia=p.referencia_transferencia,
            motivo_rechazo=p.motivo_rechazo,
            creado_en=p.creado_en,
        )


class FranjaExternaSalida(Esquema):
    id: UUID
    recurso: RecursoExterno
    recurso_id: UUID
    recurso_nombre: str
    fecha: date
    hora_inicio: time | None
    hora_fin: time | None
    dias: int | None
    desde: datetime
    hasta: datetime
    asistentes: int | None
    tipo_vehiculo: TipoVehiculo | None
    placa: str | None
    valor: int
    estado: EstadoReservaExterna
    pagar_antes: datetime | None
    motivo: str | None
    creada_en: datetime

    @staticmethod
    def _campos(r: ReservaExterna) -> dict[str, object]:
        f = r.franja
        return {
            "id": r.id,
            "recurso": f.recurso,
            "recurso_id": f.recurso_id,
            "recurso_nombre": r.recurso_nombre,
            "fecha": f.fecha,
            "hora_inicio": f.hora_inicio,
            "hora_fin": f.hora_fin,
            "dias": f.dias,
            "desde": f.desde,
            "hasta": f.hasta,
            "asistentes": f.asistentes,
            "tipo_vehiculo": f.tipo_vehiculo,
            "placa": f.placa,
            "valor": r.valor,
            "estado": r.estado,
            "pagar_antes": r.pagar_antes,
            "motivo": r.motivo,
            "creada_en": r.creada_en,
        }


class LlaveBreBSalida(Esquema):
    llave: str
    tipo: TipoLlaveBreB | None
    banco: str | None
    titular: str | None
    nit_titular: str | None

    @classmethod
    def desde(cls, llave: LlaveBreB) -> "LlaveBreBSalida":
        return cls(
            llave=llave.llave,
            tipo=llave.tipo,
            banco=llave.banco,
            titular=llave.titular,
            nit_titular=llave.nit_titular,
        )


class ReservaExternaPublicaSalida(FranjaExternaSalida):
    """Lo que ve el externo con su enlace."""

    conjunto_nombre: str
    nombre: str
    correo: str
    pagos: list[PagoExternoSalida]
    wompi: bool
    llave_breb: LlaveBreBSalida | None
    puede_pagar: bool
    puede_cancelar: bool

    @classmethod
    def de(cls, c: ConsultaReservaExterna) -> "ReservaExternaPublicaSalida":
        r = c.reserva
        solicitante = r.solicitante
        return cls(
            **cls._campos(r),
            conjunto_nombre=c.conjunto.nombre,
            nombre=solicitante.nombre if solicitante else "",
            correo=solicitante.correo if solicitante else "",
            pagos=[PagoExternoSalida.desde(p) for p in c.pagos],
            wompi=c.medios.wompi,
            # La llave solo se muestra cuando hay algo que pagar.
            llave_breb=LlaveBreBSalida.desde(c.medios.breb)
            if c.medios.breb is not None and c.puede_pagar
            else None,
            puede_pagar=c.puede_pagar,
            puede_cancelar=c.puede_cancelar,
        )


class ReservaExternaSalida(FranjaExternaSalida):
    """Lo que ve la administración (y portería): con los datos de quien reservó."""

    nombre: str | None
    tipo_documento: TipoDocumentoAdquiriente | None
    documento: str | None
    correo: str | None
    telefono: str | None
    observaciones: str | None
    resuelta_en: datetime | None
    pagada_en: datetime | None
    cancelada_por: CanceladaPor | None
    pagos: list[PagoExternoSalida]

    @classmethod
    def de(
        cls,
        r: ReservaExterna,
        pagos: Sequence[PagoReservaExterna] = (),
        *,
        contacto: bool = True,
    ) -> "ReservaExternaSalida":
        """``contacto=False`` para portería: identifica al externo, sin su correo ni teléfono."""
        s = r.solicitante
        return cls(
            **cls._campos(r),
            nombre=s.nombre if s else None,
            tipo_documento=s.tipo_documento if s else None,
            documento=s.documento if s else None,
            correo=s.correo if s and contacto else None,
            telefono=s.telefono if s and contacto else None,
            observaciones=r.observaciones,
            resuelta_en=r.resuelta_en,
            pagada_en=r.pagada_en,
            cancelada_por=r.cancelada_por,
            pagos=[PagoExternoSalida.desde(p) for p in pagos if p.reserva_id == r.id],
        )

    @classmethod
    def lista(cls, panel: PanelReservasExternas) -> list["ReservaExternaSalida"]:
        return [cls.de(r, panel.pagos) for r in panel.reservas]


class EnlacePagoExternoSalida(Esquema):
    url: str
    expira: datetime

    @classmethod
    def desde(cls, e: EnlacePagoExterno) -> "EnlacePagoExternoSalida":
        return cls(url=e.url, expira=e.expira)


class TransferenciaExternaEntrada(Esquema):
    referencia: str = Field(max_length=60)


class MotivoReservaExternaEntrada(Esquema):
    motivo: str = Field(max_length=1000)


class RevisionTransferenciaExternaEntrada(Esquema):
    aprobado: bool
    motivo: str | None = Field(default=None, max_length=1000)
