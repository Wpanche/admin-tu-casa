import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Perfil, PerfilEntrada, PoliticaVigente, Usuario } from './tipos';

@Injectable({ providedIn: 'root' })
export class CuentaApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  perfil(): Promise<Perfil> {
    return firstValueFrom(this.http.get<Perfil>(`${this.base}/me`));
  }

  actualizarPerfil(entrada: PerfilEntrada): Promise<Usuario> {
    return firstValueFrom(this.http.put<Usuario>(`${this.base}/me`, entrada));
  }

  sincronizarEmail(): Promise<Usuario> {
    return firstValueFrom(this.http.post<Usuario>(`${this.base}/me/sincronizar-email`, null));
  }

  politicaVigente(): Promise<PoliticaVigente> {
    return firstValueFrom(this.http.get<PoliticaVigente>(`${this.base}/politica-datos/vigente`));
  }

  aceptarPolitica(politicaId: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.base}/politica-datos/aceptaciones`, { politicaId }),
    );
  }
}
