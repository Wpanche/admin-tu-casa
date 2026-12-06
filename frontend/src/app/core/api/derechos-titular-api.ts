import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CopiaDatos,
  Descarga,
  DetalleSolicitudTitular,
  EstadoSolicitudTitular,
  MisDatos,
  RespuestaSolicitudTitular,
  SolicitudTitular,
  SolicitudTitularEntrada,
} from './tipos';

/**
 * Quién atiende las solicitudes: la administración del conjunto activo o tuCasa (SUPER_ADMIN)
 * para las de la plataforma. Cambia solo el prefijo de la ruta.
 */
export type AmbitoAtencion = 'conjunto' | 'plataforma';

/** «Mis datos»: copias de los datos y solicitudes de los titulares (Ley 1581 de 2012). */
@Injectable({ providedIn: 'root' })
export class DerechosTitularApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  // -- titular --------------------------------------------------------------------------

  misDatos(): Promise<MisDatos> {
    return firstValueFrom(this.http.get<MisDatos>(`${this.base}/me/datos`));
  }

  pedirCopia(): Promise<CopiaDatos> {
    return firstValueFrom(this.http.post<CopiaDatos>(`${this.base}/me/datos/copias`, null));
  }

  descargaCopia(copiaId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/me/datos/copias/${copiaId}/descarga`),
    );
  }

  radicar(entrada: SolicitudTitularEntrada): Promise<SolicitudTitular> {
    return firstValueFrom(
      this.http.post<SolicitudTitular>(`${this.base}/me/datos/solicitudes`, entrada),
    );
  }

  // -- atención -------------------------------------------------------------------------

  private ruta(ambito: AmbitoAtencion): string {
    return ambito === 'plataforma'
      ? `${this.base}/plataforma/solicitudes-titular`
      : `${this.base}/solicitudes-titular`;
  }

  solicitudes(
    ambito: AmbitoAtencion,
    estado: EstadoSolicitudTitular | null,
  ): Promise<DetalleSolicitudTitular[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(this.http.get<DetalleSolicitudTitular[]>(this.ruta(ambito), { params }));
  }

  solicitud(ambito: AmbitoAtencion, id: string): Promise<DetalleSolicitudTitular> {
    return firstValueFrom(this.http.get<DetalleSolicitudTitular>(`${this.ruta(ambito)}/${id}`));
  }

  tramitar(ambito: AmbitoAtencion, id: string): Promise<DetalleSolicitudTitular> {
    return firstValueFrom(
      this.http.post<DetalleSolicitudTitular>(`${this.ruta(ambito)}/${id}/tramite`, null),
    );
  }

  prorrogar(ambito: AmbitoAtencion, id: string, motivo: string): Promise<DetalleSolicitudTitular> {
    return firstValueFrom(
      this.http.post<DetalleSolicitudTitular>(`${this.ruta(ambito)}/${id}/prorroga`, { motivo }),
    );
  }

  responder(
    ambito: AmbitoAtencion,
    id: string,
    entrada: RespuestaSolicitudTitular,
  ): Promise<DetalleSolicitudTitular> {
    return firstValueFrom(
      this.http.post<DetalleSolicitudTitular>(`${this.ruta(ambito)}/${id}/respuesta`, entrada),
    );
  }
}
