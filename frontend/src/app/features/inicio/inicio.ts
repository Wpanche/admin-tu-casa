import { DecimalPipe } from '@angular/common';
import { Component, effect, inject, signal } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { GestionApi } from '../../core/api/gestion-api';
import { PushApi } from '../../core/api/push-api';
import type { CoberturaPush, Conjunto, Tablero } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';

@Component({
  selector: 'tc-inicio',
  imports: [DecimalPipe, RouterLink, MatCardModule, MatProgressBarModule],
  template: `
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (conjunto(); as conjunto) {
      <h1 class="text-2xl">{{ conjunto.nombre }}</h1>
      @if (tablero(); as t) {
        <section aria-labelledby="indicadores" class="mb-6 max-w-5xl">
          <h2 id="indicadores" class="sr-only">Indicadores</h2>
          <ul class="m-0 grid list-none grid-cols-2 gap-3 p-0 sm:grid-cols-3 lg:grid-cols-5">
            <li>
              <a
                routerLink="/pqrs"
                class="block rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3 no-underline"
              >
                <span class="block text-sm">PQRS abiertas</span>
                <span class="block text-2xl font-medium">{{ t.pqrsAbiertas }}</span>
                @if (t.pqrsHorasPromedioRespuesta !== null) {
                  <span class="block text-sm"
                    >Primera respuesta: {{ t.pqrsHorasPromedioRespuesta | number: '1.0-1' }} h</span
                  >
                }
              </a>
            </li>
            <li class="rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3">
              <span class="block text-sm">Accesos de hoy</span>
              <span class="block text-2xl font-medium">{{ t.accesosHoy }}</span>
            </li>
            <li>
              <a
                routerLink="/zonas-comunes"
                class="block rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3 no-underline"
              >
                <span class="block text-sm">Reservas por aprobar</span>
                <span class="block text-2xl font-medium">{{ t.reservasPendientes }}</span>
              </a>
            </li>
            <li>
              <a
                routerLink="/convivencia"
                class="block rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3 no-underline"
              >
                <span class="block text-sm">Procesos de convivencia activos</span>
                <span class="block text-2xl font-medium">{{ t.procesosConvivenciaActivos }}</span>
              </a>
            </li>
            <li>
              <a
                routerLink="/mantenimientos"
                class="block rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3 no-underline"
              >
                <span class="block text-sm">Vencimientos</span>
                <span class="block text-sm" [class.tc-error]="t.polizasVencidas > 0"
                  >{{ t.polizasVencidas }} pólizas vencidas</span
                >
                <span class="block text-sm"
                  >{{ t.polizasPorVencer }} pólizas vencen en 30 días</span
                >
                <span class="block text-sm">{{ t.contratosPorVencer }} contratos por vencer</span>
                <span class="block text-sm" [class.tc-error]="t.mantenimientosVencidos > 0"
                  >{{ t.mantenimientosVencidos }} mantenimientos vencidos</span
                >
              </a>
            </li>
          </ul>
        </section>
      }
      <mat-card appearance="outlined" class="max-w-xl">
        <mat-card-content>
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt class="font-medium">NIT</dt>
            <dd class="m-0">{{ conjunto.nit }}</dd>
            <dt class="font-medium">Dirección</dt>
            <dd class="m-0">{{ conjunto.direccion }}, {{ conjunto.ciudad }}</dd>
            @if (conjunto.telefono) {
              <dt class="font-medium">Teléfono</dt>
              <dd class="m-0">{{ conjunto.telefono }}</dd>
            }
            @if (conjunto.emailAdministracion) {
              <dt class="font-medium">Administración</dt>
              <dd class="m-0">{{ conjunto.emailAdministracion }}</dd>
            }
          </dl>
        </mat-card-content>
      </mat-card>
      @if (cobertura(); as c) {
        <mat-card appearance="outlined" class="mt-4 max-w-xl">
          <mat-card-header>
            <mat-card-title>Notificaciones push</mat-card-title>
            <mat-card-subtitle
              >Residentes que reciben los avisos urgentes de portería</mat-card-subtitle
            >
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="m-0 text-2xl font-medium">{{ c.conPush }} de {{ c.total }}</p>
            @if (c.total > c.conPush) {
              <p class="m-0 text-sm">
                Quienes no las tienen activas reciben por correo los avisos que admiten espera; las
                visitas y llamadas solo las ven con la app abierta.
              </p>
            }
          </mat-card-content>
        </mat-card>
      }
      <h2 class="mt-6 text-lg">Tus roles en este conjunto</h2>
      <ul>
        @for (m of sesion.membresiasActivas(); track m.id) {
          <li>
            {{ nombreRol[m.rol] }}
            @if (m.unidad) {
              · {{ m.unidad }}
            }
          </li>
        }
      </ul>
    }
  `,
})
export class Inicio {
  protected readonly sesion = inject(SesionService);
  private readonly api = inject(ConjuntoApi);
  private readonly push = inject(PushApi);
  private readonly gestion = inject(GestionApi);

  protected readonly nombreRol = NOMBRE_ROL;
  protected readonly conjunto = signal<Conjunto | null>(null);
  protected readonly cobertura = signal<CoberturaPush | null>(null);
  protected readonly tablero = signal<Tablero | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    // Se recarga cuando el usuario cambia de conjunto en el selector.
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const esAdmin = this.sesion.tieneRol('ADMIN');
      const veTablero = this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL');
      const [conjunto, cobertura, tablero] = await Promise.all([
        this.api.conjunto(),
        esAdmin ? this.push.cobertura() : Promise.resolve(null),
        veTablero ? this.gestion.tablero() : Promise.resolve(null),
      ]);
      this.conjunto.set(conjunto);
      this.cobertura.set(cobertura);
      this.tablero.set(tablero);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
