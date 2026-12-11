import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Bandeja, Novedad, Pendiente } from './tipos';

/** Bandeja de notificaciones de la web (la campana) y trámites pendientes del conjunto. */
@Injectable({ providedIn: 'root' })
export class NotificacionesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  bandeja(): Promise<Bandeja> {
    return firstValueFrom(this.http.get<Bandeja>(`${this.api}/notificaciones`));
  }

  marcarLeida(id: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/notificaciones/${encodeURIComponent(id)}/leida`, null),
    );
  }

  marcarTodas(): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.api}/notificaciones/leidas`, null));
  }

  pendientes(): Promise<Pendiente[]> {
    return firstValueFrom(this.http.get<Pendiente[]>(`${this.api}/pendientes`));
  }

  /** Novedades de interés común del conjunto activo para la pantalla de inicio. */
  novedades(): Promise<Novedad[]> {
    return firstValueFrom(this.http.get<Novedad[]>(`${this.api}/novedades`));
  }
}
