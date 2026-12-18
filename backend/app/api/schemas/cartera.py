"""Esquemas de cartera y recaudo de cuotas (README, sección 6.4)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.api.schemas.base import Esquema
from app.api.schemas.parqueaderos import LineaRecaudoSalida
from app.application.anulaciones_cartera import VistaPreviaAnulacionCuenta
from app.application.cartera import (
    DetalleCuenta,
    EstadoCuentaUnidad,
    Indicadores,
    ResumenFacturacion,
    VistaPreviaFacturacion,
)
from app.application.certificados import Verificacion
from app.application.conciliacion_parqueadero import PagoLlaveConSugerencias
from app.application.documentos_pdf import DocumentoConEnvios
from app.application.extractos import PagoConSugerencias, ResultadoImportacion
from app.application.pagos_cuota import MONTO_MAXIMO, EnlacePagoCuota, MediosPagoCuota
from app.domain.cartera import (
    AplicacionPago,
    CertificadoCartera,
    CuentaCobro,
    DocumentoGenerado,
    EnvioDocumento,
    ImportacionExtracto,
    InteresMes,
    ItemCuenta,
    MovimientoBancario,
    MovimientoFondo,
    PagoCuota,
    TasaReferencia,
)
from app.domain.enums import (
    CanalCuotas,
    CanalPagoCuota,
    EstadoCertificado,
    EstadoCorreo,
    EstadoCuentaCobro,
    EstadoPagoCuota,
    FormatoExtracto,
    MetodoPagoCuota,
    NaturalezaMovimiento,
    TipoCertificado,
    TipoDocumentoGenerado,
    TipoMovimientoFondo,
)
from app.domain.puertos import MorosoUnidad

Periodo = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
Motivo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


# -- cuentas de cobro -----


class CuentaCobroSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    periodo: str
    numero: str
    fecha_emision: date
    fecha_vencimiento: date
    valor_capital: int
    valor_interes_mora: int
    capital_pagado: int
    interes_pagado: int
    saldo_pendiente: int
    valor_total: int
    estado: EstadoCuentaCobro
    # Anulación (estado ANULADA): cuándo, quién y por qué. El residente también la ve.
    anulada_en: datetime | None
    anulada_por_nombre: str | None
    motivo_anulacion: str | None
    # Cuenta anulada que esta reemplaza (refacturación).
    refactura_de_id: UUID | None

    @classmethod
    def desde(cls, c: CuentaCobro) -> "CuentaCobroSalida":
        return cls(
            id=c.id,
            unidad_id=c.unidad_id,
            unidad_etiqueta=c.unidad_etiqueta,
            periodo=c.periodo,
            numero=f"{c.anio}-{c.numero:06d}",
            fecha_emision=c.fecha_emision,
            fecha_vencimiento=c.fecha_vencimiento,
            valor_capital=c.valor_capital,
            valor_interes_mora=c.valor_interes_mora,
            capital_pagado=c.capital_pagado,
            interes_pagado=c.interes_pagado,
            saldo_pendiente=c.saldo_pendiente,
            valor_total=c.valor_total,
            estado=c.estado,
            anulada_en=c.anulada_en,
            anulada_por_nombre=c.anulada_por_nombre,
            motivo_anulacion=c.motivo_anulacion,
            refactura_de_id=c.refactura_de_id,
        )


class ItemCuentaSalida(Esquema):
    id: UUID
    descripcion: str
    valor: int
    es_parqueadero: bool
    es_multa: bool

    @classmethod
    def desde(cls, i: ItemCuenta) -> "ItemCuentaSalida":
        return cls(
            id=i.id,
            descripcion=i.descripcion,
            valor=i.valor,
            es_parqueadero=i.cobro_parqueadero_id is not None,
            es_multa=i.proceso_sancion_id is not None,
        )


class InteresMesSalida(Esquema):
    periodo: str
    dias_mora: int
    tasa_conjunto: Decimal | None
    tope_mensual: Decimal | None
    tasa_aplicada: Decimal
    valor: int
    cerrado: bool

    @classmethod
    def desde(cls, i: InteresMes) -> "InteresMesSalida":
        return cls(
            periodo=i.periodo,
            dias_mora=i.dias_mora,
            tasa_conjunto=i.tasa_conjunto,
            tope_mensual=i.tope_mensual,
            tasa_aplicada=i.tasa_aplicada,
            valor=i.valor,
            cerrado=i.cerrado,
        )


class AplicacionSalida(Esquema):
    pago_id: UUID
    cuenta_cobro_id: UUID
    periodo: str
    monto_interes: int
    monto_capital: int
    fecha: date
    # Revertida al anular el pago o la cuenta: ya no cuenta en los saldos.
    revertida_en: datetime | None

    @classmethod
    def desde(cls, a: AplicacionPago) -> "AplicacionSalida":
        return cls(
            pago_id=a.pago_id,
            cuenta_cobro_id=a.cuenta_cobro_id,
            periodo=a.periodo,
            monto_interes=a.monto_interes,
            monto_capital=a.monto_capital,
            fecha=a.fecha,
            revertida_en=a.revertida_en,
        )


class DetalleCuentaSalida(Esquema):
    cuenta: CuentaCobroSalida
    items: list[ItemCuentaSalida]
    intereses: list[InteresMesSalida]
    aplicaciones: list[AplicacionSalida]

    @classmethod
    def desde(cls, d: DetalleCuenta) -> "DetalleCuentaSalida":
        return cls(
            cuenta=CuentaCobroSalida.desde(d.cuenta),
            items=[ItemCuentaSalida.desde(i) for i in d.items],
            intereses=[InteresMesSalida.desde(i) for i in d.intereses],
            aplicaciones=[AplicacionSalida.desde(a) for a in d.aplicaciones],
        )


class MediosPagoCuotaSalida(Esquema):
    canales: list[CanalCuotas]
    llave: str | None
    titular: str | None
    banco: str | None

    @classmethod
    def desde(cls, m: MediosPagoCuota) -> "MediosPagoCuotaSalida":
        return cls(canales=list(m.canales), llave=m.llave, titular=m.titular, banco=m.banco)


class EstadoCuentaCarteraSalida(Esquema):
    unidad_id: UUID
    unidad_etiqueta: str
    referencia_pago: str
    saldo_pendiente: int
    saldo_vencido: int
    saldo_a_favor: int
    cuentas: list[CuentaCobroSalida]
    dia_emision: int
    dia_limite_pago: int

    @classmethod
    def desde(cls, e: EstadoCuentaUnidad) -> "EstadoCuentaCarteraSalida":
        return cls(
            unidad_id=e.unidad_id,
            unidad_etiqueta=e.unidad_etiqueta,
            referencia_pago=e.referencia_pago,
            saldo_pendiente=e.saldo_pendiente,
            saldo_vencido=e.saldo_vencido,
            saldo_a_favor=e.saldo_a_favor,
            cuentas=[CuentaCobroSalida.desde(c) for c in e.cuentas],
            dia_emision=e.dia_emision,
            dia_limite_pago=e.dia_limite_pago,
        )


class FacturacionEntrada(Esquema):
    periodo: Periodo
    # Facturar aunque la suma de coeficientes no sea 100 % (queda en auditoría).
    forzar: bool = False


class ResumenFacturacionSalida(Esquema):
    periodo: str
    creadas: int
    existentes: int
    total_facturado: int
    suma_coeficientes: str

    @classmethod
    def desde(cls, r: ResumenFacturacion) -> "ResumenFacturacionSalida":
        return cls(
            periodo=r.periodo,
            creadas=r.creadas,
            existentes=r.existentes,
            total_facturado=r.total_facturado,
            suma_coeficientes=r.suma_coeficientes,
        )


class VistaPreviaFacturacionSalida(Esquema):
    periodo: str
    # Unidades activas sin cuenta del periodo: recibirán cuenta de cobro y correo.
    unidades_por_facturar: int
    existentes: int

    @classmethod
    def desde(cls, v: VistaPreviaFacturacion) -> "VistaPreviaFacturacionSalida":
        return cls(
            periodo=v.periodo,
            unidades_por_facturar=v.unidades_por_facturar,
            existentes=v.existentes,
        )


# -- pagos -----


class PagoCuotaSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    cuenta_cobro_id: UUID | None
    registrado_por_nombre: str | None
    monto: int
    canal: CanalPagoCuota
    metodo: MetodoPagoCuota
    referencia: str | None
    tiene_comprobante: bool
    estado: EstadoPagoCuota
    movimiento_bancario_id: UUID | None
    observacion_admin: str | None
    fecha_pago: date
    resuelto_en: datetime | None
    recibo: str | None
    saldo_a_favor: int
    creado_en: datetime
    # Anulación del pago ya aprobado (el enlace de Wompi vencido queda ANULADO sin estos datos).
    anulado_en: datetime | None
    anulado_por_nombre: str | None
    motivo_anulacion: str | None
    devolucion_fecha: date | None
    tiene_soporte_anulacion: bool

    @classmethod
    def desde(cls, p: PagoCuota) -> "PagoCuotaSalida":
        return cls(
            id=p.id,
            unidad_id=p.unidad_id,
            unidad_etiqueta=p.unidad_etiqueta,
            cuenta_cobro_id=p.cuenta_cobro_id,
            registrado_por_nombre=p.registrado_por_nombre,
            monto=p.monto,
            canal=p.canal,
            metodo=p.metodo,
            referencia=p.referencia,
            tiene_comprobante=p.comprobante_archivo_id is not None,
            estado=p.estado,
            movimiento_bancario_id=p.movimiento_bancario_id,
            observacion_admin=p.observacion_admin,
            fecha_pago=p.fecha_pago,
            resuelto_en=p.resuelto_en,
            recibo=(
                f"{p.anio_recibo}-{p.numero_recibo:06d}" if p.numero_recibo is not None else None
            ),
            saldo_a_favor=p.sin_imputar,
            creado_en=p.creado_en,
            anulado_en=p.anulado_en,
            anulado_por_nombre=p.anulado_por_nombre,
            motivo_anulacion=p.motivo_anulacion,
            devolucion_fecha=p.devolucion_fecha,
            tiene_soporte_anulacion=p.soporte_anulacion_archivo_id is not None,
        )


class EfectivoEntrada(Esquema):
    unidad_id: UUID
    monto: int = Field(gt=0, le=MONTO_MAXIMO)
    fecha_pago: date
    referencia: str | None = Field(default=None, max_length=60)
    cuenta_cobro_id: UUID | None = None
    # Confirma que no es el mismo pago de otro ya registrado (respuesta 409
    # PAGO_POSIBLEMENTE_DUPLICADO). Opcional: sin él, se avisa del posible duplicado.
    confirmar_duplicado: bool | None = None


class PagoWompiEntrada(Esquema):
    unidad_id: UUID
    # Sin cuenta, se paga todo el saldo de la unidad.
    cuenta_cobro_id: UUID | None = None


class EnlacePagoCuotaSalida(Esquema):
    pago: PagoCuotaSalida
    url: str
    expira: datetime

    @classmethod
    def desde(cls, e: EnlacePagoCuota) -> "EnlacePagoCuotaSalida":
        return cls(pago=PagoCuotaSalida.desde(e.pago), url=e.url, expira=e.expira)


class AprobarPagoEntrada(Esquema):
    movimiento_id: UUID | None = None


class RechazoEntrada(Esquema):
    observacion: Motivo


class AnulacionCuentaEntrada(Esquema):
    # Se valida en la aplicación (MOTIVO_REQUERIDO: de 10 a 500 caracteres).
    motivo: str = Field(max_length=2000)


class VistaPreviaAnulacionCuentaSalida(Esquema):
    """Efecto de anular la cuenta en el fondo de imprevistos, para advertirlo antes."""

    # Aporte de la cuenta al fondo que la anulación reversa (0 si no tuvo).
    aporte_fondo: int
    saldo_fondo: int
    saldo_fondo_resultante: int
    fondo_queda_negativo: bool

    @classmethod
    def desde(cls, v: VistaPreviaAnulacionCuenta) -> "VistaPreviaAnulacionCuentaSalida":
        return cls(
            aporte_fondo=v.aporte_fondo,
            saldo_fondo=v.saldo_fondo,
            saldo_fondo_resultante=v.saldo_fondo_resultante,
            fondo_queda_negativo=v.fondo_queda_negativo,
        )


# -- extractos -----


class MovimientoSalida(Esquema):
    id: UUID
    fecha: date
    valor: int
    descripcion: str
    referencia: str | None
    banco: str
    formato: FormatoExtracto
    referencia_unidad: str | None
    conciliado: bool
    pago_id: UUID | None
    pago_parqueadero_id: UUID | None
    naturaleza: NaturalezaMovimiento

    @classmethod
    def desde(cls, m: MovimientoBancario) -> "MovimientoSalida":
        return cls(
            id=m.id,
            fecha=m.fecha,
            valor=m.valor,
            descripcion=m.descripcion,
            referencia=m.referencia,
            banco=m.banco,
            formato=m.formato,
            referencia_unidad=m.referencia_unidad,
            conciliado=m.conciliado,
            pago_id=m.pago_id,
            pago_parqueadero_id=m.pago_parqueadero_id,
            naturaleza=m.naturaleza,
        )


class ImportacionExtractoSalida(Esquema):
    id: UUID
    formato: FormatoExtracto
    banco: str
    lineas: int
    nuevas: int
    conciliadas: int
    importado_en: datetime

    @classmethod
    def desde(cls, i: ImportacionExtracto) -> "ImportacionExtractoSalida":
        return cls(
            id=i.id,
            formato=i.formato,
            banco=i.banco,
            lineas=i.lineas,
            nuevas=i.nuevas,
            conciliadas=i.conciliadas,
            importado_en=i.importado_en,
        )


class ResultadoImportacionSalida(Esquema):
    importacion: ImportacionExtractoSalida
    repetidas: int
    sin_referencia: int

    @classmethod
    def desde(cls, r: ResultadoImportacion) -> "ResultadoImportacionSalida":
        return cls(
            importacion=ImportacionExtractoSalida.desde(r.importacion),
            repetidas=r.repetidas,
            sin_referencia=r.sin_referencia,
        )


class PagoEnRevisionSalida(Esquema):
    pago: PagoCuotaSalida
    sugeridos: list[MovimientoSalida]

    @classmethod
    def desde(cls, p: PagoConSugerencias) -> "PagoEnRevisionSalida":
        return cls(
            pago=PagoCuotaSalida.desde(p.pago),
            sugeridos=[MovimientoSalida.desde(m) for m in p.sugeridos],
        )


class RechazoPagoParqueaderoEntrada(Esquema):
    motivo: Motivo


class ConciliacionParqueaderoEntrada(Esquema):
    movimiento_id: UUID


class PagoLlaveParqueaderoSalida(Esquema):
    """Pago de parqueadero por llave Bre-B pendiente, con los movimientos que coinciden."""

    linea: LineaRecaudoSalida
    sugeridos: list[MovimientoSalida]

    @classmethod
    def desde(cls, p: PagoLlaveConSugerencias) -> "PagoLlaveParqueaderoSalida":
        return cls(
            linea=LineaRecaudoSalida.desde(p.linea),
            sugeridos=[MovimientoSalida.desde(m) for m in p.sugeridos],
        )


# -- fondo de imprevistos -----


class MovimientoFondoSalida(Esquema):
    id: UUID
    tipo: TipoMovimientoFondo
    valor: int
    fecha: date
    descripcion: str
    cuenta_cobro_id: UUID | None
    acta_documento_id: UUID | None
    tiene_soporte: bool
    registrado_en: datetime

    @classmethod
    def desde(cls, m: MovimientoFondo) -> "MovimientoFondoSalida":
        return cls(
            id=m.id,
            tipo=m.tipo,
            valor=m.valor,
            fecha=m.fecha,
            descripcion=m.descripcion,
            cuenta_cobro_id=m.cuenta_cobro_id,
            acta_documento_id=m.acta_documento_id,
            tiene_soporte=m.soporte_archivo_id is not None,
            registrado_en=m.registrado_en,
        )


class FondoSalida(Esquema):
    saldo: int
    movimientos: list[MovimientoFondoSalida]


# -- indicadores -----


class MorosoSalida(Esquema):
    unidad_id: UUID
    unidad_etiqueta: str
    saldo_vencido: int
    cuentas_vencidas: int
    vencimiento_mas_antiguo: date

    @classmethod
    def desde(cls, m: MorosoUnidad) -> "MorosoSalida":
        return cls(
            unidad_id=m.unidad_id,
            unidad_etiqueta=m.unidad_etiqueta,
            saldo_vencido=m.saldo_vencido,
            cuentas_vencidas=m.cuentas_vencidas,
            vencimiento_mas_antiguo=m.vencimiento_mas_antiguo,
        )


class TramoEdadSalida(Esquema):
    tramo: str
    valor: int


class IndicadoresSalida(Esquema):
    periodo: str
    facturado: int
    recaudado: int
    porcentaje_recaudo: Decimal
    cuentas: int
    cuentas_pagadas: int
    cartera_vencida: int
    unidades_en_mora: int
    cartera_por_edad: list[TramoEdadSalida]
    saldo_fondo: int
    pagos_en_revision: int
    morosos: list[MorosoSalida]

    @classmethod
    def desde(cls, i: Indicadores) -> "IndicadoresSalida":
        return cls(
            periodo=i.periodo,
            facturado=i.facturado,
            recaudado=i.recaudado,
            porcentaje_recaudo=i.porcentaje_recaudo,
            cuentas=i.cuentas,
            cuentas_pagadas=i.cuentas_pagadas,
            cartera_vencida=i.cartera_vencida,
            unidades_en_mora=i.unidades_en_mora,
            cartera_por_edad=[
                TramoEdadSalida(tramo=t, valor=v) for t, v in i.cartera_por_edad.items()
            ],
            saldo_fondo=i.saldo_fondo,
            pagos_en_revision=i.pagos_en_revision,
            morosos=[MorosoSalida.desde(m) for m in i.morosos],
        )


# -- certificados y documentos -----


class SolicitudCertificadoEntrada(Esquema):
    unidad_id: UUID
    tipo: TipoCertificado


class MotivoCertificadoEntrada(Esquema):
    motivo: Motivo


class CertificadoSalida(Esquema):
    id: UUID
    unidad_id: UUID
    unidad_etiqueta: str
    tipo: TipoCertificado
    estado: EstadoCertificado
    solicitado_por_nombre: str
    solicitado_en: datetime
    fecha_corte: date | None
    firmado_por_nombre: str | None
    emitido_en: datetime | None
    codigo_verificacion: str | None
    vigente_hasta: date | None
    motivo_rechazo: str | None
    anulado_en: datetime | None
    motivo_anulacion: str | None

    @classmethod
    def desde(cls, c: CertificadoCartera) -> "CertificadoSalida":
        return cls(
            id=c.id,
            unidad_id=c.unidad_id,
            unidad_etiqueta=c.unidad_etiqueta,
            tipo=c.tipo,
            estado=c.estado,
            solicitado_por_nombre=c.solicitado_por_nombre,
            solicitado_en=c.solicitado_en,
            fecha_corte=c.fecha_corte,
            firmado_por_nombre=c.firmado_por_nombre,
            emitido_en=c.emitido_en,
            codigo_verificacion=c.codigo_verificacion,
            vigente_hasta=c.vigente_hasta,
            motivo_rechazo=c.motivo_rechazo,
            anulado_en=c.anulado_en,
            motivo_anulacion=c.motivo_anulacion,
        )


class VerificacionSalida(Esquema):
    codigo: str
    conjunto: str
    unidad: str
    tipo: TipoCertificado
    estado: str
    fecha_corte: date
    emitido: date
    vigente_hasta: date
    firmado_por: str | None
    hash_sha256: str | None
    motivo_anulacion: str | None

    @classmethod
    def desde(cls, v: Verificacion) -> "VerificacionSalida":
        return cls(
            codigo=v.codigo,
            conjunto=v.conjunto,
            unidad=v.unidad,
            tipo=v.tipo,
            estado=v.estado,
            fecha_corte=v.fecha_corte,
            emitido=v.emitido,
            vigente_hasta=v.vigente_hasta,
            firmado_por=v.firmado_por,
            hash_sha256=v.hash_sha256,
            motivo_anulacion=v.motivo_anulacion,
        )


class EnvioSalida(Esquema):
    destinatario: str
    estado: EstadoCorreo
    intentos: int
    enviado_en: datetime | None
    entregado_en: datetime | None
    detalle: str | None
    creado_en: datetime

    @classmethod
    def desde(cls, e: EnvioDocumento) -> "EnvioSalida":
        return cls(
            destinatario=e.destinatario,
            estado=EstadoCorreo(e.estado),
            intentos=e.intentos,
            enviado_en=e.enviado_en,
            entregado_en=e.entregado_en,
            detalle=e.detalle,
            creado_en=e.creado_en,
        )


class DocumentoGeneradoSalida(Esquema):
    id: UUID
    tipo: TipoDocumentoGenerado
    entidad_id: UUID
    version: int
    hash_sha256: str
    generado_en: datetime
    envios: list[EnvioSalida]

    @classmethod
    def desde(
        cls, d: DocumentoGenerado, envios: tuple[EnvioDocumento, ...] = ()
    ) -> "DocumentoGeneradoSalida":
        return cls(
            id=d.id,
            tipo=d.tipo,
            entidad_id=d.entidad_id,
            version=d.version,
            hash_sha256=d.hash_sha256,
            generado_en=d.generado_en,
            envios=[EnvioSalida.desde(e) for e in envios],
        )

    @classmethod
    def con_envios(cls, d: DocumentoConEnvios) -> "DocumentoGeneradoSalida":
        return cls.desde(d.documento, d.envios)


# -- tasas de referencia (SUPER_ADMIN) -----


class TasaReferenciaEntrada(Esquema):
    vigente_desde: date
    vigente_hasta: date
    # Efectivas anuales, en porcentaje (p. ej. 25.62).
    interes_bancario_corriente_ea: Decimal = Field(gt=0, lt=200, decimal_places=4)
    tasa_usura_ea: Decimal = Field(gt=0, lt=200, decimal_places=4)
    fuente: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]


class TasaReferenciaSalida(Esquema):
    id: UUID
    vigente_desde: date
    vigente_hasta: date
    interes_bancario_corriente_ea: Decimal
    tasa_usura_ea: Decimal
    tope_mensual_ph: Decimal
    fuente: str
    registrada_en: datetime
    automatica: bool

    @classmethod
    def desde(cls, t: TasaReferencia) -> "TasaReferenciaSalida":
        return cls(
            id=t.id,
            vigente_desde=t.vigente_desde,
            vigente_hasta=t.vigente_hasta,
            interes_bancario_corriente_ea=t.interes_bancario_corriente_ea,
            tasa_usura_ea=t.tasa_usura_ea,
            tope_mensual_ph=t.tope_mensual_ph,
            fuente=t.fuente,
            registrada_en=t.registrada_en,
            automatica=t.registrada_por_id is None,
        )
