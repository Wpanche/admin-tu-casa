import { inject, Injectable, resource } from '@angular/core';
import { ComercioApi } from '../api/comercio-api';
import type { DisponibilidadComercio } from '../api/tipos';
import { SesionService } from './sesion.service';

const NADA: DisponibilidadComercio = {
  emprendimientos: false,
  tiendas: false,
  ocultaTarjeta: false,
};

/**
 * Qué del comercio vecinal existe para quien entra al conjunto activo: «Tiendas cerca» (solo
 * residentes de un conjunto ubicado) y «Emprendimientos» (si el consejo encendió la sección).
 * Si la consulta falla, no se muestra nada: el comercio nunca estorba al resto de la app.
 */
@Injectable({ providedIn: 'root' })
export class ComercioService {
  private readonly api = inject(ComercioApi);
  private readonly sesion = inject(SesionService);

  private readonly estado = resource({
    params: () => {
      const conjuntoId = this.sesion.conjuntoActivoId();
      return conjuntoId ? { conjuntoId, roles: this.sesion.roles() } : undefined;
    },
    loader: () => this.consultar(),
  });

  readonly disponibilidad = (): DisponibilidadComercio =>
    this.estado.hasValue() ? this.estado.value() : NADA;

  /** Vuelve a consultar, p. ej. tras ocultar o mostrar la tarjeta del inicio. */
  recargar(): void {
    this.estado.reload();
  }

  async consultar(): Promise<DisponibilidadComercio> {
    try {
      return await this.api.disponibilidad();
    } catch {
      return NADA;
    }
  }
}
