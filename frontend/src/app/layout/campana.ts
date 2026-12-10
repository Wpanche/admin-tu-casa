import { Component, computed, DestroyRef, inject } from '@angular/core';
import { MatBadgeModule } from '@angular/material/badge';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Router, RouterLink } from '@angular/router';
import type { Notificacion } from '../core/api/tipos';
import {
  BandejaService,
  consultaDeRuta,
  rutaSinConsulta,
} from '../core/notificaciones/bandeja.service';

const FORMATO_RELATIVO = new Intl.RelativeTimeFormat('es-CO', { numeric: 'auto' });

/** «hace 5 minutos», «ayer», «hace 3 días»… */
export function haceCuanto(fecha: string, ahora = Date.now()): string {
  const segundos = Math.round((new Date(fecha).getTime() - ahora) / 1000);
  const abs = Math.abs(segundos);
  if (abs < 60) return 'hace un momento';
  if (abs < 3600) return FORMATO_RELATIVO.format(Math.round(segundos / 60), 'minute');
  if (abs < 86_400) return FORMATO_RELATIVO.format(Math.round(segundos / 3600), 'hour');
  if (abs < 2_592_000) return FORMATO_RELATIVO.format(Math.round(segundos / 86_400), 'day');
  return FORMATO_RELATIVO.format(Math.round(segundos / 2_592_000), 'month');
}

/**
 * Campana de la barra superior: avisos recientes de la persona y, arriba, los trámites del
 * conjunto que esperan su acción (PQRS por resolver, reservas por aprobar…).
 */
@Component({
  selector: 'tc-campana',
  imports: [
    MatBadgeModule,
    MatButtonModule,
    MatIconModule,
    MatMenuModule,
    MatTooltipModule,
    RouterLink,
  ],
  template: `
    <button
      mat-icon-button
      type="button"
      class="shrink-0"
      [matMenuTriggerFor]="panel"
      [attr.aria-label]="etiqueta()"
      [matTooltip]="etiqueta()"
      (menuOpened)="bandeja.refrescar()"
      [matBadge]="insignia()"
      [matBadgeHidden]="!insignia()"
      matBadgeSize="small"
      matBadgeColor="warn"
    >
      <mat-icon aria-hidden="true">{{
        insignia() ? 'notifications_active' : 'notifications'
      }}</mat-icon>
    </button>
    <mat-menu #panel="matMenu" class="tc-panel-campana" xPosition="before">
      <div class="tc-campana">
        @if (bandeja.pendientes().length > 0) {
          <h2 class="tc-campana-titulo">Por resolver</h2>
          @for (p of bandeja.pendientes(); track p.clave) {
            <a
              mat-menu-item
              [routerLink]="camino(p.ruta)"
              [queryParams]="consulta(p.ruta)"
              class="tc-pendiente"
            >
              <mat-icon aria-hidden="true">pending_actions</mat-icon>
              <span class="flex w-full items-center justify-between gap-4">
                {{ p.texto }}
                <span class="tc-cantidad">{{ p.cantidad }}</span>
              </span>
            </a>
          }
        }
        <div class="tc-campana-cabecera">
          <h2 class="tc-campana-titulo">Notificaciones</h2>
          @if (bandeja.sinLeer() > 0) {
            <button
              mat-button
              type="button"
              (click)="$event.stopPropagation(); bandeja.marcarTodas()"
            >
              Marcar todas como leídas
            </button>
          }
        </div>
        @for (n of bandeja.notificaciones(); track n.id) {
          <button
            mat-menu-item
            type="button"
            class="tc-notificacion"
            [class.tc-sin-leer]="!n.leida"
            (click)="abrir(n)"
          >
            <span class="tc-notificacion-texto">
              <span class="tc-notificacion-titulo">
                @if (!n.leida) {
                  <span class="tc-punto" aria-hidden="true"></span>
                  <span class="sr-only">Sin leer: </span>
                }
                {{ n.titulo }}
              </span>
              <span class="tc-notificacion-cuerpo">{{ n.cuerpo }}</span>
              <span class="tc-notificacion-fecha">{{ hace(n.creadaEn) }}</span>
            </span>
          </button>
        } @empty {
          <p class="tc-secundario m-0 px-4 py-3">No tienes notificaciones.</p>
        }
      </div>
    </mat-menu>
  `,
  styles: `
    .tc-campana {
      width: min(24rem, 90vw);
    }
    .tc-campana-cabecera {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding-inline-end: 0.5rem;
    }
    .tc-campana-titulo {
      margin: 0;
      padding: 0.75rem 1rem 0.25rem;
      font: var(--mat-sys-title-small);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-cantidad {
      min-width: 1.5rem;
      padding: 0 0.4rem;
      border-radius: 999px;
      text-align: center;
      font: var(--mat-sys-label-medium);
      background: var(--mat-sys-error-container);
      color: var(--mat-sys-on-error-container);
    }
    .tc-notificacion {
      height: auto;
      min-height: 3rem;
      padding-block: 0.5rem;
    }
    .tc-notificacion-texto {
      display: flex;
      flex-direction: column;
      gap: 0.125rem;
      white-space: normal;
    }
    .tc-notificacion-titulo {
      display: flex;
      align-items: center;
      gap: 0.4rem;
      font: var(--mat-sys-body-medium);
    }
    .tc-sin-leer .tc-notificacion-titulo {
      font-weight: 600;
    }
    .tc-punto {
      flex: none;
      width: 0.5rem;
      height: 0.5rem;
      border-radius: 50%;
      background: var(--mat-sys-primary);
    }
    .tc-notificacion-cuerpo {
      font: var(--mat-sys-body-small);
      color: var(--mat-sys-on-surface-variant);
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }
    .tc-notificacion-fecha {
      font: var(--mat-sys-label-small);
      color: var(--mat-sys-on-surface-variant);
    }
  `,
})
export class Campana {
  protected readonly bandeja = inject(BandejaService);
  private readonly router = inject(Router);

  /** Número del distintivo: avisos sin leer más trámites por resolver. */
  protected readonly insignia = computed(
    () => this.bandeja.sinLeer() + this.bandeja.totalPendientes(),
  );
  protected readonly etiqueta = computed(() => {
    const partes: string[] = [];
    const sinLeer = this.bandeja.sinLeer();
    const pendientes = this.bandeja.totalPendientes();
    if (sinLeer) partes.push(`${sinLeer} sin leer`);
    if (pendientes) partes.push(`${pendientes} por resolver`);
    return partes.length ? `Notificaciones: ${partes.join(', ')}` : 'Notificaciones';
  });

  constructor() {
    this.bandeja.iniciar(inject(DestroyRef));
  }

  protected readonly camino = rutaSinConsulta;
  protected readonly consulta = consultaDeRuta;

  protected hace(fecha: string): string {
    return haceCuanto(fecha);
  }

  protected abrir(n: Notificacion): void {
    void this.bandeja.marcarLeida(n);
    void this.router.navigateByUrl(n.ruta);
  }
}
