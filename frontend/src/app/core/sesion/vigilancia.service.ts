import { inject, Injectable, resource } from '@angular/core';
import { FraudeApi } from '../api/fraude-api';
import { ErrorApi, type Rol } from '../api/tipos';
import { SesionService } from './sesion.service';

/** Roles que revisan señales; el ADMIN no, aunque además sea consejero. */
export const ROLES_VIGILANCIA: readonly Rol[] = ['CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'];

/**
 * Si la vigilancia antifraude (complemento de tuCasa) está encendida en el conjunto activo y
 * quien entra revisa señales. Apagada (o para quien no revisa señales), la API responde 404 y
 * nada de ella se muestra.
 */
@Injectable({ providedIn: 'root' })
export class VigilanciaService {
  private readonly api = inject(FraudeApi);
  private readonly sesion = inject(SesionService);

  private readonly estado = resource({
    params: () => {
      const conjuntoId = this.sesion.conjuntoActivoId();
      const roles = this.sesion.roles();
      // Solo quien podría revisar señales pregunta; el ADMIN nunca las ve.
      const revisa = ROLES_VIGILANCIA.some((r) => roles.has(r));
      return conjuntoId && revisa && !roles.has('ADMIN') ? { conjuntoId } : undefined;
    },
    loader: () => this.consultar(),
  });

  /** Encendida y con permiso para revisar señales en el conjunto activo. */
  readonly puedeRevisar = (): boolean => this.estado.hasValue() && this.estado.value() === true;

  async consultar(): Promise<boolean> {
    try {
      return (await this.api.disponibilidad()).puedeRevisar;
    } catch (error) {
      if (error instanceof ErrorApi && (error.estado === 404 || error.estado === 403)) return false;
      throw error;
    }
  }
}
