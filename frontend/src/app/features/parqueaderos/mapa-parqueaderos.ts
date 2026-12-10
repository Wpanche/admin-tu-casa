import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, effect, inject, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Acceso, CeldaMapa, Mapa, Ocupacion } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { EventosService, recargarCon } from '../../core/tiempo-real/eventos.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { DatosAsignarVisitante, DialogoAsignarVisitante } from './dialogo-asignar-visitante';
import { DialogoReasignarVisitante } from './dialogo-reasignar-visitante';
import { DatosSalidaVisitante, DialogoSalidaVisitante } from './dialogo-salida-visitante';
import {
  DatosVehiculoResidente,
  DialogoVehiculoResidente,
  ResultadoVehiculoResidente,
} from './dialogo-vehiculo-residente';
import {
  agruparPorZona,
  COLOR_ESTADO_CELDA,
  contarPorEstado,
  debeReubicar,
  duracion,
  ESTADOS_CELDA,
  estadoVisible,
  hayCobrosEnCurso,
  hora,
  ICONO_ESTADO_CELDA,
  minutosDesde,
  NOMBRE_ESTADO_CELDA,
  pesos,
  resumirCambios,
  tieneAvisoActivo,
  visitantesSinCelda,
} from './estado-celda';

const RELOJ_MS = 30_000;
const REFRESCO_COBROS_MS = 60_000;
/** Parámetros con los que otra pantalla (validación de visita) pide asignar celda. */
const PARAM_ACCESO = 'registroAccesoId';
const PARAM_PLACA = 'placa';

/** Mapa de parqueaderos en tiempo real para la tableta de portería. */
@Component({
  selector: 'tc-mapa-parqueaderos',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatMenuModule,
    MatProgressBarModule,
  ],
  styles: `
    .celda {
      background: color-mix(in srgb, var(--tono) 18%, var(--mat-sys-surface));
      border: 2px solid var(--tono);
      color: var(--mat-sys-on-surface);
      font: inherit;
    }
    .celda:focus-visible {
      outline: 3px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    .muestra {
      background: color-mix(in srgb, var(--tono) 18%, var(--mat-sys-surface));
      border: 2px solid var(--tono);
    }
    .fuera-servicio {
      border-style: dashed;
    }
    .aviso-llegada {
      box-shadow: 0 0 0 4px var(--mat-sys-tertiary);
    }
    .reubicar {
      box-shadow: 0 0 0 4px var(--mat-sys-error);
      animation: latido 1.2s ease-in-out 6;
    }
    @keyframes latido {
      50% {
        box-shadow: 0 0 0 8px color-mix(in srgb, var(--mat-sys-error) 40%, transparent);
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .reubicar {
        animation: none;
      }
    }
  `,
  template: `
    <div class="flex flex-wrap items-center gap-2">
      <h1 class="m-0 flex-1 text-2xl">Parqueaderos</h1>
      @if (esGuarda()) {
        <button
          mat-flat-button
          type="button"
          class="!h-12"
          [disabled]="!mapa()"
          (click)="asignarVisitante()"
        >
          <mat-icon>add_circle</mat-icon> Asignar visitante
          @if (sinCelda().length > 0) {
            <span class="tc-pastilla ml-1">{{ sinCelda().length }}</span>
          }
        </button>
        <button mat-stroked-button type="button" class="!h-12" (click)="vehiculoResidente(null)">
          <mat-icon>garage</mat-icon> Vehículo de residente
        </button>
      }
      <a mat-button routerLink="/caja"><mat-icon>point_of_sale</mat-icon> Caja</a>
    </div>

    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" class="mt-2" />
    }
    @if (error()) {
      <p class="tc-error text-lg" role="alert">
        {{ error() }}
        <button mat-button type="button" (click)="recargar()">Reintentar</button>
      </p>
    }

    <p class="sr-only" role="status">{{ anuncio() }}</p>
    <!-- La región de alerta queda montada siempre: así se anuncian los avisos que llegan después. -->
    <section
      aria-label="Visitantes por reubicar"
      class="flex flex-col gap-2"
      [class.mt-3]="porReubicar().length > 0"
      role="alert"
    >
      @for (c of porReubicar(); track c.celda.id) {
        <div
          class="tc-alerta flex flex-wrap items-center gap-2 !bg-[var(--mat-sys-error-container)] !text-[var(--mat-sys-on-error-container)]"
        >
          <mat-icon aria-hidden="true">warning</mat-icon>
          <span class="flex-1 text-lg">
            <strong>Celda {{ c.celda.codigo }}:</strong> el residente de
            {{ c.aviso?.unidadEtiqueta }} llega cerca de las
            {{ c.aviso?.horaEstimada | date: 'HH:mm' }} y hay un visitante
            @if (c.ocupacion?.placa) {
              (<span class="font-mono">{{ c.ocupacion?.placa }}</span
              >)
            }
            en su celda.
          </span>
          @if (esGuarda()) {
            <button mat-flat-button type="button" (click)="reasignar(c)">Reubicar visitante</button>
          }
        </div>
      }
    </section>
    @if (enCamino().length > 0) {
      <section aria-label="Residentes en camino" class="tc-aviso mt-3">
        <mat-icon aria-hidden="true" class="align-middle">directions_car</mat-icon>
        Llegan pronto:
        @for (c of enCamino(); track c.celda.id; let ultimo = $last) {
          <strong>{{ c.celda.codigo }}</strong> ({{ c.aviso?.unidadEtiqueta }},
          {{ c.aviso?.horaEstimada | date: 'HH:mm' }}){{ ultimo ? '' : ',' }}
        }
      </section>
    }

    <ul class="mt-3 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-sm" aria-label="Convenciones">
      @for (e of estados; track e) {
        <li class="flex items-center gap-1">
          <span
            class="muestra inline-flex h-5 w-5 items-center justify-center rounded"
            [style.--tono]="colores[e]"
            aria-hidden="true"
          >
            <mat-icon class="!h-4 !w-4 !text-base !leading-4">{{ iconos[e] }}</mat-icon>
          </span>
          {{ nombres[e] }} ({{ cuenta()[e] }})
        </li>
      }
    </ul>

    @for (z of zonas(); track z.zona) {
      <section class="mt-4" [attr.aria-labelledby]="'zona-' + $index">
        <h2 [id]="'zona-' + $index" class="m-0 mb-2 text-lg">{{ z.zona }}</h2>
        <ul class="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))] gap-2 p-0">
          @for (c of z.celdas; track c.celda.id) {
            <li>
              <button
                type="button"
                class="celda flex h-full min-h-32 w-full cursor-pointer flex-col items-start gap-0.5 rounded-lg p-2 text-left"
                [class.aviso-llegada]="tieneAviso(c) && !reubicar(c)"
                [class.reubicar]="reubicar(c)"
                [class.fuera-servicio]="c.estado === 'FUERA_DE_SERVICIO'"
                [style.--tono]="colores[visible(c)]"
                [matMenuTriggerFor]="menu"
                (click)="seleccionada.set(c)"
                [attr.aria-label]="descripcion(c)"
              >
                <span class="flex w-full items-center gap-1">
                  <span class="flex-1 text-xl font-bold">{{ c.celda.codigo }}</span>
                  <mat-icon aria-hidden="true">{{ iconos[visible(c)] }}</mat-icon>
                </span>
                <span class="text-xs font-medium">{{ nombres[visible(c)] }}</span>
                @if (c.ocupacion; as o) {
                  @if (o.placa) {
                    <span class="font-mono text-base">{{ o.placa }}</span>
                  }
                  <span class="text-sm">{{ o.unidadEtiqueta }}</span>
                  <span class="text-sm">{{ duracion(minutos(o.inicio)) }}</span>
                  @if (c.enCurso; as v) {
                    <span class="text-lg font-bold">{{ pesos(v.valor) }}</span>
                    @if (v.minutosGratisRestantes > 0) {
                      <span class="text-xs">{{ v.minutosGratisRestantes }} min gratis</span>
                    }
                  }
                  @if (o.excedida) {
                    <span class="tc-pastilla tc-mal">Excedido</span>
                  }
                } @else if (c.celda.unidadPrivadaEtiqueta || c.asignacion) {
                  <span class="text-sm">{{
                    c.asignacion?.unidadEtiqueta ?? c.celda.unidadPrivadaEtiqueta
                  }}</span>
                  @if (visible(c) === 'ASIGNADA') {
                    <span class="text-xs">Vacía: admite visitantes</span>
                  }
                }
                @if (tieneAviso(c)) {
                  <span class="tc-pastilla" [class.tc-mal]="reubicar(c)">
                    Llega {{ c.aviso?.horaEstimada | date: 'HH:mm' }}
                  </span>
                }
              </button>
            </li>
          }
        </ul>
      </section>
    } @empty {
      @if (mapa()) {
        <p class="mt-4">El conjunto no tiene celdas registradas.</p>
      }
    }

    <mat-menu #menu="matMenu">
      <ng-template matMenuContent>
        @if (seleccionada(); as c) {
          <div class="max-w-72 px-4 py-2 text-sm" role="presentation">
            <strong>Celda {{ c.celda.codigo }}</strong> · {{ c.celda.zona }} ·
            {{ tiposVehiculo[c.celda.tipoVehiculo] }}
            @if (c.celda.fueraDeServicio && c.celda.motivoFueraServicio) {
              <span class="block">Motivo: {{ c.celda.motivoFueraServicio }}</span>
            }
            @if (c.ocupacion?.finPrevisto) {
              <span class="block">Hasta las {{ c.ocupacion.finPrevisto | date: 'HH:mm' }}</span>
            }
            @if (c.prestamo) {
              <span class="block">Prestada hasta las {{ c.prestamo.hasta | date: 'HH:mm' }}</span>
            }
          </div>
          @if (esGuarda() && c.ocupacion?.tipo === 'VISITANTE') {
            <button mat-menu-item type="button" (click)="salidaVisitante(c)">
              <mat-icon>logout</mat-icon> Registrar salida
            </button>
            <button mat-menu-item type="button" (click)="reasignar(c)">
              <mat-icon>swap_horiz</mat-icon> Reubicar en otra celda
            </button>
          }
          @if (esGuarda() && c.ocupacion?.tipo === 'RESIDENTE') {
            <button
              mat-menu-item
              type="button"
              (click)="vehiculoResidente(c.ocupacion?.placa ?? null)"
            >
              <mat-icon>logout</mat-icon> Salida del residente
            </button>
          }
          @if (esAdmin()) {
            @if (c.celda.fueraDeServicio) {
              <button mat-menu-item type="button" (click)="cambiarServicio(c, false)">
                <mat-icon>build_circle</mat-icon> Volver a servicio
              </button>
            } @else {
              <button
                mat-menu-item
                type="button"
                [disabled]="!!c.ocupacion"
                (click)="cambiarServicio(c, true)"
              >
                <mat-icon>block</mat-icon> Poner fuera de servicio
              </button>
            }
          }
        }
      </ng-template>
    </mat-menu>
  `,
})
export class MapaParqueaderos {
  private readonly api = inject(ParqueaderosApi);
  private readonly porteria = inject(PorteriaApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly ruta = inject(ActivatedRoute);
  private readonly router = inject(Router);

  protected readonly estados = ESTADOS_CELDA;
  protected readonly nombres = NOMBRE_ESTADO_CELDA;
  protected readonly iconos = ICONO_ESTADO_CELDA;
  protected readonly colores = COLOR_ESTADO_CELDA;
  protected readonly tiposVehiculo = NOMBRE_TIPO_VEHICULO;
  protected readonly pesos = pesos;
  protected readonly duracion = duracion;
  protected readonly reubicar = debeReubicar;
  protected readonly tieneAviso = tieneAvisoActivo;

  protected readonly mapa = signal<Mapa | null>(null);
  /** Resumen de lo que cambió en la última actualización en tiempo real (región `status`). */
  protected readonly anuncio = signal('');
  /** Celda cuyo menú de acciones está abierto. */
  protected readonly seleccionada = signal<CeldaMapa | null>(null);
  private readonly accesos = signal<Acceso[]>([]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  /** Reloj local (ms) corregido con la hora del servidor; avanza cada 30 s. */
  private readonly reloj = signal(Date.now());
  private desfase = 0;
  private recargando: Promise<void> | null = null;
  private pendiente = false;
  /** Solicitud de asignación que llegó por la URL, atendida tras la primera carga. */
  private solicitud: { registroAccesoId: string; placa: string | null } | null = null;

  protected readonly esGuarda = computed(() => this.sesion.roles().has('GUARD'));
  protected readonly esAdmin = computed(() => this.sesion.roles().has('ADMIN'));
  private readonly celdas = computed(() => this.mapa()?.celdas ?? []);
  protected readonly zonas = computed(() => agruparPorZona(this.celdas()));
  protected readonly cuenta = computed(() => contarPorEstado(this.celdas()));
  protected readonly porReubicar = computed(() => this.celdas().filter(debeReubicar));
  protected readonly enCamino = computed(() =>
    this.celdas().filter((c) => tieneAvisoActivo(c) && !debeReubicar(c)),
  );
  protected readonly sinCelda = computed(() => visitantesSinCelda(this.accesos(), this.celdas()));

  constructor() {
    // Se escucha (no solo la foto inicial) porque el componente se reutiliza si la URL cambia.
    this.ruta.queryParamMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      const registroAccesoId = params.get(PARAM_ACCESO);
      if (!registroAccesoId) return;
      this.solicitud = { registroAccesoId, placa: params.get(PARAM_PLACA) };
      if (this.mapa()) void this.recargar();
    });

    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.recargar());
    });
    const destruir = inject(DestroyRef);
    recargarCon(
      inject(EventosService),
      destruir,
      () => void this.recargar(),
      'PARQUEADEROS',
      'AVISO_LLEGADA',
      'TIEMPO_EXCEDIDO',
      'COBRO_PARQUEADERO',
    );
    const reloj = setInterval(() => this.reloj.set(Date.now()), RELOJ_MS);
    // El valor acumulado lo liquida el servidor: con cobros en curso se pide el mapa cada minuto.
    const refresco = setInterval(() => {
      if (hayCobrosEnCurso(this.celdas())) void this.recargar();
    }, REFRESCO_COBROS_MS);
    destruir.onDestroy(() => {
      clearInterval(reloj);
      clearInterval(refresco);
    });
  }

  protected readonly visible = estadoVisible;

  protected minutos(desde: string): number {
    return minutosDesde(desde, this.reloj() + this.desfase);
  }

  protected descripcion(c: CeldaMapa): string {
    const partes = [`Celda ${c.celda.codigo}`, NOMBRE_ESTADO_CELDA[estadoVisible(c)]];
    const o = c.ocupacion;
    if (o) {
      if (o.placa) partes.push(`placa ${o.placa}`);
      partes.push(o.unidadEtiqueta, duracion(this.minutos(o.inicio)));
      if (c.enCurso) partes.push(`lleva ${pesos(c.enCurso.valor)}`);
      if (c.enCurso && c.enCurso.minutosGratisRestantes > 0) {
        partes.push(`${c.enCurso.minutosGratisRestantes} min gratis`);
      }
      if (o.excedida) partes.push('tiempo excedido');
    } else {
      const unidad = c.asignacion?.unidadEtiqueta ?? c.celda.unidadPrivadaEtiqueta;
      if (unidad) partes.push(unidad);
      if (estadoVisible(c) === 'ASIGNADA') partes.push('vacía, admite visitantes');
    }
    const llegada = c.aviso?.horaEstimada ? `llega a las ${hora(c.aviso.horaEstimada)}` : '';
    if (debeReubicar(c)) partes.push('el residente viene llegando: reubicar visitante', llegada);
    else if (tieneAvisoActivo(c)) {
      if (c.estado !== 'RESIDENTE_EN_CAMINO') partes.push('residente en camino');
      partes.push(llegada);
    }
    return partes.filter((p) => p !== '').join(', ');
  }

  /** Recarga el mapa; las solicitudes que llegan durante una carga se agrupan en una sola. */
  protected recargar(): Promise<void> {
    if (this.recargando) {
      this.pendiente = true;
      return this.recargando;
    }
    this.recargando = this.cargar().finally(() => {
      this.recargando = null;
      if (this.pendiente) {
        this.pendiente = false;
        void this.recargar();
      }
    });
    return this.recargando;
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      const [mapa, accesos] = await Promise.all([
        this.api.mapa(),
        this.esGuarda() ? this.porteria.accesos({ abiertos: true }) : Promise.resolve<Acceso[]>([]),
      ]);
      this.desfase = Date.parse(mapa.ahora) - Date.now();
      this.reloj.set(Date.now());
      const anterior = this.mapa();
      if (anterior) this.anuncio.set(resumirCambios(anterior.celdas, mapa.celdas));
      this.mapa.set(mapa);
      this.accesos.set(accesos);
      this.error.set('');
      this.atenderSolicitud();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private atenderSolicitud(): void {
    const solicitud = this.solicitud;
    if (!solicitud) return;
    this.solicitud = null;
    void this.router.navigate([], {
      relativeTo: this.ruta,
      queryParams: { [PARAM_ACCESO]: null, [PARAM_PLACA]: null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
    if (this.esGuarda()) void this.asignarVisitante(solicitud.registroAccesoId, solicitud.placa);
  }

  protected async asignarVisitante(
    registroAccesoId: string | null = null,
    placa: string | null = null,
  ): Promise<void> {
    const ref = this.dialogo.open<DialogoAsignarVisitante, DatosAsignarVisitante, Ocupacion>(
      DialogoAsignarVisitante,
      {
        data: { accesos: this.sinCelda(), registroAccesoId, placa },
        width: '100%',
        maxWidth: '640px',
      },
    );
    const ocupacion = await firstValueFrom(ref.afterClosed());
    if (ocupacion) {
      const celda =
        this.celdas().find((c) => c.celda.id === ocupacion.parqueaderoId)?.celda.codigo ?? '';
      this.aviso(`Visitante asignado a la celda ${celda}.`);
      await this.recargar();
    }
  }

  protected async reasignar(c: CeldaMapa): Promise<void> {
    const ref = this.dialogo.open<DialogoReasignarVisitante, CeldaMapa, Ocupacion>(
      DialogoReasignarVisitante,
      {
        data: c,
        width: '100%',
        maxWidth: '560px',
      },
    );
    const ocupacion = await firstValueFrom(ref.afterClosed());
    if (ocupacion) {
      const destino =
        this.celdas().find((x) => x.celda.id === ocupacion.parqueaderoId)?.celda.codigo ?? '';
      this.aviso(`Vehículo reubicado de ${c.celda.codigo} a ${destino}.`);
      await this.recargar();
    }
  }

  protected async salidaVisitante(c: CeldaMapa): Promise<void> {
    const ocupacion = c.ocupacion;
    if (!ocupacion) return;
    const ref = this.dialogo.open<DialogoSalidaVisitante, DatosSalidaVisitante, boolean>(
      DialogoSalidaVisitante,
      {
        data: { ocupacionId: ocupacion.id, celdaCodigo: c.celda.codigo },
        width: '100%',
        maxWidth: '600px',
      },
    );
    await firstValueFrom(ref.afterClosed());
    await this.recargar();
  }

  protected async vehiculoResidente(placa: string | null): Promise<void> {
    const ref = this.dialogo.open<
      DialogoVehiculoResidente,
      DatosVehiculoResidente,
      ResultadoVehiculoResidente
    >(DialogoVehiculoResidente, { data: { placa }, width: '100%', maxWidth: '480px' });
    const resultado = await firstValueFrom(ref.afterClosed());
    if (!resultado) return;
    const celda =
      this.celdas().find((c) => c.celda.id === resultado.ocupacion.parqueaderoId)?.celda.codigo ??
      '';
    this.aviso(
      resultado.movimiento === 'ENTRADA'
        ? `Entrada registrada en la celda ${celda}.`
        : `Salida registrada; la celda ${celda} queda libre.`,
    );
    await this.recargar();
  }

  protected async cambiarServicio(c: CeldaMapa, fueraDeServicio: boolean): Promise<void> {
    let motivo: string | null = null;
    if (fueraDeServicio) {
      motivo = await pedirTexto(this.dialogo, {
        titulo: `Celda ${c.celda.codigo} fuera de servicio`,
        etiqueta: 'Motivo',
        descripcion: 'La celda no se sugerirá ni se podrá asignar hasta que vuelva a servicio.',
        accion: 'Poner fuera de servicio',
      });
      if (!motivo) return;
    }
    try {
      await this.api.cambiarServicio(c.celda.id, fueraDeServicio, motivo);
      this.aviso(
        fueraDeServicio
          ? `Celda ${c.celda.codigo} fuera de servicio.`
          : `Celda ${c.celda.codigo} de nuevo en servicio.`,
      );
      await this.recargar();
    } catch (error) {
      this.aviso(mensajeDeError(error));
    }
  }

  private aviso(mensaje: string): void {
    this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
  }
}
