import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Conjunto,
  ConjuntoEntrada,
  InvitacionAdministrador,
  MembresiaCreada,
  Politica,
  PoliticaEntrada,
} from './tipos';

@Injectable({ providedIn: 'root' })
export class PlataformaApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/plataforma`;

  politicas(): Promise<Politica[]> {
    return firstValueFrom(this.http.get<Politica[]>(`${this.base}/politicas-datos`));
  }

  publicarPolitica(entrada: PoliticaEntrada): Promise<Politica> {
    return firstValueFrom(this.http.post<Politica>(`${this.base}/politicas-datos`, entrada));
  }

  conjuntos(): Promise<Conjunto[]> {
    return firstValueFrom(this.http.get<Conjunto[]>(`${this.base}/conjuntos`));
  }

  crearConjunto(entrada: ConjuntoEntrada): Promise<Conjunto> {
    return firstValueFrom(this.http.post<Conjunto>(`${this.base}/conjuntos`, entrada));
  }

  invitarAdministrador(conjuntoId: string, entrada: InvitacionAdministrador): Promise<MembresiaCreada> {
    return firstValueFrom(
      this.http.post<MembresiaCreada>(
        `${this.base}/conjuntos/${encodeURIComponent(conjuntoId)}/administradores`,
        entrada,
      ),
    );
  }
}
