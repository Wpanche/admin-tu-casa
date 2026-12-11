import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Asignacion,
  Asignaciones,
  AvisoLlegada,
  Celda,
  CierrePagoDuplicado,
  Cobro,
  CompromisoSorteo,
  Comprobante,
  EnlacePago,
  EstadoPagoDuplicado,
  LlaveConjunto,
  Mapa,
  MiParqueadero,
  MiTurno,
  Ocupacion,
  Pago,
  PagoDuplicado,
  Prestamo,
  ReporteOcupacion,
  ResumenRecaudo,
  SalidaParqueadero,
  Sorteo,
  SorteoEntrada,
  TipoVehiculo,
  TurnoCaja,
  InscritoSorteo,
} from './tipos';

export interface Periodo {
  readonly desde: string;
  readonly hasta: string;
}

/** Parqueaderos: mapa de portería, mi parqueadero, asignaciones, sorteos, cobros y caja. */
@Injectable({ providedIn: 'root' })
export class ParqueaderosApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  private get<T>(ruta: string, params?: HttpParams): Promise<T> {
    return firstValueFrom(this.http.get<T>(`${this.base}${ruta}`, { params }));
  }

  private post<T>(ruta: string, cuerpo: unknown = {}): Promise<T> {
    return firstValueFrom(this.http.post<T>(`${this.base}${ruta}`, cuerpo));
  }

  private put<T>(ruta: string, cuerpo: unknown): Promise<T> {
    return firstValueFrom(this.http.put<T>(`${this.base}${ruta}`, cuerpo));
  }

  private eliminar(ruta: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}${ruta}`));
  }

  private periodo(p: Periodo): HttpParams {
    return new HttpParams().set('desde', p.desde).set('hasta', p.hasta);
  }

  // -- portería -----------------------------------------------------------------------

  mapa(): Promise<Mapa> {
    return this.get('/parqueaderos/mapa');
  }

  sugerencias(tipoVehiculo: TipoVehiculo, movilidadReducida: boolean): Promise<Celda[]> {
    const params = new HttpParams()
      .set('tipoVehiculo', tipoVehiculo)
      .set('movilidadReducida', String(movilidadReducida));
    return this.get('/parqueaderos/sugerencias', params);
  }

  asignarVisitante(datos: {
    registroAccesoId: string;
    parqueaderoId: string;
    tipoVehiculo: TipoVehiculo;
    placa: string | null;
  }): Promise<Ocupacion> {
    return this.post('/parqueaderos/visitantes', datos);
  }

  reasignar(ocupacionId: string, parqueaderoId: string): Promise<Ocupacion> {
    return this.post(`/parqueaderos/ocupaciones/${ocupacionId}/reasignacion`, { parqueaderoId });
  }

  entradaResidente(datos: {
    vehiculoId?: string | null;
    placa?: string | null;
  }): Promise<Ocupacion> {
    return this.post('/parqueaderos/residentes/entrada', datos);
  }

  salidaResidente(datos: {
    vehiculoId?: string | null;
    placa?: string | null;
  }): Promise<Ocupacion> {
    return this.post('/parqueaderos/residentes/salida', datos);
  }

  cambiarServicio(
    parqueaderoId: string,
    fueraDeServicio: boolean,
    motivo: string | null,
  ): Promise<void> {
    return this.put(`/parqueaderos/celdas/${parqueaderoId}/servicio`, { fueraDeServicio, motivo });
  }

  // -- salida y cobro -----------------------------------------------------------------

  verSalida(ocupacionId: string): Promise<SalidaParqueadero> {
    return this.get(`/parqueaderos/ocupaciones/${ocupacionId}/salida`);
  }

  registrarSalida(ocupacionId: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/ocupaciones/${ocupacionId}/salida`);
  }

  confirmarSalida(ocupacionId: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/ocupaciones/${ocupacionId}/salida/confirmacion`);
  }

  pagarEnEfectivo(cobroId: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/cobros/${cobroId}/efectivo`);
  }

  pagarConLlave(cobroId: string, referenciaTransferencia: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/cobros/${cobroId}/llave`, { referenciaTransferencia });
  }

  cargarAUnidad(cobroId: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/cobros/${cobroId}/cargo-unidad`);
  }

  exonerar(cobroId: string, motivo: string): Promise<SalidaParqueadero> {
    return this.post(`/parqueaderos/cobros/${cobroId}/exoneracion`, { motivo });
  }

  cobrarNequi(cobroId: string, celular: string): Promise<Pago> {
    return this.post(`/parqueaderos/cobros/${cobroId}/nequi`, { celular });
  }

  enlaceDePago(cobroId: string): Promise<EnlacePago> {
    return this.post(`/parqueaderos/cobros/${cobroId}/enlace`);
  }

  consultarPago(pagoId: string): Promise<Pago> {
    return this.get(`/parqueaderos/pagos/${pagoId}`);
  }

  /** «Usar otro método»: anula el pago en curso (si Wompi ya lo aprobó, lo devuelve aprobado). */
  anularPago(pagoId: string): Promise<Pago> {
    return this.post(`/parqueaderos/pagos/${pagoId}/anulacion`);
  }

  llaveDelConjunto(): Promise<LlaveConjunto> {
    return this.get('/parqueaderos/llave');
  }

  // -- residente ----------------------------------------------------------------------

  miParqueadero(): Promise<MiParqueadero> {
    return this.get('/parqueaderos/mio');
  }

  /** Cobros de parqueadero de los visitantes de mis unidades (últimos 12 meses). */
  cobrosDeMisVisitantes(): Promise<Cobro[]> {
    return this.get('/parqueaderos/mio/cobros');
  }

  prestar(parqueaderoId: string, hasta: string): Promise<Prestamo> {
    return this.post(`/parqueaderos/mio/${parqueaderoId}/prestamo`, { hasta });
  }

  cancelarPrestamo(parqueaderoId: string): Promise<void> {
    return this.eliminar(`/parqueaderos/mio/${parqueaderoId}/prestamo`);
  }

  voyLlegando(parqueaderoId: string, minutos: number | null): Promise<AvisoLlegada> {
    return this.post(`/parqueaderos/mio/${parqueaderoId}/llegada`, { minutos });
  }

  cancelarLlegada(parqueaderoId: string): Promise<void> {
    return this.eliminar(`/parqueaderos/mio/${parqueaderoId}/llegada`);
  }

  /** Liquida el parqueadero del visitante; `null` si la visita no tiene costo. */
  async liquidarVisitante(ocupacionId: string): Promise<Cobro | null> {
    const respuesta = await firstValueFrom(
      this.http.post<Cobro | null>(
        `${this.base}/parqueaderos/mio/visitantes/${ocupacionId}/cobro`,
        {},
        { observe: 'response' },
      ),
    );
    return respuesta.status === 204 ? null : respuesta.body;
  }

  // -- administración -----------------------------------------------------------------

  asignaciones(): Promise<Asignaciones> {
    return this.get('/parqueaderos/asignaciones');
  }

  asignarCelda(
    parqueaderoId: string,
    unidadId: string,
    vehiculoId: string | null,
  ): Promise<Asignacion> {
    return this.put(`/parqueaderos/celdas/${parqueaderoId}/asignacion`, { unidadId, vehiculoId });
  }

  liberarCelda(parqueaderoId: string): Promise<void> {
    return this.eliminar(`/parqueaderos/celdas/${parqueaderoId}/asignacion`);
  }

  /** Vehículos inscritos al sorteo: los que entran y los que quedan fuera, con su motivo. */
  inscritosSorteo(): Promise<InscritoSorteo[]> {
    return this.get('/parqueaderos/sorteos/inscritos');
  }

  /** Publica el compromiso previo (hash) del sorteo; la lista ya no cambia sin anularlo. */
  publicarCompromiso(datos: SorteoEntrada): Promise<CompromisoSorteo> {
    return this.post('/parqueaderos/sorteos/compromisos', datos);
  }

  compromisos(): Promise<CompromisoSorteo[]> {
    return this.get('/parqueaderos/sorteos/compromisos');
  }

  /** Realiza el sorteo con la semilla comprometida y la revela. */
  ejecutarCompromiso(compromisoId: string): Promise<Sorteo> {
    return this.post(`/parqueaderos/sorteos/compromisos/${compromisoId}/ejecucion`, {});
  }

  anularCompromiso(compromisoId: string, motivo: string): Promise<CompromisoSorteo> {
    return this.post(`/parqueaderos/sorteos/compromisos/${compromisoId}/anulacion`, { motivo });
  }

  pagosDuplicados(estado?: EstadoPagoDuplicado): Promise<PagoDuplicado[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return this.get('/parqueaderos/pagos-duplicados', params);
  }

  /** Cierre definitivo de un pago duplicado: resolución, motivo y fecha. */
  cerrarPagoDuplicado(duplicadoId: string, cierre: CierrePagoDuplicado): Promise<PagoDuplicado> {
    return this.post(`/parqueaderos/pagos-duplicados/${duplicadoId}/cierre`, cierre);
  }

  sorteos(): Promise<Sorteo[]> {
    return this.get('/parqueaderos/sorteos');
  }

  sorteo(sorteoId: string): Promise<Sorteo> {
    return this.get(`/parqueaderos/sorteos/${sorteoId}`);
  }

  /** Anula el sorteo con motivo: sus celdas quedan libres para sortearse de nuevo. */
  anularSorteo(sorteoId: string, motivo: string): Promise<Sorteo> {
    return this.post(`/parqueaderos/sorteos/${sorteoId}/anulacion`, { motivo });
  }

  reporteOcupacion(periodo: Periodo): Promise<ReporteOcupacion> {
    return this.get('/parqueaderos/reportes/ocupacion', this.periodo(periodo));
  }

  // -- caja y recaudo -----------------------------------------------------------------

  miTurno(): Promise<MiTurno> {
    return this.get('/caja/turno');
  }

  abrirTurno(): Promise<TurnoCaja> {
    return this.post('/caja/turno');
  }

  cerrarTurno(efectivoEntregado: number, observaciones: string | null): Promise<TurnoCaja> {
    return this.post('/caja/turno/cierre', { efectivoEntregado, observaciones });
  }

  recibirTurno(turnoId: string): Promise<TurnoCaja> {
    return this.post(`/caja/turnos/${turnoId}/recepcion`);
  }

  turnos(desde?: string): Promise<TurnoCaja[]> {
    return this.get('/caja/turnos', desde ? new HttpParams().set('desde', desde) : undefined);
  }

  recaudo(periodo: Periodo): Promise<ResumenRecaudo> {
    return this.get('/recaudo/parqueaderos', this.periodo(periodo));
  }

  recaudoCsv(periodo: Periodo): Promise<Blob> {
    return firstValueFrom(
      this.http.get(`${this.base}/recaudo/parqueaderos.csv`, {
        params: this.periodo(periodo),
        responseType: 'blob',
      }),
    );
  }

  /** Comprobante público del visitante (no requiere sesión). */
  comprobante(token: string): Promise<Comprobante> {
    return this.get(`/publico/comprobantes/${encodeURIComponent(token)}`);
  }
}
