import { DestroyRef, effect, inject, Injectable, signal, untracked } from '@angular/core';
import { ConjuntoApi } from '../api/conjunto-api';
import { SesionService } from '../sesion/sesion.service';

/**
 * Logo del conjunto activo para el portal (barra superior y configuración). El API pide sesión,
 * así que la imagen se descarga y se muestra desde una URL local (`blob:`); el navegador la
 * revalida con la ETag, sin volver a bajarla si no cambió.
 */
@Injectable({ providedIn: 'root' })
export class LogoConjuntoService {
  private readonly api = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);

  /** URL local del logo, o `null` si el conjunto no tiene (o aún no cargó). */
  readonly url = signal<string | null>(null);
  private consulta = 0;

  constructor() {
    effect(() => {
      const conjunto = this.sesion.conjuntoActivoId();
      untracked(() => void (conjunto ? this.recargar() : this.poner(null)));
    });
    inject(DestroyRef).onDestroy(() => this.poner(null));
  }

  async recargar(): Promise<void> {
    const consulta = ++this.consulta;
    try {
      const imagen = await this.api.logo();
      // Si cambió el conjunto mientras tanto, gana la consulta más reciente.
      if (consulta === this.consulta) this.poner(imagen);
    } catch {
      // Sin logo la barra muestra el ícono de siempre; no interrumpe el trabajo.
    }
  }

  private poner(imagen: Blob | null): void {
    const anterior = this.url();
    if (anterior) URL.revokeObjectURL(anterior);
    this.url.set(imagen ? URL.createObjectURL(imagen) : null);
  }
}
