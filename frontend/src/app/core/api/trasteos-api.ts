import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Descarga, EstadoTrasteo, Trasteo, TrasteoEntrada } from './tipos';

/** Trasteos: solicitud del residente, aprobación de la administración y control en portería. */
@Injectable({ providedIn: 'root' })
export class TrasteosApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;
  private readonly base = `${this.api}/trasteos`;

  private url(id: string, accion = ''): string {
    return `${this.base}/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  solicitar(entrada: TrasteoEntrada): Promise<Trasteo> {
    return firstValueFrom(this.http.post<Trasteo>(this.base, entrada));
  }

  listar(filtro: { fecha?: string; estado?: EstadoTrasteo } = {}): Promise<Trasteo[]> {
    let params = new HttpParams();
    if (filtro.fecha) params = params.set('fecha', filtro.fecha);
    if (filtro.estado) params = params.set('estado', filtro.estado);
    return firstValueFrom(this.http.get<Trasteo[]>(this.base, { params }));
  }

  /** Trasteos aprobados o en curso del día, para portería. */
  delDia(): Promise<Trasteo[]> {
    return firstValueFrom(this.http.get<Trasteo[]>(`${this.api}/porteria/trasteos`));
  }

  resolver(id: string, aprobar: boolean, motivo: string | null): Promise<Trasteo> {
    return firstValueFrom(this.http.post<Trasteo>(this.url(id, 'resolucion'), { aprobar, motivo }));
  }

  cancelar(id: string): Promise<void> {
    return firstValueFrom(this.http.post<void>(this.url(id, 'cancelar'), {}));
  }

  iniciar(id: string, personalVerificado: boolean, observaciones: string | null): Promise<Trasteo> {
    return firstValueFrom(
      this.http.post<Trasteo>(this.url(id, 'inicio'), { personalVerificado, observaciones }),
    );
  }

  terminar(
    id: string,
    observaciones: string | null,
    novedadesDanos: string | null,
    foto: File | null,
  ): Promise<Trasteo> {
    const datos = new FormData();
    if (observaciones) datos.append('observaciones', observaciones);
    if (novedadesDanos) datos.append('novedadesDanos', novedadesDanos);
    if (foto) datos.append('foto', foto);
    return firstValueFrom(this.http.post<Trasteo>(this.url(id, 'fin'), datos));
  }

  foto(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.url(id, 'foto')));
  }
}
