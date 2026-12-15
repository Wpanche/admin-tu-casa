import { DOCUMENT } from '@angular/common';
import { DestroyRef, effect, inject, Injectable, untracked } from '@angular/core';
import { ConjuntoApi } from '../api/conjunto-api';
import type { Conjunto } from '../api/tipos';
import { SesionService } from '../sesion/sesion.service';
import { acentoPortal, variablesAcento } from '../tema/color-portal';

const VARIABLES = [
  '--mat-sys-primary',
  '--mat-sys-on-primary',
  '--mat-sys-primary-container',
  '--mat-sys-on-primary-container',
] as const;

/**
 * Color del conjunto activo como acento del portal, si la administración lo pidió en su página
 * pública («Usar el color del conjunto en el portal de residentes»). Se pone en `<html>` para
 * que lo tomen también los diálogos y menús (viven fuera del marco). Sin color, sin permiso o sin
 * contraste suficiente, el portal conserva el verde de tuCasa.
 */
@Injectable({ providedIn: 'root' })
export class ColorPortalService {
  private readonly api = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly raiz = inject(DOCUMENT).documentElement;
  private consulta = 0;

  constructor() {
    effect(() => {
      const conjunto = this.sesion.conjuntoActivoId();
      untracked(() => void (conjunto ? this.recargar() : this.aplicar(null)));
    });
    inject(DestroyRef).onDestroy(() => this.aplicar(null));
  }

  /** Vuelve a leer el conjunto (p. ej. después de guardar la página pública). */
  async recargar(): Promise<void> {
    const consulta = ++this.consulta;
    try {
      const conjunto = await this.api.conjunto();
      if (consulta === this.consulta) this.aplicar(conjunto);
    } catch {
      // Sin datos del conjunto se queda el color de tuCasa; no interrumpe el trabajo.
      if (consulta === this.consulta) this.aplicar(null);
    }
  }

  private aplicar(conjunto: Conjunto | null): void {
    const acento = conjunto?.usarColorEnPortal ? acentoPortal(conjunto.colorPrincipal) : null;
    if (!acento) {
      for (const variable of VARIABLES) this.raiz.style.removeProperty(variable);
      delete this.raiz.dataset['colorConjunto'];
      return;
    }
    for (const [variable, valor] of Object.entries(variablesAcento(acento))) {
      this.raiz.style.setProperty(variable, valor);
    }
    // Marca para estilos o pruebas: el portal lleva el color del conjunto.
    this.raiz.dataset['colorConjunto'] = conjunto?.colorPrincipal ?? '';
  }
}
