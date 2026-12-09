"""Esquemas de parqueaderos, cobros, pagos, turnos de caja y recaudo (README, sección 6.11)."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.registros import VehiculoSalida
from app.application.cobros import Comprobante, EnlacePago, SalidaParqueadero
from app.application.parqueaderos import (
    CeldaEnMapa,
    Mapa,
    MiCelda,
    MiParqueadero,
    MiVisitante,
    ReporteOcupacion,
    SorteoVerificado,
    ValorEnCurso,
    hash_verificado,
)
from app.application.sorteo_vehiculos import Inscrito
from app.domain.enums import (
    CategoriaParqueadero,
    CausaPagoDuplicado,
    EstadoAvisoLlegada,
    EstadoCelda,
    EstadoCobro,
    EstadoCompromisoSorteo,
    EstadoPago,
    EstadoPagoDuplicado,
    MetodoCobroParqueadero,
    MetodoPago,
    ModalidadParqueadero,
    MotivoFueraSorteo,
    OrigenAsignacion,
    ResolucionPagoDuplicado,
    TipoOcupacion,
    TipoVehiculo,
)
from app.domain.parqueaderos import (
    Asignacion,
    AvisoLlegada,
    Cobro,
    CompromisoSorteo,
    ConfiguracionParqueaderos,
    Ocupacion,
    Pago,
    PagoDuplicado,
    Parqueadero,
    Prestamo,
    Sorteo,
    TurnoCaja,
)
from app.domain.puertos import ExcesoTiempo, LineaRecaudo, UsoCelda, UsoPorHora
from app.domain.sorteos import ALGORITMO_COMPROMISO

Placa = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=10)]
Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
Referencia = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)]


# -- celdas y situación ------------------------------------------------------------------


class CeldaSalida(Esquema):
    id: UUID
    codigo: str
    zona: str
    tipo_vehiculo: TipoVehiculo
    categoria: CategoriaParqueadero
    unidad_privada_id: UUID | None
    unidad_privada_etiqueta: str | None
    fuera_de_servicio: bool
    motivo_fuera_servicio: str | None

    @classmethod
    def desde(cls, c: Parqueadero) -> "CeldaSalida":
        return cls(
            id=c.id,
            codigo=c.codigo,
            zona=c.datos.zona,
            tipo_vehiculo=c.tipo_vehiculo,
            categoria=c.categoria,
            unidad_privada_id=c.datos.unidad_privada_id,
            unidad_privada_etiqueta=c.unidad_privada_etiqueta,
            fuera_de_servicio=c.fuera_de_servicio,
            motivo_fuera_servicio=c.motivo_fuera_servicio,
        )


class AsignacionSalida(Esquema):
    id: UUID
    parqueadero_id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    vehiculo_id: UUID | None
    origen: OrigenAsignacion
    sorteo_id: UUID | None
    fecha_inicio: datetime
    vigente_hasta: date | None

    @classmethod
    def desde(cls, a: Asignacion) -> "AsignacionSalida":
        return cls(
            id=a.id,
            parqueadero_id=a.parqueadero_id,
            unidad_id=a.unidad_id,
            unidad_etiqueta=a.unidad_etiqueta,
            vehiculo_id=a.vehiculo_id,
            origen=a.origen,
            sorteo_id=a.sorteo_id,
            fecha_inicio=a.fecha_inicio,
            vigente_hasta=a.vigente_hasta,
        )


class OcupacionSalida(Esquema):
    id: UUID
    parqueadero_id: UUID
    tipo: TipoOcupacion
    unidad_id: UUID
    unidad_etiqueta: str
    registro_acceso_id: UUID | None
    vehiculo_id: UUID | None
    placa: str | None
    tipo_vehiculo: TipoVehiculo
    inicio: datetime
    fin_previsto: datetime | None
    fin: datetime | None
    excedida: bool

    @classmethod
    def desde(cls, o: Ocupacion, ahora: datetime) -> "OcupacionSalida":
        return cls(
            id=o.id,
            parqueadero_id=o.parqueadero_id,
            tipo=o.tipo,
            unidad_id=o.unidad_id,
            unidad_etiqueta=o.unidad_etiqueta,
            registro_acceso_id=o.registro_acceso_id,
            vehiculo_id=o.vehiculo_id,
            placa=o.placa,
            tipo_vehiculo=o.tipo_vehiculo,
            inicio=o.inicio,
            fin_previsto=o.fin_previsto,
            fin=o.fin,
            excedida=o.excedida(ahora),
        )


class PrestamoSalida(Esquema):
    id: UUID
    parqueadero_id: UUID
    desde: datetime
    hasta: datetime

    @classmethod
    def de(cls, p: Prestamo) -> "PrestamoSalida":
        return cls(id=p.id, parqueadero_id=p.parqueadero_id, desde=p.desde, hasta=p.hasta)


class AvisoLlegadaSalida(Esquema):
    id: UUID
    parqueadero_id: UUID
    unidad_etiqueta: str
    hora_estimada: datetime
    vence_en: datetime
    estado: EstadoAvisoLlegada
    celda_ocupada: bool

    @classmethod
    def desde(cls, a: AvisoLlegada) -> "AvisoLlegadaSalida":
        return cls(
            id=a.id,
            parqueadero_id=a.parqueadero_id,
            unidad_etiqueta=a.unidad_etiqueta,
            hora_estimada=a.hora_estimada,
            vence_en=a.vence_en,
            estado=a.estado,
            celda_ocupada=a.celda_ocupada,
        )


class ValorEnCursoSalida(Esquema):
    valor: int
    minutos: int
    minutos_gratis_restantes: int

    @classmethod
    def desde(cls, v: ValorEnCurso | None) -> "ValorEnCursoSalida | None":
        if v is None:
            return None
        return cls(
            valor=v.valor, minutos=v.minutos, minutos_gratis_restantes=v.minutos_gratis_restantes
        )


class CeldaMapaSalida(Esquema):
    celda: CeldaSalida
    estado: EstadoCelda
    asignacion: AsignacionSalida | None
    ocupacion: OcupacionSalida | None
    prestamo: PrestamoSalida | None
    aviso: AvisoLlegadaSalida | None
    en_curso: ValorEnCursoSalida | None

    @classmethod
    def desde(cls, c: CeldaEnMapa, ahora: datetime) -> "CeldaMapaSalida":
        s = c.situacion
        return cls(
            celda=CeldaSalida.desde(s.celda),
            estado=c.estado,
            asignacion=AsignacionSalida.desde(s.asignacion) if s.asignacion else None,
            ocupacion=OcupacionSalida.desde(s.ocupacion, ahora) if s.ocupacion else None,
            prestamo=PrestamoSalida.de(s.prestamo) if s.prestamo else None,
            aviso=AvisoLlegadaSalida.desde(s.aviso) if s.aviso else None,
            en_curso=ValorEnCursoSalida.desde(c.en_curso),
        )


class ReglasParqueaderoSalida(Esquema):
    modalidad: ModalidadParqueadero
    horas_max_visitante: int
    permite_prestamo: bool
    minutos_vigencia_aviso_llegada: int
    cobro_activo: bool

    @classmethod
    def desde(cls, c: ConfiguracionParqueaderos) -> "ReglasParqueaderoSalida":
        return cls(
            modalidad=c.modalidad,
            horas_max_visitante=c.horas_max_visitante,
            permite_prestamo=c.permite_prestamo,
            minutos_vigencia_aviso_llegada=c.minutos_vigencia_aviso_llegada,
            cobro_activo=c.cobro_activo,
        )


class MapaSalida(Esquema):
    reglas: ReglasParqueaderoSalida
    celdas: list[CeldaMapaSalida]
    ahora: datetime

    @classmethod
    def desde(cls, m: Mapa) -> "MapaSalida":
        return cls(
            reglas=ReglasParqueaderoSalida.desde(m.configuracion),
            celdas=[CeldaMapaSalida.desde(c, m.ahora) for c in m.celdas],
            ahora=m.ahora,
        )


# -- portería ----------------------------------------------------------------------------


class AsignarVisitanteEntrada(Esquema):
    registro_acceso_id: UUID
    parqueadero_id: UUID
    tipo_vehiculo: TipoVehiculo
    placa: Placa | None = None


class ReasignarEntrada(Esquema):
    parqueadero_id: UUID


class VehiculoResidenteEntrada(Esquema):
    vehiculo_id: UUID | None = None
    placa: Placa | None = None


class ServicioEntrada(Esquema):
    fuera_de_servicio: bool
    motivo: Motivo | None = None


# -- residente ---------------------------------------------------------------------------


class MiCeldaSalida(Esquema):
    celda: CeldaSalida
    estado: EstadoCelda
    asignacion: AsignacionSalida | None
    prestamo: PrestamoSalida | None
    aviso: AvisoLlegadaSalida | None
    placa_ocupante: str | None
    ocupada_por_visitante_ajeno: bool

    @classmethod
    def desde(cls, c: MiCelda) -> "MiCeldaSalida":
        s = c.situacion
        ajeno = (
            s.ocupacion is not None
            and s.ocupacion.tipo == TipoOcupacion.VISITANTE
            and s.asignacion is not None
            and s.ocupacion.unidad_id != s.asignacion.unidad_id
        )
        return cls(
            celda=CeldaSalida.desde(s.celda),
            estado=c.estado,
            asignacion=AsignacionSalida.desde(s.asignacion) if s.asignacion else None,
            prestamo=PrestamoSalida.de(s.prestamo) if s.prestamo else None,
            aviso=AvisoLlegadaSalida.desde(s.aviso) if s.aviso else None,
            placa_ocupante=c.placa_ocupante,
            ocupada_por_visitante_ajeno=ajeno,
        )


class MiVisitanteSalida(Esquema):
    ocupacion: OcupacionSalida
    celda: CeldaSalida
    en_curso: ValorEnCursoSalida | None

    @classmethod
    def desde(cls, v: MiVisitante, ahora: datetime) -> "MiVisitanteSalida":
        return cls(
            ocupacion=OcupacionSalida.desde(v.ocupacion, ahora),
            celda=CeldaSalida.desde(v.celda),
            en_curso=ValorEnCursoSalida.desde(v.en_curso),
        )


class MiParqueaderoSalida(Esquema):
    reglas: ReglasParqueaderoSalida
    metodos_wompi: bool
    celdas: list[MiCeldaSalida]
    visitantes: list[MiVisitanteSalida]
    vehiculos: list[VehiculoSalida]
    ocupaciones_propias: list[OcupacionSalida]

    @classmethod
    def desde(cls, m: MiParqueadero, ahora: datetime, wompi: bool) -> "MiParqueaderoSalida":
        return cls(
            reglas=ReglasParqueaderoSalida.desde(m.configuracion),
            metodos_wompi=wompi,
            celdas=[MiCeldaSalida.desde(c) for c in m.celdas],
            visitantes=[MiVisitanteSalida.desde(v, ahora) for v in m.visitantes],
            vehiculos=[VehiculoSalida.desde(v) for v in m.vehiculos],
            ocupaciones_propias=[OcupacionSalida.desde(o, ahora) for o in m.ocupaciones_propias],
        )


class PrestamoEntrada(Esquema):
    hasta: AwareDatetime


class VoyLlegandoEntrada(Esquema):
    minutos: int | None = Field(default=None, ge=1, le=180)


# -- administración ----------------------------------------------------------------------


class AsignacionesSalida(Esquema):
    celdas: list[CeldaSalida]
    asignaciones: list[AsignacionSalida]


class AsignarCeldaEntrada(Esquema):
    unidad_id: UUID
    vehiculo_id: UUID | None = None


class SorteoEntrada(Esquema):
    """La administración elige las celdas; los vehículos los pone el sistema (README, 6.33)."""

    celda_ids: list[UUID] = Field(min_length=1, max_length=2000)
    vigencia_hasta: date


class ParejaSorteoSalida(Esquema):
    unidad_id: UUID
    unidad_etiqueta: str
    # En los sorteos por vehículo, el vehículo ganador (nulo en los de vivienda).
    vehiculo_id: UUID | None = None
    parqueadero_id: UUID
    parqueadero_codigo: str


class InscritoSorteoSalida(Esquema):
    """Vehículo inscrito al sorteo: entra (motivo nulo) o queda fuera por el motivo dado."""

    vehiculo_id: UUID
    placa: str
    tipo: TipoVehiculo
    unidad_id: UUID
    unidad_etiqueta: str
    motivo: MotivoFueraSorteo | None
    detalle: str | None

    @classmethod
    def desde(cls, i: Inscrito) -> "InscritoSorteoSalida":
        return cls(
            vehiculo_id=i.vehiculo.id,
            placa=i.vehiculo.placa,
            tipo=i.vehiculo.tipo,
            unidad_id=i.vehiculo.unidad_id,
            unidad_etiqueta=i.unidad_etiqueta,
            motivo=i.motivo,
            detalle=i.detalle,
        )


class AnulacionSorteoEntrada(Esquema):
    motivo: Motivo


class CompromisoSorteoSalida(Esquema):
    """Compromiso previo del sorteo. Mientras está publicado la semilla es secreta (nula); al
    ejecutarlo o anularlo se revela y cualquiera comprueba que
    SHA-256(semilla + "\\n" + listaCanonica) es el hash publicado."""

    id: UUID
    publicado_en: datetime
    vigencia_hasta: date
    hash: str
    algoritmo_compromiso: str
    lista_canonica: str
    participantes: list[UUID]
    celdas: list[UUID]
    # Sorteo por vehículo: los participantes son vehículos y cada celda va a uno de su tipo.
    por_vehiculo: bool
    estado: EstadoCompromisoSorteo
    semilla: str | None
    # Con la semilla revelada: si el hash coincide (None mientras sea secreta).
    hash_coincide: bool | None
    sorteo_id: UUID | None
    ejecutado_en: datetime | None
    anulado_en: datetime | None
    motivo_anulacion: str | None

    @classmethod
    def desde(cls, c: CompromisoSorteo) -> "CompromisoSorteoSalida":
        return cls(
            id=c.id,
            publicado_en=c.publicado_en,
            vigencia_hasta=c.vigencia_hasta,
            hash=c.hash,
            algoritmo_compromiso=ALGORITMO_COMPROMISO,
            lista_canonica=c.lista_canonica,
            participantes=list(c.participantes),
            celdas=list(c.celdas),
            por_vehiculo=c.por_vehiculo,
            estado=c.estado,
            semilla=c.semilla_revelada,
            hash_coincide=hash_verificado(c),
            sorteo_id=c.sorteo_id,
            ejecutado_en=c.ejecutado_en,
            anulado_en=c.anulado_en,
            motivo_anulacion=c.motivo_anulacion,
        )


class SorteoSalida(Esquema):
    id: UUID
    fecha: datetime
    vigencia_hasta: date
    algoritmo: str
    semilla: str
    participantes: list[UUID]
    celdas: list[UUID]
    por_vehiculo: bool = False
    resultado: list[ParejaSorteoSalida]
    # Al repetir el algoritmo con la semilla publicada se obtiene el mismo resultado.
    reproducido: bool | None = None
    anulado_en: datetime | None = None
    motivo_anulacion: str | None = None
    # Compromiso publicado antes del sorteo (nulo en los sorteos anteriores al compromiso) y
    # si su hash coincide con la semilla y las listas del sorteo.
    compromiso: CompromisoSorteoSalida | None = None
    hash_coincide: bool | None = None

    @classmethod
    def desde(
        cls,
        s: Sorteo,
        etiquetas: dict[UUID, str] | None = None,
        codigos: dict[UUID, str] | None = None,
        reproducido: bool | None = None,
    ) -> "SorteoSalida":
        etiquetas = etiquetas or {}
        codigos = codigos or {}
        unidad_de = {v.vehiculo_id: v.unidad_id for v in s.vehiculos or ()}
        return cls(
            id=s.id,
            fecha=s.fecha,
            vigencia_hasta=s.vigencia_hasta,
            algoritmo=s.algoritmo,
            semilla=s.semilla,
            participantes=list(s.participantes),
            celdas=list(s.celdas),
            por_vehiculo=s.por_vehiculo,
            resultado=[
                ParejaSorteoSalida(
                    unidad_id=unidad_de.get(u, u),
                    unidad_etiqueta=etiquetas.get(u, ""),
                    vehiculo_id=u if s.por_vehiculo else None,
                    parqueadero_id=c,
                    parqueadero_codigo=codigos.get(c, ""),
                )
                for u, c in s.resultado
            ],
            reproducido=reproducido,
            anulado_en=s.anulado_en,
            motivo_anulacion=s.motivo_anulacion,
        )

    @classmethod
    def verificado(cls, v: SorteoVerificado) -> "SorteoSalida":
        salida = cls.desde(v.sorteo, v.etiquetas_unidades, v.codigos_celdas, v.reproducido)
        return salida.model_copy(
            update={
                "compromiso": (
                    CompromisoSorteoSalida.desde(v.compromiso) if v.compromiso else None
                ),
                "hash_coincide": v.hash_coincide,
            }
        )


class PagoDuplicadoSalida(Esquema):
    id: UUID
    pago_id: UUID
    cobro_id: UUID
    cobro_consecutivo: str
    unidad_id: UUID
    unidad_etiqueta: str
    metodo: MetodoPago
    referencia: str
    wompi_transaccion_id: str | None
    monto: int
    causa: CausaPagoDuplicado
    detectado_en: datetime
    estado: EstadoPagoDuplicado
    resolucion: ResolucionPagoDuplicado | None
    motivo: str | None
    fecha_resolucion: date | None
    cerrado_por_nombre: str | None
    cerrado_en: datetime | None

    @classmethod
    def desde(cls, d: PagoDuplicado) -> "PagoDuplicadoSalida":
        return cls(
            id=d.id,
            pago_id=d.pago_id,
            cobro_id=d.cobro_id,
            cobro_consecutivo=d.cobro_consecutivo,
            unidad_id=d.unidad_id,
            unidad_etiqueta=d.unidad_etiqueta,
            metodo=d.metodo,
            referencia=d.referencia,
            wompi_transaccion_id=d.wompi_transaccion_id,
            monto=d.monto,
            causa=d.causa,
            detectado_en=d.detectado_en,
            estado=d.estado,
            resolucion=d.resolucion,
            motivo=d.motivo,
            fecha_resolucion=d.fecha_resolucion,
            cerrado_por_nombre=d.cerrado_por_nombre,
            cerrado_en=d.cerrado_en,
        )


class CierrePagoDuplicadoEntrada(Esquema):
    resolucion: ResolucionPagoDuplicado
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]
    fecha_resolucion: date


class UsoPorHoraSalida(Esquema):
    hora: int
    residentes: int
    visitantes: int

    @classmethod
    def desde(cls, u: UsoPorHora) -> "UsoPorHoraSalida":
        return cls(hora=u.hora, residentes=u.residentes, visitantes=u.visitantes)


class UsoCeldaSalida(Esquema):
    parqueadero_id: UUID
    codigo: str
    ocupaciones: int
    minutos: int

    @classmethod
    def desde(cls, u: UsoCelda) -> "UsoCeldaSalida":
        return cls(
            parqueadero_id=u.parqueadero_id,
            codigo=u.codigo,
            ocupaciones=u.ocupaciones,
            minutos=u.minutos,
        )


class ExcesoSalida(Esquema):
    ocupacion_id: UUID
    codigo: str
    unidad_etiqueta: str
    placa: str | None
    inicio: datetime
    fin_previsto: datetime
    fin: datetime | None

    @classmethod
    def desde(cls, e: ExcesoTiempo) -> "ExcesoSalida":
        return cls(
            ocupacion_id=e.ocupacion_id,
            codigo=e.codigo,
            unidad_etiqueta=e.unidad_etiqueta,
            placa=e.placa,
            inicio=e.inicio,
            fin_previsto=e.fin_previsto,
            fin=e.fin,
        )


class ReporteOcupacionSalida(Esquema):
    desde: datetime
    hasta: datetime
    uso_por_hora: list[UsoPorHoraSalida]
    celdas_mas_usadas: list[UsoCeldaSalida]
    excesos: list[ExcesoSalida]

    @classmethod
    def de(cls, r: ReporteOcupacion) -> "ReporteOcupacionSalida":
        return cls(
            desde=r.desde,
            hasta=r.hasta,
            uso_por_hora=[UsoPorHoraSalida.desde(u) for u in r.uso_por_hora],
            celdas_mas_usadas=[UsoCeldaSalida.desde(u) for u in r.celdas_mas_usadas],
            excesos=[ExcesoSalida.desde(e) for e in r.excesos],
        )


# -- cobros y pagos ----------------------------------------------------------------------


class CobroSalida(Esquema):
    id: UUID
    consecutivo: str
    ocupacion_id: UUID
    parqueadero_codigo: str
    unidad_visitada_id: UUID
    unidad_etiqueta: str
    placa: str | None
    tipo_vehiculo: TipoVehiculo
    entrada: datetime
    salida: datetime
    minutos_totales: int
    minutos_gratis: int
    minutos_cobrados: int
    valor_calculado: int
    valor_final: int
    estado: EstadoCobro
    motivo_exoneracion: str | None
    resuelto_en: datetime | None
    token_comprobante: UUID
    en_salida: bool
    # Cobro complementario: el tiempo que siguió después del cobro que saldó el anfitrión.
    complementa_cobro_id: UUID | None = None

    @classmethod
    def desde(cls, c: Cobro) -> "CobroSalida":
        return cls(
            id=c.id,
            consecutivo=c.consecutivo,
            ocupacion_id=c.ocupacion_id,
            parqueadero_codigo=c.parqueadero_codigo,
            unidad_visitada_id=c.unidad_visitada_id,
            unidad_etiqueta=c.unidad_etiqueta,
            placa=c.placa,
            tipo_vehiculo=c.tipo_vehiculo,
            entrada=c.entrada,
            salida=c.salida,
            minutos_totales=c.liquidacion.minutos_totales,
            minutos_gratis=c.liquidacion.minutos_gratis,
            minutos_cobrados=c.liquidacion.minutos_cobrados,
            valor_calculado=c.liquidacion.valor,
            valor_final=c.valor_final,
            estado=c.estado,
            motivo_exoneracion=c.motivo_exoneracion,
            resuelto_en=c.resuelto_en,
            token_comprobante=c.token_comprobante,
            en_salida=c.en_salida,
            complementa_cobro_id=c.complementa_cobro_id,
        )


class PagoSalida(Esquema):
    id: UUID
    cobro_id: UUID
    metodo: MetodoPago
    monto: int
    referencia: str
    wompi_transaccion_id: str | None
    referencia_transferencia: str | None
    estado: EstadoPago
    creado_en: datetime
    actualizado_en: datetime
    movimiento_bancario_id: UUID | None
    conciliado_en: datetime | None

    @classmethod
    def desde(cls, p: Pago) -> "PagoSalida":
        return cls(
            id=p.id,
            cobro_id=p.cobro_id,
            metodo=p.metodo,
            monto=p.monto,
            referencia=p.referencia,
            wompi_transaccion_id=p.wompi_transaccion_id,
            referencia_transferencia=p.referencia_transferencia,
            estado=p.estado,
            creado_en=p.creado_en,
            actualizado_en=p.actualizado_en,
            movimiento_bancario_id=p.movimiento_bancario_id,
            conciliado_en=p.conciliado_en,
        )


class SalidaParqueaderoSalida(Esquema):
    ocupacion: OcupacionSalida
    cobro: CobroSalida | None
    pagos: list[PagoSalida]
    metodos: list[MetodoCobroParqueadero]
    cerrada: bool

    @classmethod
    def desde(cls, s: SalidaParqueadero, ahora: datetime) -> "SalidaParqueaderoSalida":
        return cls(
            ocupacion=OcupacionSalida.desde(s.ocupacion, ahora),
            cobro=CobroSalida.desde(s.cobro) if s.cobro else None,
            pagos=[PagoSalida.desde(p) for p in s.pagos],
            metodos=s.metodos,
            cerrada=s.cerrada,
        )


class LlaveBreBEntrada(Esquema):
    referencia_transferencia: Referencia


class ExoneracionEntrada(Esquema):
    motivo: Motivo


class NequiEntrada(Esquema):
    celular: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=15)]


class EnlacePagoSalida(Esquema):
    pago: PagoSalida
    url: str
    expira: datetime

    @classmethod
    def desde(cls, e: EnlacePago) -> "EnlacePagoSalida":
        return cls(pago=PagoSalida.desde(e.pago), url=e.url, expira=e.expira)


class LlaveConjuntoSalida(Esquema):
    """Datos para que el visitante transfiera a la llave Bre-B del conjunto."""

    llave: str
    titular: str | None
    banco: str | None


class ComprobanteSalida(Esquema):
    conjunto_nombre: str
    conjunto_nit: str
    consecutivo: str
    parqueadero_codigo: str
    placa: str | None
    tipo_vehiculo: TipoVehiculo
    entrada: datetime
    salida: datetime
    minutos_totales: int
    minutos_cobrados: int
    valor_final: int
    estado: EstadoCobro
    pagos: list[PagoSalida]

    @classmethod
    def desde(cls, c: Comprobante) -> "ComprobanteSalida":
        cobro = c.cobro
        return cls(
            conjunto_nombre=c.conjunto_nombre,
            conjunto_nit=c.conjunto_nit,
            consecutivo=cobro.consecutivo,
            parqueadero_codigo=cobro.parqueadero_codigo,
            placa=cobro.placa,
            tipo_vehiculo=cobro.tipo_vehiculo,
            entrada=cobro.entrada,
            salida=cobro.salida,
            minutos_totales=cobro.liquidacion.minutos_totales,
            minutos_cobrados=cobro.liquidacion.minutos_cobrados,
            valor_final=cobro.valor_final,
            estado=cobro.estado,
            pagos=[PagoSalida.desde(p) for p in c.pagos],
        )


# -- turnos de caja y recaudo ------------------------------------------------------------


class TurnoCajaSalida(Esquema):
    id: UUID
    guarda_id: UUID
    guarda_nombre: str
    apertura: datetime
    cierre: datetime | None
    efectivo_esperado: int | None
    efectivo_entregado: int | None
    diferencia: int | None
    observaciones: str | None
    recibido_por_nombre: str | None
    recibido_en: datetime | None

    @classmethod
    def desde(cls, t: TurnoCaja) -> "TurnoCajaSalida":
        return cls(
            id=t.id,
            guarda_id=t.guarda_id,
            guarda_nombre=t.guarda_nombre,
            apertura=t.apertura,
            cierre=t.cierre,
            efectivo_esperado=t.efectivo_esperado,
            efectivo_entregado=t.efectivo_entregado,
            diferencia=t.diferencia,
            observaciones=t.observaciones,
            recibido_por_nombre=t.recibido_por_nombre,
            recibido_en=t.recibido_en,
        )


class MiTurnoSalida(Esquema):
    turno: TurnoCajaSalida | None
    efectivo_recibido: int


class CierreTurnoEntrada(Esquema):
    efectivo_entregado: int = Field(ge=0)
    observaciones: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None
    ) = None


class LineaRecaudoSalida(Esquema):
    cobro: CobroSalida
    pago: PagoSalida | None
    guarda_nombre: str | None

    @classmethod
    def desde(cls, linea: LineaRecaudo) -> "LineaRecaudoSalida":
        return cls(
            cobro=CobroSalida.desde(linea.cobro),
            pago=PagoSalida.desde(linea.pago) if linea.pago else None,
            guarda_nombre=linea.guarda_nombre,
        )


class ResumenRecaudoSalida(Esquema):
    lineas: list[LineaRecaudoSalida]
    total_efectivo: int
    total_wompi: int
    total_llave: int
    total_llave_por_conciliar: int
    total_cargado_a_unidades: int
    total_exonerado: int

    @classmethod
    def desde(cls, lineas: list[LineaRecaudo]) -> "ResumenRecaudoSalida":
        def suma_pagos(*metodos: MetodoPago) -> int:
            return sum(
                linea.pago.monto for linea in lineas if linea.pago and linea.pago.metodo in metodos
            )

        return cls(
            lineas=[LineaRecaudoSalida.desde(linea) for linea in lineas],
            total_efectivo=suma_pagos(MetodoPago.EFECTIVO),
            total_wompi=suma_pagos(MetodoPago.WOMPI_NEQUI, MetodoPago.WOMPI_OTRO),
            # Llave Bre-B ya conciliada con el extracto (aprobada).
            total_llave=sum(
                linea.pago.monto
                for linea in lineas
                if linea.pago
                and linea.pago.metodo == MetodoPago.LLAVE_BRE_B
                and linea.pago.estado == EstadoPago.APROBADO
            ),
            total_llave_por_conciliar=sum(
                linea.pago.monto
                for linea in lineas
                if linea.pago
                and linea.pago.metodo == MetodoPago.LLAVE_BRE_B
                and linea.pago.estado == EstadoPago.POR_CONCILIAR
            ),
            total_cargado_a_unidades=sum(
                linea.cobro.valor_final
                for linea in lineas
                if linea.cobro.estado == EstadoCobro.CARGADO_A_UNIDAD
            ),
            total_exonerado=sum(
                linea.cobro.liquidacion.valor
                for linea in lineas
                if linea.cobro.estado == EstadoCobro.EXONERADO
            ),
        )
