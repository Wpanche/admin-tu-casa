import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CategoriaComunicado,
  Comunicado,
  ComunicadoEntrada,
  Descarga,
  DetallePqrs,
  EstadoDevolucion,
  EstadoPqrs,
  EstadoReserva,
  FranjaOcupada,
  Pqrs,
  LlaveBreB,
  Reserva,
  ReservaEntrada,
  ReservaPorteria,
  ResumenPqrs,
  MedioPagoEgreso,
  TipoPqrs,
  TramoDevolucion,
  ZonaComun,
} from './tipos';

function parametros(valores: Record<string, string | null | undefined>): HttpParams {
  let params = new HttpParams();
  for (const [clave, valor] of Object.entries(valores)) {
    if (valor) params = params.set(clave, valor);
  }
  return params;
}

/** Zonas comunes, reservas, muro de comunicados y PQRS. */
@Injectable({ providedIn: 'root' })
export class ComunidadApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private url(recurso: string, id: string, accion = ''): string {
    return `${this.api}/${recurso}/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  // -- zonas y reservas --------------------------------------------------------------------

  zonas(): Promise<ZonaComun[]> {
    return firstValueFrom(this.http.get<ZonaComun[]>(`${this.api}/zonas-comunes`));
  }

  ocupacion(zonaId: string, desde: string, hasta: string): Promise<FranjaOcupada[]> {
    return firstValueFrom(
      this.http.get<FranjaOcupada[]>(this.url('zonas-comunes', zonaId, 'ocupacion'), {
        params: parametros({ desde, hasta }),
      }),
    );
  }

  reservar(entrada: ReservaEntrada): Promise<Reserva> {
    return firstValueFrom(this.http.post<Reserva>(`${this.api}/reservas`, entrada));
  }

  reservas(
    filtro: { desde?: string; hasta?: string; zonaId?: string; estado?: EstadoReserva } = {},
  ): Promise<Reserva[]> {
    return firstValueFrom(
      this.http.get<Reserva[]>(`${this.api}/reservas`, { params: parametros(filtro) }),
    );
  }

  /** Reservas con alquiler de mis unidades (último año y próximas), para «Mis pagos». */
  alquileres(): Promise<Reserva[]> {
    return firstValueFrom(this.http.get<Reserva[]>(`${this.api}/reservas/alquileres`));
  }

  reservasDelDia(): Promise<ReservaPorteria[]> {
    return firstValueFrom(this.http.get<ReservaPorteria[]>(`${this.api}/porteria/reservas`));
  }

  resolverReserva(id: string, aprobar: boolean, motivo: string | null): Promise<Reserva> {
    return firstValueFrom(
      this.http.post<Reserva>(this.url('reservas', id, 'resolucion'), { aprobar, motivo }),
    );
  }

  cancelarReserva(id: string, motivo: string | null): Promise<Reserva> {
    return firstValueFrom(
      this.http.post<Reserva>(this.url('reservas', id, 'cancelar'), { motivo }),
    );
  }

  /** Tramos de devolución al cancelar una reserva pagada. */
  politicaDevolucion(): Promise<TramoDevolucion[]> {
    return firstValueFrom(
      this.http.get<TramoDevolucion[]>(`${this.api}/zonas-comunes/politica-devolucion`),
    );
  }

  /** Reservas canceladas con devolución (administración y consejo). */
  devoluciones(estado: EstadoDevolucion | null = null): Promise<Reserva[]> {
    return firstValueFrom(
      this.http.get<Reserva[]>(`${this.api}/reservas/devoluciones`, {
        params: parametros({ estado }),
      }),
    );
  }

  pagarDevolucion(
    id: string,
    pago: { medio: MedioPagoEgreso; fecha: string; referencia: string | null },
    soporte: File | null,
  ): Promise<Reserva> {
    const datos = new FormData();
    datos.append('medio', pago.medio);
    datos.append('fecha', pago.fecha);
    if (pago.referencia) datos.append('referencia', pago.referencia);
    if (soporte) datos.append('soporte', soporte);
    return firstValueFrom(
      this.http.post<Reserva>(this.url('reservas', id, 'devolucion/pago'), datos),
    );
  }

  soporteDevolucion(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.url('reservas', id, 'devolucion/soporte')));
  }

  /** Llave Bre-B del conjunto para pagar alquileres de zonas; `null` si no la tiene. */
  llavePagoReservas(): Promise<LlaveBreB | null> {
    return firstValueFrom(this.http.get<LlaveBreB | null>(`${this.api}/reservas/pago/llave`));
  }

  /** Quien reservó reporta el pago del alquiler con el comprobante. */
  reportarPagoReserva(id: string, referencia: string, comprobante: File): Promise<Reserva> {
    const datos = new FormData();
    if (referencia.trim()) datos.append('referencia', referencia.trim());
    datos.append('comprobante', comprobante);
    return firstValueFrom(this.http.post<Reserva>(this.url('reservas', id, 'pago'), datos));
  }

  /** La administración no pudo verificar el comprobante: lo devuelve con motivo. */
  devolverPagoReserva(id: string, motivo: string): Promise<Reserva> {
    return firstValueFrom(
      this.http.post<Reserva>(this.url('reservas', id, 'pago/devolucion'), { motivo }),
    );
  }

  comprobantePagoReserva(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.url('reservas', id, 'pago/comprobante')));
  }

  // -- comunicados -------------------------------------------------------------------------

  comunicados(categoria: CategoriaComunicado | null = null): Promise<Comunicado[]> {
    return firstValueFrom(
      this.http.get<Comunicado[]>(`${this.api}/comunicados`, { params: parametros({ categoria }) }),
    );
  }

  publicar(entrada: ComunicadoEntrada, adjunto: File | null): Promise<Comunicado> {
    const datos = new FormData();
    datos.append('titulo', entrada.titulo);
    datos.append('contenido', entrada.contenido);
    datos.append('categoria', entrada.categoria);
    datos.append('fijado', String(entrada.fijado ?? false));
    if (adjunto) datos.append('adjunto', adjunto);
    return firstValueFrom(this.http.post<Comunicado>(`${this.api}/comunicados`, datos));
  }

  editarComunicado(id: string, entrada: ComunicadoEntrada): Promise<Comunicado> {
    return firstValueFrom(this.http.put<Comunicado>(this.url('comunicados', id), entrada));
  }

  retirarComunicado(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(this.url('comunicados', id)));
  }

  adjuntoComunicado(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.url('comunicados', id, 'adjunto')));
  }

  // -- PQRS --------------------------------------------------------------------------------

  radicar(
    entrada: { unidadId: string; tipo: TipoPqrs; asunto: string; descripcion: string },
    evidencia: File | null,
  ): Promise<Pqrs> {
    const datos = new FormData();
    datos.append('unidadId', entrada.unidadId);
    datos.append('tipo', entrada.tipo);
    datos.append('asunto', entrada.asunto);
    datos.append('descripcion', entrada.descripcion);
    if (evidencia) datos.append('evidencia', evidencia);
    return firstValueFrom(this.http.post<Pqrs>(`${this.api}/pqrs`, datos));
  }

  pqrs(estado: EstadoPqrs | null = null): Promise<Pqrs[]> {
    return firstValueFrom(
      this.http.get<Pqrs[]>(`${this.api}/pqrs`, { params: parametros({ estado }) }),
    );
  }

  resumenPqrs(): Promise<ResumenPqrs> {
    return firstValueFrom(this.http.get<ResumenPqrs>(`${this.api}/pqrs/resumen`));
  }

  detallePqrs(id: string): Promise<DetallePqrs> {
    return firstValueFrom(this.http.get<DetallePqrs>(this.url('pqrs', id)));
  }

  responderPqrs(
    id: string,
    mensaje: string,
    respuestaOficial: boolean,
    adjunto: File | null,
  ): Promise<DetallePqrs> {
    const datos = new FormData();
    datos.append('mensaje', mensaje);
    datos.append('respuestaOficial', String(respuestaOficial));
    if (adjunto) datos.append('adjunto', adjunto);
    return firstValueFrom(this.http.post<DetallePqrs>(this.url('pqrs', id, 'mensajes'), datos));
  }

  cerrarPqrs(id: string): Promise<DetallePqrs> {
    return firstValueFrom(this.http.post<DetallePqrs>(this.url('pqrs', id, 'cerrar'), {}));
  }

  evidenciaPqrs(id: string, mensajeId: string | null = null): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(this.url('pqrs', id, 'evidencia'), {
        params: parametros({ mensajeId }),
      }),
    );
  }
}
