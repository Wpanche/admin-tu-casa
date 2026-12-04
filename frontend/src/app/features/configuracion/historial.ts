import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { EstadoSolicitud, Solicitud } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_SOLICITUD, NOMBRE_TIPO_SOLICITUD } from '../../shared/etiquetas';
import { DetalleSolicitud } from './detalle-solicitud';
import { Vacio } from '../../shared/vacio';

/** Solicitudes de cambio del conjunto, filtrables por estado, con su detalle. */
@Component({
  selector: 'tc-historial',
  imports: [DatePipe, MatButtonModule, MatFormFieldModule, MatSelectModule, MatProgressBarModule, DetalleSolicitud, Vacio],
  template: `
    <mat-form-field class="mt-4 w-56">
      <mat-label>Estado</mat-label>
      <mat-select [value]="estado()" (valueChange)="estado.set($event)">
        <mat-option [value]="null">Todos</mat-option>
        @for (e of listaEstados; track e[0]) {
          <mat-option [value]="e[0]">{{ e[1] }}</mat-option>
        }
      </mat-select>
    </mat-form-field>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && solicitudes().length === 0) {
      <tc-vacio icono="history">No hay solicitudes.</tc-vacio>
    }
    <div class="flex flex-col gap-3 lg:flex-row">
      <ul class="m-0 list-none p-0 lg:w-96">
        @for (s of solicitudes(); track s.id) {
          <li>
            <button
              mat-button
              type="button"
              class="w-full !justify-start text-left"
              [attr.aria-current]="seleccionada()?.id === s.id"
              (click)="seleccionada.set(s)"
            >
              {{ s.creadaEn | date: 'dd/MM/yyyy' }} · {{ estados[s.estado] }} · {{ s.motivo }}
              <span class="block text-sm opacity-70">{{ tipos[s.tipo] }}</span>
            </button>
          </li>
        }
      </ul>
      @if (seleccionada(); as s) {
        <tc-detalle-solicitud class="flex-1" [solicitud]="s" (actualizada)="actualizada($event)" />
      }
    </div>
  `,
})
export class Historial {
  /** Estado inicial del filtro (el consejo empieza por las pendientes). */
  readonly estadoInicial = input<EstadoSolicitud | null>(null);
  /** Cambia cuando la configuración se recarga, para refrescar la lista. */
  readonly version = input(0);

  private readonly api = inject(ConfiguracionApi);

  protected readonly estados = NOMBRE_ESTADO_SOLICITUD;
  protected readonly tipos = NOMBRE_TIPO_SOLICITUD;
  protected readonly listaEstados = Object.entries(NOMBRE_ESTADO_SOLICITUD) as [EstadoSolicitud, string][];
  protected readonly estado = signal<EstadoSolicitud | null>(null);
  protected readonly solicitudes = signal<Solicitud[]>([]);
  protected readonly seleccionada = signal<Solicitud | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => this.estado.set(this.estadoInicial()));
    effect(() => {
      this.version();
      void this.cargar(this.estado());
    });
  }

  private async cargar(estado: EstadoSolicitud | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const solicitudes = await this.api.solicitudes(estado ?? undefined);
      this.solicitudes.set(solicitudes);
      const actual = this.seleccionada();
      this.seleccionada.set(solicitudes.find((s) => s.id === actual?.id) ?? solicitudes[0] ?? null);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async actualizada(solicitud: Solicitud): Promise<void> {
    this.seleccionada.set(solicitud);
    await this.cargar(this.estado());
  }
}
