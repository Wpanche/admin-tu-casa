import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Visita, VisitaEntrada } from './tipos';

/** Visitas autorizadas por el residente: registro, historial y aprobación desde portería. */
@Injectable({ providedIn: 'root' })
export class VisitasApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/visitas`;

  registrar(entrada: VisitaEntrada): Promise<Visita> {
    return firstValueFrom(this.http.post<Visita>(this.base, entrada));
  }

  historial(unidadId: string): Promise<Visita[]> {
    const params = new HttpParams().set('unidad_id', unidadId);
    return firstValueFrom(this.http.get<Visita[]>(this.base, { params }));
  }

  /** Visitantes en portería esperando la respuesta del residente. */
  enPorteria(): Promise<Visita[]> {
    return firstValueFrom(this.http.get<Visita[]>(`${this.base}/en-porteria`));
  }

  obtener(id: string): Promise<Visita> {
    return firstValueFrom(this.http.get<Visita>(`${this.base}/${encodeURIComponent(id)}`));
  }

  cancelar(id: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.base}/${encodeURIComponent(id)}/cancelar`, {}),
    );
  }

  responder(id: string, aprobar: boolean): Promise<Visita> {
    return firstValueFrom(
      this.http.post<Visita>(`${this.base}/${encodeURIComponent(id)}/respuesta`, { aprobar }),
    );
  }
}
