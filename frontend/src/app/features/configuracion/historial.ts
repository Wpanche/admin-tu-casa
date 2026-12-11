import { DatePipe } from '@angular/common';
import { Component, DestroyRef, effect, inject, input, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { EstadoSolicitud, Solicitud } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_SOLICITUD, NOMBRE_TIPO_SOLICITUD } from '../../shared/etiquetas';
import { DetalleSolicitud } from './detalle-solicitud';
import { Vacio } from '../../shared/vacio';
import { tiempoRestante } from '../../shared/tiempo-restante';

/** Solicitudes de cambio del conjunto, filtrables por estado, con su detalle. */
@Component({
  selector: 'tc-historial',
  imports: [
    DatePipe,
    MatIconModule,
    MatFormFieldModule,
    MatSelectModule,
    MatProgressBarModule,
    DetalleSolicitud,
    Vacio,
  ],
  styles: `
    .tc-historial {
      display: grid;
      gap: 1rem;
      align-items: start;
    }
    @media (min-width: 1280px) {
      .tc-historial:not(.tc-historial-una) {
        grid-template-columns: 18rem minmax(0, 1fr);
      }
    }
    .tc-historial-lista {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-historial-item {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 0.25rem;
      width: 100%;
      padding: 0.75rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-surface-container-lowest);
      color: inherit;
      font: inherit;
      text-align: start;
      cursor: pointer;
    }
    .tc-historial-item:hover {
      background: var(--mat-sys-surface-container-low);
    }
    .tc-historial-item:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    .tc-historial-activa {
      border: 2px solid var(--mat-sys-primary);
      background: var(--mat-sys-surface-container-low);
    }
    .tc-icono-chico {
      width: 1rem;
      height: 1rem;
      font-size: 1rem;
    }
    .tc-historial-motivo {
      display: -webkit-box;
      -webkit-box-orient: vertical;
      -webkit-line-clamp: 3;
      overflow: hidden;
      font: var(--mat-sys-title-small);
      line-height: 1.4;
    }
  `,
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
    <div class="tc-historial" [class.tc-historial-una]="solicitudes().length === 1">
      @if (solicitudes().length > 1) {
        <ul class="tc-historial-lista" aria-label="Solicitudes">
          @for (s of solicitudes(); track s.id) {
            <li>
              <button
                type="button"
                class="tc-historial-item"
                [class.tc-historial-activa]="seleccionada()?.id === s.id"
                [attr.aria-current]="seleccionada()?.id === s.id ? 'true' : null"
                (click)="seleccionada.set(s)"
              >
                <span class="flex flex-wrap items-center gap-2 text-sm">
                  <span class="tc-pastilla" [class]="clase(s)">{{ estados[s.estado] }}</span>
                  <span class="tc-secundario">{{ s.creadaEn | date: 'd MMM yyyy' }}</span>
                </span>
                <span class="tc-historial-motivo">{{ s.motivo }}</span>
                <span class="tc-secundario text-sm">{{ tipos[s.tipo] }}</span>
                @if (s.estado === 'PENDIENTE' && s.expiraEn) {
                  <span class="flex items-center gap-1 text-sm">
                    <mat-icon class="tc-icono-chico" aria-hidden="true">timer</mat-icon>
                    Quedan {{ restante(s.expiraEn) }}
                  </span>
                }
              </button>
            </li>
          }
        </ul>
      }
      @if (seleccionada(); as s) {
        <tc-detalle-solicitud [solicitud]="s" (actualizada)="actualizada($event)" />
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
  protected readonly listaEstados = Object.entries(NOMBRE_ESTADO_SOLICITUD) as [
    EstadoSolicitud,
    string,
  ][];
  protected readonly estado = signal<EstadoSolicitud | null>(null);
  protected readonly solicitudes = signal<Solicitud[]>([]);
  protected readonly seleccionada = signal<Solicitud | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    const reloj = setInterval(() => this.ahora.set(Date.now()), 30_000);
    inject(DestroyRef).onDestroy(() => clearInterval(reloj));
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

  private readonly ahora = signal(Date.now());

  protected restante(expira: string): string {
    return tiempoRestante(new Date(expira).getTime() - this.ahora(), true);
  }

  protected clase(s: Solicitud): string {
    if (s.estado === 'APROBADA') return 'tc-pastilla tc-ok';
    if (s.estado === 'RECHAZADA') return 'tc-pastilla tc-mal';
    if (s.estado === 'PENDIENTE') return 'tc-pastilla tc-espera';
    return 'tc-pastilla';
  }

  protected async actualizada(solicitud: Solicitud): Promise<void> {
    this.seleccionada.set(solicitud);
    await this.cargar(this.estado());
  }
}
