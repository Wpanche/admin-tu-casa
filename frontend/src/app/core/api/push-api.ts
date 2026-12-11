import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { CoberturaPush, SuscripcionPush } from './tipos';

/** Suscripciones Web Push del usuario y cobertura del conjunto. */
@Injectable({ providedIn: 'root' })
export class PushApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/push`;

  async llavePublica(): Promise<string> {
    const { llave } = await firstValueFrom(
      this.http.get<{ llave: string }>(`${this.base}/llave-publica`),
    );
    return llave;
  }

  suscribir(suscripcion: SuscripcionPush): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.base}/suscripciones`, suscripcion));
  }

  darDeBaja(endpoint: string): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.base}/suscripciones/baja`, { endpoint }));
  }

  cobertura(): Promise<CoberturaPush> {
    return firstValueFrom(this.http.get<CoberturaPush>(`${this.base}/cobertura`));
  }
}
