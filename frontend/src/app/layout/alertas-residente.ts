import { Component, computed, DestroyRef, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { LlamadasApi } from '../core/api/llamadas-api';
import type { Llamada, Visita } from '../core/api/tipos';
import { VisitasApi } from '../core/api/visitas-api';
import { SesionService } from '../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../shared/errores';

/** Cada cuánto se consulta si hay visitantes o llamadas esperando, con la app abierta. */
const INTERVALO_MS = 8000;

/**
 * Avisos urgentes del residente con la app abierta: visitantes esperando aprobación en portería y
 * llamadas entrantes. Complementa el push, que llega aunque la app esté cerrada.
 */
@Component({
  selector: 'tc-alertas-residente',
  imports: [MatButtonModule, MatIconModule],
  template: `
    @for (l of llamadas(); track l.id) {
      <aside class="tc-alerta mb-3 flex flex-wrap items-center gap-3" role="alert">
        <mat-icon aria-hidden="true">ring_volume</mat-icon>
        <p class="m-0 flex-1"><strong>Portería te está llamando</strong> · {{ l.unidadEtiqueta }}</p>
        <button mat-flat-button type="button" (click)="contestar(l)">Contestar</button>
        <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(l)">Rechazar</button>
      </aside>
    }
    @for (v of visitas(); track v.id) {
      <aside class="tc-alerta mb-3 flex flex-wrap items-center gap-3" role="alert">
        <mat-icon aria-hidden="true">person_pin_circle</mat-icon>
        <p class="m-0 flex-1">
          <strong>{{ v.nombreVisitante }}</strong> te espera en portería ({{ v.unidadEtiqueta }})
          @if (v.placaVehiculo) {
            · vehículo {{ v.placaVehiculo }}
          }
        </p>
        <button mat-flat-button type="button" [disabled]="ocupado()" (click)="responder(v, true)">Aprobar</button>
        <button mat-button type="button" [disabled]="ocupado()" (click)="responder(v, false)">Rechazar</button>
      </aside>
    }
  `,
})
export class AlertasResidente {
  private readonly visitasApi = inject(VisitasApi);
  private readonly llamadasApi = inject(LlamadasApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly visitas = signal<Visita[]>([]);
  protected readonly llamadas = signal<Llamada[]>([]);
  protected readonly ocupado = signal(false);
  private readonly esResidente = computed(() => this.sesion.tieneRol('RESIDENT'));
  private temporizador: ReturnType<typeof setInterval> | null = null;

  constructor() {
    const alCambiarVisibilidad = (): void => {
      if (document.visibilityState === 'visible') void this.consultar();
    };
    document.addEventListener('visibilitychange', alCambiarVisibilidad);
    effect(() => {
      this.detener();
      this.visitas.set([]);
      this.llamadas.set([]);
      if (this.sesion.conjuntoActivoId() && this.esResidente()) {
        void this.consultar();
        this.temporizador = setInterval(() => void this.consultar(), INTERVALO_MS);
      }
    });
    inject(DestroyRef).onDestroy(() => {
      this.detener();
      document.removeEventListener('visibilitychange', alCambiarVisibilidad);
    });
  }

  private detener(): void {
    if (this.temporizador !== null) clearInterval(this.temporizador);
    this.temporizador = null;
  }

  private async consultar(): Promise<void> {
    if (document.visibilityState !== 'visible' || !this.esResidente()) return;
    try {
      const [visitas, llamadas] = await Promise.all([this.visitasApi.enPorteria(), this.llamadasApi.entrantes()]);
      this.visitas.set(visitas);
      this.llamadas.set(llamadas);
    } catch {
      // Un fallo de red puntual no se muestra: la próxima consulta lo reintenta.
    }
  }

  protected async responder(visita: Visita, aprobar: boolean): Promise<void> {
    await this.ejecutar(async () => {
      await this.visitasApi.responder(visita.id, aprobar);
      this.avisos.open(aprobar ? 'Ingreso aprobado.' : 'Ingreso rechazado.', 'Cerrar', { duration: 4000 });
    });
  }

  protected contestar(llamada: Llamada): void {
    void this.router.navigate(['/llamadas', llamada.id], { queryParams: { accion: 'contestar' } });
  }

  protected async rechazar(llamada: Llamada): Promise<void> {
    await this.ejecutar(() => this.llamadasApi.rechazar(llamada.id).then(() => undefined));
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
      await this.consultar();
    }
  }
}
