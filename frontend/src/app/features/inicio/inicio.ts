import { DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { GestionApi } from '../../core/api/gestion-api';
import { PushApi } from '../../core/api/push-api';
import type { CoberturaPush, Conjunto, Tablero } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import { contar } from '../../shared/formato';
import { claseGrupo, MENU_CONJUNTO } from '../../layout/navegacion';

/** Grupos del menú que se ofrecen como accesos rápidos en el inicio. */
const GRUPOS_RAPIDOS = new Set(['Mi hogar', 'Operación']);

@Component({
  selector: 'tc-inicio',
  imports: [DecimalPipe, RouterLink, MatButtonModule, MatCardModule, MatIconModule, MatProgressBarModule],
  styles: `
    .tc-indicador {
      display: flex;
      flex-direction: column;
      gap: 0.125rem;
      height: 100%;
      box-sizing: border-box;
      padding: 0.75rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 12px;
      background: var(--mat-sys-surface-container-lowest);
      color: inherit;
      text-decoration: none;
    }

    a.tc-indicador:hover {
      border-color: var(--mat-sys-outline);
      background: var(--mat-sys-surface-container-high);
    }

    .tc-bienvenida {
      padding: 1rem 1.25rem;
      border-radius: 16px;
      border: 1px solid color-mix(in oklab, var(--mat-sys-primary) 30%, transparent);
      background: color-mix(in oklab, var(--mat-sys-primary) 10%, var(--mat-sys-surface-container-lowest));

      h1 {
        color: var(--mat-sys-primary);
      }
    }

    .tc-urgente {
      background: var(--mat-sys-error-container);
      color: var(--mat-sys-on-error-container);
    }

    .tc-atajo {
      flex-direction: row;
      align-items: center;
      gap: 0.75rem;
    }

    .tc-cifra {
      font: var(--mat-sys-headline-medium);
      font-variant-numeric: tabular-nums;
    }
  `,
  template: `
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando el inicio" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">
        {{ error() }}
        <button mat-button type="button" (click)="cargar()">Reintentar</button>
      </p>
    }
    @if (conjunto(); as conjunto) {
      <header class="tc-bienvenida mb-4">
        <p class="m-0 font-medium">{{ saludo() }}</p>
        <h1 class="tc-titulo-pagina !m-0">{{ conjunto.nombre }}</h1>
        <p class="tc-secundario m-0">{{ hoy }}</p>
      </header>
      @if (tablero(); as t) {
        <section aria-labelledby="indicadores" class="mb-6 max-w-5xl">
          <h2 id="indicadores" class="sr-only">Indicadores</h2>
          <ul class="m-0 grid list-none grid-cols-1 gap-3 p-0 min-[360px]:grid-cols-2 sm:grid-cols-3 lg:grid-cols-5">
            <li>
              <a routerLink="/pqrs" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"><mat-icon>support_agent</mat-icon></span>
                  <span class="tc-secundario">PQRS abiertas</span>
                </span>
                <span class="tc-cifra">{{ t.pqrsAbiertas }}</span>
                @if (t.pqrsHorasPromedioRespuesta !== null) {
                  <span class="tc-secundario"
                    >Primera respuesta: {{ t.pqrsHorasPromedioRespuesta | number: '1.0-1' }} h</span
                  >
                }
              </a>
            </li>
            <li class="tc-indicador">
              <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-operacion" aria-hidden="true"><mat-icon>login</mat-icon></span>
                  <span class="tc-secundario">Accesos de hoy</span>
                </span>
              <span class="tc-cifra">{{ t.accesosHoy }}</span>
            </li>
            <li>
              <a routerLink="/zonas-comunes" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"><mat-icon>event_available</mat-icon></span>
                  <span class="tc-secundario">Reservas por aprobar</span>
                </span>
                <span class="tc-cifra">{{ t.reservasPendientes }}</span>
              </a>
            </li>
            <li>
              <a routerLink="/convivencia" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"><mat-icon>balance</mat-icon></span>
                  <span class="tc-secundario">Procesos de convivencia activos</span>
                </span>
                <span class="tc-cifra">{{ t.procesosConvivenciaActivos }}</span>
              </a>
            </li>
            <li>
              <a routerLink="/mantenimientos" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-administracion" [class.tc-urgente]="urgentes(t) > 0" aria-hidden="true"><mat-icon>event_busy</mat-icon></span>
                  <span class="tc-secundario">Vencimientos</span>
                </span>
                <span class="tc-cifra" [class.tc-error]="urgentes(t) > 0">{{ vencimientos(t) }}</span>
                @if (t.polizasVencidas > 0) {
                  <span class="tc-error text-sm">{{
                    contar(t.polizasVencidas, 'póliza vencida', 'pólizas vencidas')
                  }}</span>
                }
                @if (t.mantenimientosVencidos > 0) {
                  <span class="tc-error text-sm">{{
                    contar(t.mantenimientosVencidos, 'mantenimiento vencido', 'mantenimientos vencidos')
                  }}</span>
                }
                @if (t.polizasPorVencer > 0) {
                  <span class="tc-secundario">{{
                    contar(t.polizasPorVencer, 'póliza vence en 30 días', 'pólizas vencen en 30 días')
                  }}</span>
                }
                @if (t.contratosPorVencer > 0) {
                  <span class="tc-secundario">{{
                    contar(t.contratosPorVencer, 'contrato por vencer', 'contratos por vencer')
                  }}</span>
                }
                @if (vencimientos(t) === 0) {
                  <span class="tc-secundario">Todo al día</span>
                }
              </a>
            </li>
          </ul>
        </section>
      }
      @if (accesos().length > 0) {
        <nav aria-labelledby="accesos-rapidos" class="mb-6 max-w-5xl">
          <h2 id="accesos-rapidos" class="tc-titulo-seccion">Accesos rápidos</h2>
          <ul class="m-0 grid list-none grid-cols-1 gap-3 p-0 min-[360px]:grid-cols-2 sm:grid-cols-3">
            @for (a of accesos(); track a.ruta) {
              <li>
                <a [routerLink]="a.ruta" class="tc-indicador tc-atajo">
                  <span class="tc-icono-grupo" [class]="claseGrupo(a.grupo)" aria-hidden="true">
                    <mat-icon>{{ a.icono }}</mat-icon>
                  </span>
                  <span class="font-medium">{{ a.texto }}</span>
                </a>
              </li>
            }
          </ul>
        </nav>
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
      <h2 class="tc-titulo-seccion pt-6">Tus roles en este conjunto</h2>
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
  protected readonly contar = contar;
  protected readonly claseGrupo = claseGrupo;
  protected readonly hoy = new Intl.DateTimeFormat('es-CO', { dateStyle: 'full' }).format(new Date());
  /** Saludo según la hora local y el primer nombre del usuario. */
  protected readonly saludo = computed(() => {
    const hora = new Date().getHours();
    const momento = hora < 12 ? 'Buenos días' : hora < 19 ? 'Buenas tardes' : 'Buenas noches';
    const nombre = this.sesion.perfil()?.usuario?.nombreCompleto?.split(' ')[0];
    return nombre ? `${momento}, ${nombre}` : momento;
  });
  /** Atajos a las pantallas diarias que el usuario tiene permitidas (las mismas del menú). */
  protected readonly accesos = computed(() => {
    const roles = this.sesion.roles();
    return MENU_CONJUNTO.filter(
      (e) =>
        e.grupo !== undefined &&
        GRUPOS_RAPIDOS.has(e.grupo) &&
        e.roles.some((r) => roles.has(r)) &&
        !e.excluir?.some((r) => roles.has(r)),
    );
  });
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

  protected vencimientos(t: Tablero): number {
    return t.polizasVencidas + t.mantenimientosVencidos + t.polizasPorVencer + t.contratosPorVencer;
  }

  protected urgentes(t: Tablero): number {
    return t.polizasVencidas + t.mantenimientosVencidos;
  }

  protected async cargar(): Promise<void> {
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
