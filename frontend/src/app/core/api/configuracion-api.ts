import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CambioPropuesto,
  Configuracion,
  EstadoSolicitud,
  PrimerosPasos,
  Solicitud,
  Voto,
} from './tipos';

/** Configuración del conjunto activo y solicitudes de cambio aprobadas por el consejo. */
@Injectable({ providedIn: 'root' })
export class ConfiguracionApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/configuracion`;

  configuracion(): Promise<Configuracion> {
    return firstValueFrom(this.http.get<Configuracion>(this.base));
  }

  /** Lo que falta para pasar el conjunto a operación y quién lo completa. */
  primerosPasos(): Promise<PrimerosPasos> {
    return firstValueFrom(this.http.get<PrimerosPasos>(`${this.base}/primeros-pasos`));
  }

  proponer(motivo: string, cambios: CambioPropuesto[]): Promise<Solicitud> {
    return firstValueFrom(this.http.post<Solicitud>(`${this.base}/cambios`, { motivo, cambios }));
  }

  solicitarOperacion(motivo: string): Promise<Solicitud> {
    return firstValueFrom(this.http.post<Solicitud>(`${this.base}/operacion`, { motivo }));
  }

  solicitudes(estado?: EstadoSolicitud): Promise<Solicitud[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(this.http.get<Solicitud[]>(`${this.base}/solicitudes`, { params }));
  }

  solicitud(id: string): Promise<Solicitud> {
    return firstValueFrom(
      this.http.get<Solicitud>(`${this.base}/solicitudes/${encodeURIComponent(id)}`),
    );
  }

  votar(id: string, voto: Voto, comentario: string | null): Promise<Solicitud> {
    return firstValueFrom(
      this.http.post<Solicitud>(`${this.base}/solicitudes/${encodeURIComponent(id)}/votos`, {
        voto,
        comentario,
      }),
    );
  }

  cancelar(id: string): Promise<Solicitud> {
    return firstValueFrom(
      this.http.post<Solicitud>(
        `${this.base}/solicitudes/${encodeURIComponent(id)}/cancelar`,
        null,
      ),
    );
  }
}
