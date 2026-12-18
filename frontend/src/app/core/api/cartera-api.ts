import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Certificado,
  CuentaCobro,
  DetalleCuenta,
  DocumentoGenerado,
  EnlacePagoCuota,
  EstadoCertificado,
  EstadoCuentaCartera,
  CanalPagoCuota,
  EstadoPagoCuota,
  Fondo,
  FormatoExtracto,
  ImportacionExtracto,
  MediosPagoCuota,
  Indicadores,
  MetodoPagoCuota,
  MovimientoBancario,
  MovimientoFondo,
  Pago,
  PagoLlaveParqueadero,
  PagoCuota,
  PagoEnRevision,
  ResultadoImportacion,
  ResumenFacturacion,
  TasaReferencia,
  TasaReferenciaEntrada,
  TipoCertificado,
  TipoMovimientoFondo,
  Verificacion,
  VistaPreviaAnulacionCuenta,
  VistaPreviaFacturacion,
} from './tipos';

interface Descarga {
  readonly url: string;
}

export interface PagoManual {
  readonly unidadId: string;
  readonly monto: number;
  readonly fechaPago: string;
  readonly referencia: string | null;
  readonly cuentaCobroId: string | null;
  /** Ya se avisó del posible duplicado (409 `PAGO_POSIBLEMENTE_DUPLICADO`) y es otro pago. */
  readonly confirmarDuplicado?: boolean;
}

export interface ColumnasExtracto {
  readonly fecha: string;
  readonly valor: string;
  readonly descripcion: string | null;
  readonly referencia: string | null;
  readonly debito: string | null;
}

export interface MovimientoFondoEntrada {
  readonly tipo: TipoMovimientoFondo;
  readonly valor: number;
  readonly fecha: string;
  readonly descripcion: string;
  readonly actaDocumentoId: string | null;
  readonly soporte: File | null;
}

function formulario(
  campos: Record<string, string | null | undefined>,
  archivos: Record<string, File | null> = {},
): FormData {
  const datos = new FormData();
  for (const [clave, valor] of Object.entries(campos)) {
    if (valor !== null && valor !== undefined && valor !== '') datos.append(clave, valor);
  }
  for (const [clave, archivo] of Object.entries(archivos)) {
    if (archivo) datos.append(clave, archivo, archivo.name);
  }
  return datos;
}

/** Cartera: estado de cuenta, pagos de cuotas, bandeja, extractos, fondo, certificados y tasas. */
@Injectable({ providedIn: 'root' })
export class CarteraApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  private get<T>(ruta: string, params?: HttpParams): Promise<T> {
    return firstValueFrom(this.http.get<T>(`${this.base}${ruta}`, { params }));
  }

  private post<T>(ruta: string, cuerpo: unknown = {}): Promise<T> {
    return firstValueFrom(this.http.post<T>(`${this.base}${ruta}`, cuerpo));
  }

  private async descarga(ruta: string): Promise<string> {
    return (await this.get<Descarga>(ruta)).url;
  }

  // -- estado de cuenta y cuentas ---------------------------------------------------------

  estadoCuenta(unidadId: string): Promise<EstadoCuentaCartera> {
    return this.get(`/cartera/unidades/${unidadId}/estado-cuenta`);
  }

  cuentas(filtro: {
    periodo?: string;
    unidadId?: string;
    conSaldo?: boolean;
  }): Promise<CuentaCobro[]> {
    let params = new HttpParams();
    if (filtro.periodo) params = params.set('periodo', filtro.periodo);
    if (filtro.unidadId) params = params.set('unidadId', filtro.unidadId);
    if (filtro.conSaldo) params = params.set('conSaldo', 'true');
    return this.get('/cartera/cuentas', params);
  }

  detalleCuenta(cuentaId: string): Promise<DetalleCuenta> {
    return this.get(`/cartera/cuentas/${cuentaId}`);
  }

  pdfCuenta(cuentaId: string): Promise<string> {
    return this.descarga(`/cartera/cuentas/${cuentaId}/pdf`);
  }

  /** Cómo queda el fondo de imprevistos si se anula la cuenta (se reversa su aporte). */
  vistaPreviaAnulacionCuenta(cuentaId: string): Promise<VistaPreviaAnulacionCuenta> {
    return this.get(`/cartera/cuentas/${cuentaId}/anulacion/vista-previa`);
  }

  /** Anula una cuenta de cobro: lo pagado a ella vuelve a ser saldo a favor de la unidad. */
  anularCuenta(cuentaId: string, motivo: string): Promise<CuentaCobro> {
    return this.post(`/cartera/cuentas/${cuentaId}/anulacion`, { motivo });
  }

  /**
   * Factura de nuevo la unidad y el periodo de una cuenta anulada, con un número nuevo y con los
   * conceptos y valores de la cuenta anulada.
   */
  refacturarCuenta(cuentaId: string): Promise<CuentaCobro> {
    return this.post(`/cartera/cuentas/${cuentaId}/refacturacion`, {});
  }

  vistaPreviaFacturacion(periodo: string): Promise<VistaPreviaFacturacion> {
    return this.get('/cartera/facturacion/vista-previa', new HttpParams().set('periodo', periodo));
  }

  facturar(periodo: string, forzar: boolean): Promise<ResumenFacturacion> {
    return this.post('/cartera/facturacion', { periodo, forzar });
  }

  indicadores(periodo: string | null): Promise<Indicadores> {
    const params = periodo ? new HttpParams().set('periodo', periodo) : undefined;
    return this.get('/cartera/indicadores', params);
  }

  mediosPago(): Promise<MediosPagoCuota> {
    return this.get('/cartera/medios-pago');
  }

  // -- pagos -------------------------------------------------------------------------------

  registrarComprobante(
    datos: PagoManual,
    metodo: MetodoPagoCuota,
    archivo: File,
  ): Promise<PagoCuota> {
    return this.post(
      '/cartera/pagos/comprobante',
      formulario(
        {
          unidadId: datos.unidadId,
          monto: String(datos.monto),
          fechaPago: datos.fechaPago,
          metodo,
          referencia: datos.referencia,
          cuentaCobroId: datos.cuentaCobroId,
          confirmarDuplicado: datos.confirmarDuplicado ? 'true' : null,
        },
        { archivo },
      ),
    );
  }

  registrarPagoLlave(datos: PagoManual, soporte: File | null): Promise<PagoCuota> {
    return this.post(
      '/cartera/pagos/llave',
      formulario(
        {
          unidadId: datos.unidadId,
          monto: String(datos.monto),
          fechaPago: datos.fechaPago,
          referencia: datos.referencia,
          cuentaCobroId: datos.cuentaCobroId,
          confirmarDuplicado: datos.confirmarDuplicado ? 'true' : null,
        },
        { archivo: soporte },
      ),
    );
  }

  registrarEfectivo(datos: PagoManual): Promise<PagoCuota> {
    return this.post('/cartera/pagos/efectivo', datos);
  }

  pagarWompi(unidadId: string, cuentaCobroId: string | null): Promise<EnlacePagoCuota> {
    return this.post('/cartera/pagos/wompi', { unidadId, cuentaCobroId });
  }

  pagos(filtro: {
    estado?: EstadoPagoCuota;
    unidadId?: string;
    canal?: CanalPagoCuota;
    desde?: string;
    hasta?: string;
  }): Promise<PagoCuota[]> {
    let params = new HttpParams();
    if (filtro.estado) params = params.set('estado', filtro.estado);
    if (filtro.unidadId) params = params.set('unidadId', filtro.unidadId);
    if (filtro.canal) params = params.set('canal', filtro.canal);
    if (filtro.desde) params = params.set('desde', filtro.desde);
    if (filtro.hasta) params = params.set('hasta', filtro.hasta);
    return this.get('/cartera/pagos', params);
  }

  consultarPago(pagoId: string): Promise<PagoCuota> {
    return this.post(`/cartera/pagos/${pagoId}/consulta`);
  }

  comprobante(pagoId: string): Promise<string> {
    return this.descarga(`/cartera/pagos/${pagoId}/comprobante`);
  }

  recibo(pagoId: string): Promise<string> {
    return this.descarga(`/cartera/pagos/${pagoId}/recibo`);
  }

  /**
   * Anula un pago aprobado. En los pagos en línea y de recaudo bancario hay que declarar la
   * devolución hecha por fuera de tuCasa: su fecha y el soporte.
   */
  anularPago(
    pagoId: string,
    datos: { motivo: string; devolucionFecha: string | null },
    soporte: File | null,
  ): Promise<PagoCuota> {
    return this.post(
      `/cartera/pagos/${pagoId}/anulacion`,
      formulario({ motivo: datos.motivo, devolucionFecha: datos.devolucionFecha }, { soporte }),
    );
  }

  soporteAnulacion(pagoId: string): Promise<string> {
    return this.descarga(`/cartera/pagos/${pagoId}/soporte-anulacion`);
  }

  // -- bandeja y extractos ------------------------------------------------------------------

  bandeja(): Promise<PagoEnRevision[]> {
    return this.get('/cartera/bandeja');
  }

  aprobarPago(pagoId: string, movimientoId: string | null): Promise<PagoCuota> {
    return this.post(`/cartera/pagos/${pagoId}/aprobacion`, { movimientoId });
  }

  rechazarPago(pagoId: string, observacion: string): Promise<PagoCuota> {
    return this.post(`/cartera/pagos/${pagoId}/rechazo`, { observacion });
  }

  /** Pagos de parqueadero por llave Bre-B pendientes de cruzar con el extracto. */
  llavesParqueadero(): Promise<PagoLlaveParqueadero[]> {
    return this.get('/cartera/conciliacion-parqueadero');
  }

  conciliarLlaveParqueadero(pagoId: string, movimientoId: string): Promise<Pago> {
    return this.post(`/cartera/conciliacion-parqueadero/${pagoId}`, { movimientoId });
  }

  /** La transferencia no llegó: rechaza el pago y el cobro vuelve a quedar pendiente. */
  rechazarLlaveParqueadero(pagoId: string, motivo: string): Promise<Pago> {
    return this.post(`/cartera/conciliacion-parqueadero/${pagoId}/rechazo`, { motivo });
  }

  importarExtracto(
    formato: FormatoExtracto,
    banco: string,
    archivo: File,
    columnas: ColumnasExtracto | null,
  ): Promise<ResultadoImportacion> {
    return this.post(
      '/cartera/extractos',
      formulario(
        {
          formato,
          banco,
          columnaFecha: columnas?.fecha,
          columnaValor: columnas?.valor,
          columnaDescripcion: columnas?.descripcion,
          columnaReferencia: columnas?.referencia,
          columnaDebito: columnas?.debito,
        },
        { archivo },
      ),
    );
  }

  importaciones(): Promise<ImportacionExtracto[]> {
    return this.get('/cartera/extractos');
  }

  movimientos(pendientes: boolean): Promise<MovimientoBancario[]> {
    return this.get('/cartera/movimientos', new HttpParams().set('pendientes', String(pendientes)));
  }

  // -- fondo de imprevistos ------------------------------------------------------------------

  fondo(): Promise<Fondo> {
    return this.get('/cartera/fondo');
  }

  registrarMovimientoFondo(datos: MovimientoFondoEntrada): Promise<MovimientoFondo> {
    return this.post(
      '/cartera/fondo/movimientos',
      formulario(
        {
          tipo: datos.tipo,
          valor: String(datos.valor),
          fecha: datos.fecha,
          descripcion: datos.descripcion,
          actaDocumentoId: datos.actaDocumentoId,
        },
        { soporte: datos.soporte },
      ),
    );
  }

  // -- certificados y documentos -----------------------------------------------------------

  solicitarCertificado(unidadId: string, tipo: TipoCertificado): Promise<Certificado> {
    return this.post('/cartera/certificados', { unidadId, tipo });
  }

  certificados(estado: EstadoCertificado | null): Promise<Certificado[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return this.get('/cartera/certificados', params);
  }

  aprobarCertificado(id: string): Promise<Certificado> {
    return this.post(`/cartera/certificados/${id}/aprobacion`);
  }

  rechazarCertificado(id: string, motivo: string): Promise<Certificado> {
    return this.post(`/cartera/certificados/${id}/rechazo`, { motivo });
  }

  anularCertificado(id: string, motivo: string): Promise<Certificado> {
    return this.post(`/cartera/certificados/${id}/anulacion`, { motivo });
  }

  pdfCertificado(id: string): Promise<string> {
    return this.descarga(`/cartera/certificados/${id}/pdf`);
  }

  documentos(): Promise<DocumentoGenerado[]> {
    return this.get('/cartera/documentos');
  }

  descargarDocumento(id: string): Promise<string> {
    return this.descarga(`/cartera/documentos/${id}/descarga`);
  }

  reenviarDocumento(id: string): Promise<void> {
    return this.post(`/cartera/documentos/${id}/reenvio`);
  }

  // -- plataforma y verificación pública --------------------------------------------------

  tasasReferencia(): Promise<TasaReferencia[]> {
    return this.get('/plataforma/tasas-referencia');
  }

  registrarTasa(datos: TasaReferenciaEntrada): Promise<TasaReferencia> {
    return this.post('/plataforma/tasas-referencia', datos);
  }

  verificar(codigo: string): Promise<Verificacion> {
    return this.get(`/publico/certificados/${encodeURIComponent(codigo)}`);
  }
}
