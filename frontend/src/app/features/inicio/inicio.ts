import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { GestionApi } from '../../core/api/gestion-api';
import { NotificacionesApi } from '../../core/api/notificaciones-api';
import { PushApi } from '../../core/api/push-api';
import type { CoberturaPush, Conjunto, Novedad, Tablero, TipoNovedad } from '../../core/api/tipos';
import {
  BandejaService,
  consultaDeRuta,
  rutaSinConsulta,
} from '../../core/notificaciones/bandeja.service';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import { contar, porcentaje } from '../../shared/formato';
import { claseGrupo, MENU_CONJUNTO } from '../../layout/navegacion';
import { TarjetaPublicidad } from '../comercio/tarjeta-publicidad';

/** Grupos del menú que se ofrecen como accesos rápidos en el inicio. */
const GRUPOS_RAPIDOS = new Set(['Mi hogar', 'Operación']);

const ICONO_NOVEDAD: Record<TipoNovedad, string> = {
  COMUNICADO: 'campaign',
  ASAMBLEA: 'groups',
  POSTULACION_CONSEJO: 'how_to_reg',
  ACTA: 'description',
  CONSEJO: 'diversity_3',
};

@Component({
  selector: 'tc-inicio',
  imports: [
    DatePipe,
    DecimalPipe,
    RouterLink,
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatProgressBarModule,
    TarjetaPublicidad,
  ],
  styles: `
    /* Ajustes rápidos de esta pantalla. */
    :host {
      --tc-indicador-ancho-min: 9rem;
      --tc-atajo-ancho-min: 13rem;
    }

    /* Grillas fluidas: tantas columnas como quepan en el espacio real (con o sin menú
       lateral), sin depender del ancho de la ventana. */
    .tc-grilla {
      display: grid;
      gap: 0.75rem;
      margin: 0;
      padding: 0;
      list-style: none;
      grid-template-columns: repeat(
        auto-fit,
        minmax(min(100%, var(--tc-indicador-ancho-min)), 1fr)
      );
    }

    .tc-grilla-atajos {
      grid-template-columns: repeat(auto-fill, minmax(min(100%, var(--tc-atajo-ancho-min)), 1fr));
    }

    .tc-indicador {
      display: flex;
      flex-direction: column;
      gap: 0.125rem;
      height: 100%;
      box-sizing: border-box;
      padding: 0.875rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-surface-container-lowest);
      box-shadow: var(--tc-sombra-1);
      color: inherit;
      text-decoration: none;
      transition:
        transform var(--tc-duracion-corta) var(--tc-curva),
        box-shadow var(--tc-duracion-corta) var(--tc-curva),
        border-color var(--tc-duracion-corta) var(--tc-curva);
    }

    /* Las tarjetas que llevan a otra pantalla se levantan al pasar el puntero. */
    a.tc-indicador:hover {
      border-color: var(--mat-sys-outline);
      box-shadow: var(--tc-sombra-2);
    }

    a.tc-indicador:active {
      box-shadow: var(--tc-sombra-1);
    }

    a.tc-indicador:focus-visible {
      outline: 3px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }

    @media (prefers-reduced-motion: no-preference) {
      a.tc-indicador:hover {
        transform: translateY(var(--tc-elevacion-hover));
      }

      a.tc-indicador:active {
        transform: none;
      }

      /* El ícono del acceso rápido acompaña el gesto. */
      .tc-atajo .tc-icono-grupo {
        transition: transform var(--tc-duracion-corta) var(--tc-curva);
      }

      .tc-atajo:hover .tc-icono-grupo {
        transform: scale(1.08);
      }
    }

    .tc-bienvenida {
      container-type: inline-size;
      padding: 1.625rem 1.75rem;
      border-radius: var(--tc-radio-xl);
      border: 1px solid rgba(127, 211, 162, 0.22);
      box-shadow: var(--tc-sombra-2);
      color: #f6f4ee;
      background:
        radial-gradient(circle at 96% 8%, rgba(230, 179, 125, 0.24), transparent 46%),
        radial-gradient(circle at 8% 100%, rgba(127, 211, 162, 0.2), transparent 52%),
        linear-gradient(122deg, #112a1d 0%, #173b28 60%, #1d4932 100%);
      h1 { color: #ffffff; font-size: var(--tc-titulo-bienvenida); line-height: 1.14; }
    }
    .tc-bienvenida-saludo { margin: 0 0 0.25rem; font: var(--mat-sys-label-large); font-weight: 600; color: #9de0b9; }
    .tc-bienvenida-contenido { display: grid; gap: 0.25rem; }
    .tc-bienvenida-fecha { display: inline-flex; align-items: center; gap: 0.35rem; width: fit-content; margin-top: 0.4rem; padding: 0.3rem 0.8rem; border: 1px solid rgba(255, 255, 255, 0.16); border-radius: 999px; background: rgba(255, 255, 255, 0.1); color: #eef5f0; font-size: 0.8125rem; text-transform: capitalize; }
    @container (min-width: 38rem) {
      .tc-bienvenida-contenido { grid-template-columns: 1fr auto; align-items: end; column-gap: 1.5rem; }
      .tc-bienvenida-fecha { grid-column: 2; grid-row: 1 / span 2; margin-top: 0; align-self: center; }
    }

    .tc-urgente { background: var(--mat-sys-error-container); color: var(--mat-sys-on-error-container); }
    .tc-atajo { flex-direction: row; align-items: center; gap: 0.75rem; }
    .tc-cifra { font: var(--mat-sys-headline-medium); font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; margin-top: 0.25rem; }
    .tc-lista-inicio { display: grid; gap: 0.5rem; margin: 0; padding: 0; list-style: none; }
    .tc-fila-inicio { display: flex; align-items: center; gap: 0.75rem; padding: 0.75rem 1rem; border: 1px solid var(--mat-sys-outline-variant); border-radius: 0.75rem; background: var(--mat-sys-surface-container-lowest); color: inherit; text-decoration: none; }
    a.tc-fila-inicio[href]:hover { background: var(--mat-sys-surface-container-low); }
    a.tc-fila-inicio[href]:focus-visible { outline: 2px solid var(--mat-sys-primary); outline-offset: 2px; }
    .tc-fila-inicio.tc-destacada { border-color: var(--mat-sys-primary); border-inline-start-width: 4px; background: var(--mat-sys-surface-container-low); }
    .tc-fila-inicio > .mat-icon { flex: none; color: var(--mat-sys-primary); }
    .tc-fila-texto { display: grid; flex: 1; min-width: 0; }
    .tc-cantidad-inicio { min-width: 1.75rem; padding: 0.125rem 0.5rem; border-radius: 999px; background: var(--mat-sys-primary); color: var(--mat-sys-on-primary); font: var(--mat-sys-label-large); font-variant-numeric: tabular-nums; text-align: center; }
    .tc-fecha-inicio { flex: none; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .tc-indicador-rotulo { font: var(--mat-sys-title-small); color: var(--mat-sys-on-surface-variant); }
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
      <header class="tc-bienvenida mb-6 max-w-5xl">
        <div class="tc-bienvenida-contenido">
          <p class="tc-bienvenida-saludo">{{ saludo() }}</p>
          <h1 class="tc-titulo-pagina !m-0">{{ conjunto.nombre }}</h1>
          <p class="tc-bienvenida-fecha m-0">
            <mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base text-[#7fd3a2]">calendar_today</mat-icon>
            {{ hoy }}
          </p>
        </div>
      </header>
      @if (pasosPendientes() !== null && conjunto.etapa === 'CONFIGURACION_INICIAL') {
        <div class="tc-aviso mb-4 max-w-5xl" role="status">
          <p class="m-0">
            <strong>El conjunto está en configuración inicial.</strong>
            @if (pasosPendientes()) {
              Faltan {{ pasosPendientes() }}
              {{ pasosPendientes() === 1 ? 'paso obligatorio' : 'pasos obligatorios' }}
              para pasar a operación.
            } @else {
              Los pasos obligatorios están completos: ya puedes enviarlo al consejo.
            }
          </p>
          <a
            mat-flat-button
            class="mt-2"
            routerLink="/admin/configuracion"
            [queryParams]="{ pasos: 'ver' }"
            >Ver primeros pasos</a
          >
        </div>
      }
      @if (bandeja.pendientes().length > 0) {
        <section aria-labelledby="por-resolver" class="mb-6 max-w-5xl">
          <h2 id="por-resolver" class="tc-titulo-seccion">Por resolver</h2>
          <ul class="tc-lista-inicio">
            @for (p of bandeja.pendientes(); track p.clave) {
              <li>
                <a
                  class="tc-fila-inicio"
                  [routerLink]="camino(p.ruta)"
                  [queryParams]="consulta(p.ruta)"
                >
                  <mat-icon aria-hidden="true">pending_actions</mat-icon>
                  <span class="tc-fila-texto font-medium">{{ p.texto }}</span>
                  <span class="tc-cantidad-inicio">{{ p.cantidad }}</span>
                </a>
              </li>
            }
          </ul>
        </section>
      }
      <section aria-labelledby="novedades" class="mb-6 max-w-5xl">
        <h2 id="novedades" class="tc-titulo-seccion">Novedades del conjunto</h2>
        @if (novedades().length === 0) {
          <p class="tc-secundario m-0">No hay novedades por ahora.</p>
        } @else {
          <ul class="tc-lista-inicio">
            @for (n of novedades(); track n.clave) {
              <li>
                <!-- Sin ruta queda sin href: informa, pero no es un enlace. -->
                <a
                  class="tc-fila-inicio"
                  [class.tc-destacada]="n.destacada"
                  [routerLink]="n.ruta ? camino(n.ruta) : null"
                  [queryParams]="n.ruta ? consulta(n.ruta) : null"
                >
                  <mat-icon aria-hidden="true">{{ iconoNovedad[n.tipo] }}</mat-icon>
                  <span class="tc-fila-texto">
                    <span class="font-medium">{{ n.titulo }}</span>
                    @if (n.detalle) {
                      <span class="tc-secundario text-sm">{{ n.detalle }}</span>
                    }
                  </span>
                  <span class="tc-secundario tc-fecha-inicio text-sm">{{
                    n.tipo === 'ASAMBLEA' || n.tipo === 'POSTULACION_CONSEJO'
                      ? (n.fecha | date: "d 'de' MMM, h:mm a")
                      : (n.fecha | date: "d 'de' MMM")
                  }}</span>
                </a>
              </li>
            }
          </ul>
        }
      </section>
      @if (tablero(); as t) {
        <section aria-labelledby="indicadores" class="mb-6 max-w-5xl">
          <h2 id="indicadores" class="sr-only">Indicadores</h2>
          <ul class="tc-grilla">
            <li>
              <a routerLink="/pqrs" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"
                    ><mat-icon>support_agent</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">PQRS abiertas</span>
                </span>
                <span class="tc-cifra">{{ t.pqrsAbiertas }}</span>
                @if (t.pqrsHorasPromedioRespuesta !== null) {
                  <span class="tc-secundario"
                    >Primera respuesta: {{ t.pqrsHorasPromedioRespuesta | number: '1.0-1' }} h</span
                  >
                }
              </a>
            </li>
            <li>
              <a routerLink="/admin/cartera" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-finanzas" aria-hidden="true"
                    ><mat-icon>savings</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">Recaudo del mes</span>
                </span>
                @if (t.recaudoMesPorcentaje !== null && t.recaudoMesPorcentaje !== undefined) {
                  <span class="tc-cifra">{{ porcentaje(t.recaudoMesPorcentaje) }}</span>
                  <span class="tc-secundario">De lo facturado este mes</span>
                } @else {
                  <span class="tc-cifra" aria-hidden="true">—</span>
                  <span class="tc-secundario">Aún no hay cuentas de cobro este mes</span>
                }
              </a>
            </li>
            <li class="tc-indicador">
              <span class="flex items-center gap-2">
                <span class="tc-icono-grupo tc-grupo-operacion" aria-hidden="true"
                  ><mat-icon>login</mat-icon></span
                >
                <span class="tc-indicador-rotulo">Accesos de hoy</span>
              </span>
              <span class="tc-cifra">{{ t.accesosHoy }}</span>
            </li>
            <li class="tc-indicador">
              <span class="flex items-center gap-2">
                <span class="tc-icono-grupo tc-grupo-operacion" aria-hidden="true"
                  ><mat-icon>badge</mat-icon></span
                >
                <span class="tc-indicador-rotulo">Visitantes dentro ahora</span>
              </span>
              <span class="tc-cifra">{{ t.visitantesActivosAhora }}</span>
              <span class="tc-secundario">Entraron en las últimas 24 horas</span>
            </li>
            <li>
              <a routerLink="/zonas-comunes" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"
                    ><mat-icon>today</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">Reservas de hoy</span>
                </span>
                <span class="tc-cifra">{{ t.reservasHoy }}</span>
                <span class="tc-secundario">Aprobadas o confirmadas</span>
              </a>
            </li>
            <li>
              <a routerLink="/zonas-comunes" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"
                    ><mat-icon>event_available</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">Reservas por aprobar</span>
                </span>
                <span class="tc-cifra">{{ t.reservasPendientes }}</span>
              </a>
            </li>
            <li>
              <a routerLink="/convivencia" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span class="tc-icono-grupo tc-grupo-comunidad" aria-hidden="true"
                    ><mat-icon>balance</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">Procesos de convivencia activos</span>
                </span>
                <span class="tc-cifra">{{ t.procesosConvivenciaActivos }}</span>
              </a>
            </li>
            <li>
              <a routerLink="/mantenimientos" class="tc-indicador">
                <span class="flex items-center gap-2">
                  <span
                    class="tc-icono-grupo tc-grupo-administracion"
                    [class.tc-urgente]="urgentes(t) > 0"
                    aria-hidden="true"
                    ><mat-icon>event_busy</mat-icon></span
                  >
                  <span class="tc-indicador-rotulo">Vencimientos</span>
                </span>
                <span class="tc-cifra" [class.tc-error]="urgentes(t) > 0">{{
                  vencimientos(t)
                }}</span>
                @if (t.polizasVencidas > 0) {
                  <span class="tc-error text-sm">{{
                    contar(t.polizasVencidas, 'póliza vencida', 'pólizas vencidas')
                  }}</span>
                }
                @if (t.mantenimientosVencidos > 0) {
                  <span class="tc-error text-sm">{{
                    contar(
                      t.mantenimientosVencidos,
                      'mantenimiento vencido',
                      'mantenimientos vencidos'
                    )
                  }}</span>
                }
                @if (t.polizasPorVencer > 0) {
                  <span class="tc-secundario">{{
                    contar(
                      t.polizasPorVencer,
                      'póliza vence en 30 días',
                      'pólizas vencen en 30 días'
                    )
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
          <ul class="tc-grilla tc-grilla-atajos">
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
      <div class="tc-bento-inferior">
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title>Información del conjunto</mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-3">
            <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
              <dt class="tc-secundario font-medium">NIT</dt>
              <dd class="m-0 font-medium">{{ conjunto.nit }}</dd>
              <dt class="tc-secundario font-medium">Dirección</dt>
              <dd class="m-0">{{ conjunto.direccion }}, {{ conjunto.ciudad }}</dd>
              @if (conjunto.telefono) {
                <dt class="tc-secundario font-medium">Teléfono</dt>
                <dd class="m-0">{{ conjunto.telefono }}</dd>
              }
              @if (conjunto.emailAdministracion) {
                <dt class="tc-secundario font-medium">Administración</dt>
                <dd class="m-0 [overflow-wrap:anywhere]">{{ conjunto.emailAdministracion }}</dd>
              }
            </dl>
          </mat-card-content>
        </mat-card>

        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title>Tus roles en este conjunto</mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-3">
            <ul class="tc-roles-lista">
              @for (m of sesion.membresiasActivas(); track m.id) {
                <li class="tc-rol-chip">
                  <mat-icon aria-hidden="true">badge</mat-icon>
                  <span>
                    {{ nombreRol[m.rol] }}
                    @if (m.unidad) {
                      · {{ m.unidad }}
                    }
                  </span>
                </li>
              }
            </ul>
          </mat-card-content>
        </mat-card>

        @if (cobertura(); as c) {
          <mat-card appearance="outlined" class="md:col-span-2">
            <mat-card-header>
              <mat-card-title>Notificaciones push</mat-card-title>
              <mat-card-subtitle
                >Residentes que reciben los avisos urgentes de portería</mat-card-subtitle
              >
            </mat-card-header>
            <mat-card-content class="!pt-3">
              <div class="mb-2 flex items-baseline justify-between gap-2">
                <p class="m-0 text-2xl font-bold">{{ c.conPush }} de {{ c.total }}</p>
                @if (c.total > 0) {
                  <span class="tc-pastilla tc-ok">
                    {{ (c.conPush / c.total) * 100 | number: '1.0-0' }} %
                  </span>
                }
              </div>
              @if (c.total > 0) {
                <mat-progress-bar
                  mode="determinate"
                  [value]="(c.conPush / c.total) * 100"
                  aria-label="Cobertura de notificaciones push"
                  class="mb-2"
                />
              }
              @if (c.total > c.conPush) {
                <p class="tc-secundario m-0 text-sm">
                  Quienes no las tienen activas reciben por correo los avisos que admiten espera;
                  las visitas y llamadas solo las ven con la app abierta.
                </p>
              }
            </mat-card-content>
          </mat-card>
        }
      </div>
      <!-- Al final y fuera del camino: solo residentes, se oculta con un clic. -->
      <tc-tarjeta-publicidad class="mt-6 block" />
    }
  `,
})
export class Inicio {
  protected readonly sesion = inject(SesionService);
  private readonly api = inject(ConjuntoApi);
  private readonly push = inject(PushApi);
  private readonly gestion = inject(GestionApi);
  private readonly configuracion = inject(ConfiguracionApi);
  private readonly notificaciones = inject(NotificacionesApi);
  /** Trámites que esperan una acción de la persona (votos del consejo, aprobaciones…). */
  protected readonly bandeja = inject(BandejaService);
  protected readonly camino = rutaSinConsulta;
  protected readonly consulta = consultaDeRuta;
  protected readonly iconoNovedad = ICONO_NOVEDAD;
  protected readonly novedades = signal<readonly Novedad[]>([]);

  protected readonly nombreRol = NOMBRE_ROL;
  protected readonly contar = contar;
  protected readonly porcentaje = porcentaje;
  protected readonly claseGrupo = claseGrupo;
  protected readonly hoy = new Intl.DateTimeFormat('es-CO', { dateStyle: 'full' }).format(
    new Date(),
  );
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
  /** Pasos obligatorios sin completar; null si no aplica (no es ADMIN o ya está en operación). */
  protected readonly pasosPendientes = signal<number | null>(null);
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
      const [conjunto, cobertura, tablero, novedades] = await Promise.all([
        this.api.conjunto(),
        esAdmin ? this.push.cobertura() : Promise.resolve(null),
        veTablero ? this.gestion.tablero() : Promise.resolve(null),
        // Las novedades no bloquean el inicio si fallan.
        this.notificaciones.novedades().catch(() => []),
      ]);
      this.novedades.set(novedades);
      this.conjunto.set(conjunto);
      this.cobertura.set(cobertura);
      this.tablero.set(tablero);
      const pasos =
        esAdmin && conjunto.etapa === 'CONFIGURACION_INICIAL'
          ? await this.configuracion.primerosPasos().catch(() => null)
          : null;
      this.pasosPendientes.set(
        pasos ? pasos.pasos.filter((p) => p.obligatorio && p.estado !== 'HECHO').length : null,
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
