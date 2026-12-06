import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  AccesoSensible,
  AdquirienteEntrada,
  AlertaControl,
  CategoriaEgreso,
  CompromisoAuditoria,
  DecisionVoto,
  Descarga,
  DetalleEgreso,
  DetalleHallazgo,
  DetalleInforme,
  Egreso,
  ElementoCatalogo,
  EstadoEgreso,
  EstadoFactura,
  Exportacion,
  ExportacionGenerada,
  FacturaElectronica,
  FormatoContable,
  Hallazgo,
  HallazgoEntrada,
  Informe,
  Inscripcion,
  MedioPagoEgreso,
  MovimientoBancario,
  TipoInforme,
  TurnoAuditoria,
} from './tipos';

/** Arma un FormData omitiendo los valores vacíos. */
function formulario(campos: Record<string, string | number | File | null | undefined>): FormData {
  const datos = new FormData();
  for (const [clave, valor] of Object.entries(campos)) {
    if (valor === null || valor === undefined || valor === '') continue;
    datos.append(clave, valor instanceof File ? valor : String(valor));
  }
  return datos;
}

export interface NuevoEgreso {
  readonly fecha: string;
  readonly categoriaId: string;
  readonly proveedorId: string;
  readonly descripcion: string;
  readonly valor: number;
  readonly medioPago: MedioPagoEgreso;
  readonly soporte: File;
}

export interface DatosPagoEgreso {
  readonly fechaPago: string;
  readonly comprobante: File;
  readonly movimientoId: string | null;
  /** Solo si el conjunto retuvo algo al pagar. */
  readonly retenciones: number | null;
}

/** Egresos, alertas de control, propietarios auditores, hallazgos, contabilidad e informes. */
@Injectable({ providedIn: 'root' })
export class TransparenciaApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private egreso(id: string, accion = ''): string {
    return `${this.api}/egresos/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  private hallazgo(id: string, accion = ''): string {
    return `${this.api}/auditoria/hallazgos/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  // -- egresos -----------------------------------------------------------------------------

  categorias(): Promise<CategoriaEgreso[]> {
    return firstValueFrom(this.http.get<CategoriaEgreso[]>(`${this.api}/egresos/categorias`));
  }

  egresos(estados: readonly EstadoEgreso[] = []): Promise<Egreso[]> {
    let params = new HttpParams();
    for (const estado of estados) params = params.append('estado', estado);
    return firstValueFrom(this.http.get<Egreso[]>(`${this.api}/egresos`, { params }));
  }

  detalleEgreso(id: string): Promise<DetalleEgreso> {
    return firstValueFrom(this.http.get<DetalleEgreso>(this.egreso(id)));
  }

  registrarEgreso(nuevo: NuevoEgreso): Promise<Egreso> {
    return firstValueFrom(this.http.post<Egreso>(`${this.api}/egresos`, formulario({ ...nuevo })));
  }

  enviarEgreso(id: string): Promise<DetalleEgreso> {
    return firstValueFrom(this.http.post<DetalleEgreso>(this.egreso(id, 'envio'), null));
  }

  votarEgreso(
    id: string,
    decision: DecisionVoto,
    comentario: string | null,
  ): Promise<DetalleEgreso> {
    return firstValueFrom(
      this.http.post<DetalleEgreso>(this.egreso(id, 'votos'), { decision, comentario }),
    );
  }

  pagarEgreso(id: string, pago: DatosPagoEgreso): Promise<DetalleEgreso> {
    return firstValueFrom(
      this.http.post<DetalleEgreso>(this.egreso(id, 'pago'), formulario({ ...pago })),
    );
  }

  pagarUrgente(id: string, motivo: string, pago: DatosPagoEgreso): Promise<DetalleEgreso> {
    return firstValueFrom(
      this.http.post<DetalleEgreso>(
        this.egreso(id, 'pago-urgente'),
        formulario({ motivo, ...pago }),
      ),
    );
  }

  debitosPendientes(): Promise<MovimientoBancario[]> {
    return firstValueFrom(this.http.get<MovimientoBancario[]>(`${this.api}/egresos/debitos`));
  }

  ligarDebito(id: string, movimientoId: string): Promise<DetalleEgreso> {
    return firstValueFrom(
      this.http.post<DetalleEgreso>(this.egreso(id, 'debito'), { movimientoId }),
    );
  }

  anularEgreso(id: string, motivo: string): Promise<DetalleEgreso> {
    return firstValueFrom(this.http.post<DetalleEgreso>(this.egreso(id, 'anulacion'), { motivo }));
  }

  archivoEgreso(id: string, cual: 'soporte' | 'comprobante'): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.egreso(id, cual)));
  }

  // -- control -----------------------------------------------------------------------------

  alertas(): Promise<AlertaControl[]> {
    return firstValueFrom(this.http.get<AlertaControl[]>(`${this.api}/alertas`));
  }

  accesos(desde: string, hasta: string): Promise<AccesoSensible[]> {
    const params = new HttpParams().set('desde', desde).set('hasta', hasta);
    return firstValueFrom(
      this.http.get<AccesoSensible[]>(`${this.api}/auditoria/accesos`, { params }),
    );
  }

  // -- propietarios auditores --------------------------------------------------------------

  inscripciones(): Promise<Inscripcion[]> {
    return firstValueFrom(this.http.get<Inscripcion[]>(`${this.api}/auditoria/inscripciones`));
  }

  inscribirse(unidadId: string): Promise<Inscripcion> {
    return firstValueFrom(
      this.http.post<Inscripcion>(`${this.api}/auditoria/inscripciones`, { unidadId }),
    );
  }

  retirarse(): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.api}/auditoria/inscripciones/mia`));
  }

  turnos(periodo: string | null = null): Promise<TurnoAuditoria[]> {
    const params = periodo ? new HttpParams().set('periodo', periodo) : undefined;
    return firstValueFrom(
      this.http.get<TurnoAuditoria[]>(`${this.api}/auditoria/turnos`, { params }),
    );
  }

  aceptarTurno(id: string): Promise<TurnoAuditoria> {
    return firstValueFrom(
      this.http.post<TurnoAuditoria>(
        `${this.api}/auditoria/turnos/${encodeURIComponent(id)}/aceptacion`,
        { aceptaConfidencialidad: true },
      ),
    );
  }

  declinarTurno(id: string): Promise<TurnoAuditoria> {
    return firstValueFrom(
      this.http.post<TurnoAuditoria>(
        `${this.api}/auditoria/turnos/${encodeURIComponent(id)}/rechazo`,
        null,
      ),
    );
  }

  cerrarTurno(id: string, informe: string): Promise<TurnoAuditoria> {
    return firstValueFrom(
      this.http.post<TurnoAuditoria>(
        `${this.api}/auditoria/turnos/${encodeURIComponent(id)}/cierre`,
        { informe },
      ),
    );
  }

  /** Compromisos previos (hash) del sorteo de auditores, con su verificación. */
  compromisosSorteo(periodo: string | null = null): Promise<CompromisoAuditoria[]> {
    const params = periodo ? new HttpParams().set('periodo', periodo) : undefined;
    return firstValueFrom(
      this.http.get<CompromisoAuditoria[]>(`${this.api}/auditoria/compromisos`, { params }),
    );
  }

  anularCompromisoSorteo(id: string, motivo: string): Promise<CompromisoAuditoria> {
    return firstValueFrom(
      this.http.post<CompromisoAuditoria>(
        `${this.api}/auditoria/compromisos/${encodeURIComponent(id)}/anulacion`,
        { motivo },
      ),
    );
  }

  // -- hallazgos ---------------------------------------------------------------------------

  hallazgos(): Promise<Hallazgo[]> {
    return firstValueFrom(this.http.get<Hallazgo[]>(`${this.api}/auditoria/hallazgos`));
  }

  crearHallazgo(entrada: HallazgoEntrada): Promise<Hallazgo> {
    return firstValueFrom(this.http.post<Hallazgo>(`${this.api}/auditoria/hallazgos`, entrada));
  }

  detalleHallazgo(id: string): Promise<DetalleHallazgo> {
    return firstValueFrom(this.http.get<DetalleHallazgo>(this.hallazgo(id)));
  }

  responderHallazgo(id: string, mensaje: string, adjunto: File | null): Promise<DetalleHallazgo> {
    return firstValueFrom(
      this.http.post<DetalleHallazgo>(
        this.hallazgo(id, 'respuestas'),
        formulario({ mensaje, adjunto }),
      ),
    );
  }

  publicarHallazgo(id: string): Promise<DetalleHallazgo> {
    return firstValueFrom(this.http.post<DetalleHallazgo>(this.hallazgo(id, 'publicacion'), null));
  }

  cerrarHallazgo(id: string): Promise<DetalleHallazgo> {
    return firstValueFrom(this.http.post<DetalleHallazgo>(this.hallazgo(id, 'cierre'), null));
  }

  adjuntoRespuesta(id: string, respuestaId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        this.hallazgo(id, `respuestas/${encodeURIComponent(respuestaId)}/adjunto`),
      ),
    );
  }

  // -- contabilidad ------------------------------------------------------------------------

  catalogoContable(): Promise<ElementoCatalogo[]> {
    return firstValueFrom(this.http.get<ElementoCatalogo[]>(`${this.api}/contabilidad/catalogo`));
  }

  exportaciones(): Promise<Exportacion[]> {
    return firstValueFrom(this.http.get<Exportacion[]>(`${this.api}/contabilidad/exportaciones`));
  }

  exportar(periodo: string, formato: FormatoContable | null): Promise<ExportacionGenerada> {
    return firstValueFrom(
      this.http.post<ExportacionGenerada>(`${this.api}/contabilidad/exportaciones`, {
        periodo,
        formato,
      }),
    );
  }

  archivoExportacion(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        `${this.api}/contabilidad/exportaciones/${encodeURIComponent(id)}/archivo`,
      ),
    );
  }

  facturas(estado: EstadoFactura | null = null): Promise<FacturaElectronica[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(
      this.http.get<FacturaElectronica[]>(`${this.api}/contabilidad/facturas`, { params }),
    );
  }

  private factura(id: string, accion: string): string {
    return `${this.api}/contabilidad/facturas/${encodeURIComponent(id)}/${accion}`;
  }

  /** Reenvía una factura rechazada con los datos del adquiriente corregidos. */
  reenviarFactura(id: string, adquiriente: AdquirienteEntrada): Promise<FacturaElectronica> {
    return firstValueFrom(
      this.http.post<FacturaElectronica>(this.factura(id, 'reenviar'), { adquiriente }),
    );
  }

  /** Anula la factura: con nota crédito si ya fue aceptada por la DIAN. */
  anularFactura(id: string, motivo: string): Promise<FacturaElectronica> {
    return firstValueFrom(
      this.http.post<FacturaElectronica>(this.factura(id, 'anular'), { motivo }),
    );
  }

  reenviarNotaCredito(id: string): Promise<FacturaElectronica> {
    return firstValueFrom(
      this.http.post<FacturaElectronica>(this.factura(id, 'nota-credito/reenviar'), {}),
    );
  }

  // -- informes de transparencia -----------------------------------------------------------

  informes(): Promise<Informe[]> {
    return firstValueFrom(this.http.get<Informe[]>(`${this.api}/transparencia/informes`));
  }

  publicarInforme(tipo: TipoInforme, periodo: string): Promise<Informe> {
    return firstValueFrom(
      this.http.post<Informe>(`${this.api}/transparencia/informes`, { tipo, periodo }),
    );
  }

  informe(id: string): Promise<DetalleInforme> {
    return firstValueFrom(
      this.http.get<DetalleInforme>(`${this.api}/transparencia/informes/${encodeURIComponent(id)}`),
    );
  }

  pdfInforme(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/transparencia/informes/${encodeURIComponent(id)}/pdf`),
    );
  }
}
