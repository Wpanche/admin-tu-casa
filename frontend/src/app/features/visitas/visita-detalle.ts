import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Router, RouterLink } from '@angular/router';
import type { Visita } from '../../core/api/tipos';
import { VisitasApi } from '../../core/api/visitas-api';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_VISITA } from '../../shared/etiquetas';

/**
 * Visita abierta desde una notificación. Si el residente tocó "Aprobar" o "Rechazar" en la
 * notificación (`?accion=`), la respuesta se envía de inmediato.
 */
@Component({
  selector: 'tc-visita-detalle',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule, RouterLink],
  template: `
    <h1 class="text-2xl">Visita</h1>
    @if (ocupado()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (visita(); as v) {
      <mat-card appearance="outlined" class="max-w-xl">
        <mat-card-header>
          <mat-card-title>{{ v.nombreVisitante ?? 'Datos anonimizados' }}</mat-card-title>
          <mat-card-subtitle>{{ v.unidadEtiqueta }} · {{ estados[v.estado] }}</mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-2">
          @if (v.documentoVisitante) {
            <p class="m-0">Documento: {{ v.documentoVisitante }}</p>
          }
          @if (v.placaVehiculo) {
            <p class="m-0">Vehículo: {{ v.placaVehiculo }}</p>
          }
          @if (v.origen === 'EN_PORTERIA') {
            <p class="m-0">Llegó a portería sin autorización previa.</p>
            @if (v.estado === 'ESPERANDO_RESIDENTE') {
              <p class="m-0">Puedes responder hasta las {{ v.fechaFin | date: 'HH:mm' }}.</p>
            }
          } @else {
            <p class="m-0">Vigencia: {{ v.fechaInicio | date: 'dd/MM HH:mm' }} – {{ v.fechaFin | date: 'dd/MM HH:mm' }}</p>
          }
        </mat-card-content>
        @if (v.estado === 'ESPERANDO_RESIDENTE') {
          <mat-card-actions>
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="responder(true)">Aprobar ingreso</button>
            <button mat-button type="button" [disabled]="ocupado()" (click)="responder(false)">Rechazar</button>
          </mat-card-actions>
        }
      </mat-card>
    }
    <p class="mt-4"><a routerLink="/visitas" class="underline">Ver mis visitas</a></p>
  `,
})
export class VisitaDetalle {
  readonly visitaId = input.required<string>();
  /** Acción elegida en la notificación: `aprobar` o `rechazar`. */
  readonly accion = input<string>();

  private readonly api = inject(VisitasApi);
  private readonly router = inject(Router);
  protected readonly estados = NOMBRE_ESTADO_VISITA;
  protected readonly visita = signal<Visita | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      const id = this.visitaId();
      const accion = this.accion();
      untracked(() => void this.iniciar(id, accion));
    });
  }

  private async iniciar(id: string, accion: string | undefined): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const visita = await this.api.obtener(id);
      this.visita.set(visita);
      if (visita.estado === 'ESPERANDO_RESIDENTE' && (accion === 'aprobar' || accion === 'rechazar')) {
        this.visita.set(await this.api.responder(id, accion === 'aprobar'));
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
      // La acción no se repite al recargar la página.
      if (accion) void this.router.navigate([], { queryParams: {}, replaceUrl: true });
    }
  }

  protected async responder(aprobar: boolean): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.visita.set(await this.api.responder(this.visitaId(), aprobar));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
