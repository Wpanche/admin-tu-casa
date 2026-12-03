import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Conjunto, Miembro, Unidad } from './tipos';

/** Operaciones sobre el conjunto activo (el interceptor agrega `X-Conjunto-Id`). */
@Injectable({ providedIn: 'root' })
export class ConjuntoApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  conjunto(): Promise<Conjunto> {
    return firstValueFrom(this.http.get<Conjunto>(`${this.base}/conjunto`));
  }

  unidades(): Promise<Unidad[]> {
    return firstValueFrom(this.http.get<Unidad[]>(`${this.base}/unidades`));
  }

  miembros(): Promise<Miembro[]> {
    return firstValueFrom(this.http.get<Miembro[]>(`${this.base}/usuarios`));
  }

  accionSobreMembresia(membresiaId: string, accion: AccionMembresia): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.base}/usuarios/${encodeURIComponent(membresiaId)}/${accion}`, null),
    );
  }
}

export type AccionMembresia =
  | 'reenviar-invitacion'
  | 'restablecer-contrasena'
  | 'restablecer-mfa'
  | 'desactivar'
  | 'reactivar';
