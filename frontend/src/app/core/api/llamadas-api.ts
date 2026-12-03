import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { ConexionLlamada, Llamada } from './tipos';

/** Llamadas de audio entre portería y las unidades. */
@Injectable({ providedIn: 'root' })
export class LlamadasApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/llamadas`;

  private url(id: string, accion = ''): string {
    return `${this.base}/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  llamar(unidadId: string, autorizacionId: string | null = null): Promise<ConexionLlamada> {
    return firstValueFrom(this.http.post<ConexionLlamada>(this.base, { unidadId, autorizacionId }));
  }

  entrantes(): Promise<Llamada[]> {
    return firstValueFrom(this.http.get<Llamada[]>(`${this.base}/entrantes`));
  }

  historial(unidadId?: string): Promise<Llamada[]> {
    const params = unidadId ? new HttpParams().set('unidad_id', unidadId) : undefined;
    return firstValueFrom(this.http.get<Llamada[]>(this.base, { params }));
  }

  obtener(id: string): Promise<Llamada> {
    return firstValueFrom(this.http.get<Llamada>(this.url(id)));
  }

  contestar(id: string): Promise<ConexionLlamada> {
    return firstValueFrom(this.http.post<ConexionLlamada>(this.url(id, 'contestar'), {}));
  }

  rechazar(id: string): Promise<Llamada> {
    return firstValueFrom(this.http.post<Llamada>(this.url(id, 'rechazar'), {}));
  }

  colgar(id: string): Promise<Llamada> {
    return firstValueFrom(this.http.post<Llamada>(this.url(id, 'colgar'), {}));
  }
}
