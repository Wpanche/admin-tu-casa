import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { SuscripcionesApi } from '../core/api/suscripciones-api';
import type { EstadoSuscripcion } from '../core/api/tipos';
import { SesionService } from '../core/sesion/sesion.service';

/** Aviso para la administración cuando la suscripción del conjunto está en mora o suspendida. */
@Component({
  selector: 'tc-aviso-suscripcion',
  imports: [MatButtonModule, MatIconModule, RouterLink],
  template: `
    @if (estado() === 'EN_MORA' || estado() === 'SUSPENDIDA') {
      <aside class="tc-alerta mb-3 flex flex-wrap items-center gap-3" role="alert">
        <mat-icon aria-hidden="true">warning</mat-icon>
        <p class="m-0 flex-1">
          @if (estado() === 'SUSPENDIDA') {
            <strong>Suscripción suspendida:</strong> la administración está en solo lectura hasta
            pagar la factura vencida.
          } @else {
            <strong>Suscripción en mora:</strong> hay una factura de tuCasa vencida. Si no se paga
            dentro del plazo de gracia, la administración quedará en solo lectura.
          }
        </p>
        <a mat-button routerLink="/suscripcion">Ver facturas</a>
      </aside>
    }
  `,
})
export class AvisoSuscripcion {
  private readonly api = inject(SuscripcionesApi);
  private readonly sesion = inject(SesionService);
  protected readonly estado = signal<EstadoSuscripcion | null>(null);
  private readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));

  constructor() {
    effect(() => {
      this.estado.set(null);
      if (this.sesion.conjuntoActivoId() && this.esAdmin()) void this.consultar();
    });
  }

  private async consultar(): Promise<void> {
    try {
      this.estado.set((await this.api.delConjunto()).estado);
    } catch {
      // Sin estado no se muestra el aviso; la pantalla de suscripción informa el error.
      this.estado.set(null);
    }
  }
}
