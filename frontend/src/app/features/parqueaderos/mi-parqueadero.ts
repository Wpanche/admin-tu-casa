import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type {
  MiParqueadero as DatosMiParqueadero,
  MiCelda,
  MiVisitante,
  Ocupacion,
  Vehiculo,
} from '../../core/api/tipos';
import { ErrorApi } from '../../core/api/tipos';
import { EventosService, recargarCon } from '../../core/tiempo-real/eventos.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { pedirAvisoLlegada } from './residente-dialogo-llegada';
import { confirmarPago } from './residente-dialogo-pago';
import { pedirFinPrestamo } from './residente-dialogo-prestamo';
import { formatearMinutos, formatearPesos, NOMBRE_ESTADO_MI_CELDA } from './residente-formato';

/** Cada cuánto se vuelve a pedir el valor acumulado de los visitantes mientras la pantalla está visible. */
const ACTUALIZACION_VALOR_MS = 60_000;

interface EstadoVehiculo {
  readonly vehiculo: Vehiculo;
  readonly ocupacion: Ocupacion | null;
  /** Código de la celda donde está, si es una de las celdas asignadas a la unidad. */
  readonly codigoCelda: string | null;
}

/**
 * Residente: estado de sus celdas, aviso «Voy llegando», préstamo de la celda, sus vehículos y
 * dónde parquearon sus visitantes (con el pago anticipado por Wompi). Se actualiza en tiempo real.
 */
@Component({
  selector: 'tc-mi-parqueadero',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule],
  template: `
    <h1 class="text-2xl">Mi parqueadero</h1>
    @if (cargando()) {
      <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (sinParqueaderos()) {
      <section class="tc-aviso max-w-xl" aria-live="polite">
        <h2 class="m-0 text-lg">Parqueaderos aún no disponibles</h2>
        <p class="mb-0">
          La administración de tu conjunto todavía no ha configurado los parqueaderos en tuCasa. Cuando lo haga,
          aquí verás tu celda, podrás avisar que vienes llegando y ver dónde parquearon tus visitas.
        </p>
      </section>
    }

    @if (datos(); as d) {
      <section class="mt-2" aria-labelledby="mis-celdas">
        <h2 id="mis-celdas" class="text-lg">Mis celdas</h2>
        <div class="grid max-w-5xl grid-cols-1 gap-3 md:grid-cols-2">
          @for (c of d.celdas; track c.celda.id) {
            <mat-card appearance="outlined">
              <mat-card-header>
                <mat-card-title>Celda {{ c.celda.codigo }}</mat-card-title>
                <mat-card-subtitle>{{ c.celda.zona }} · {{ tipos[c.celda.tipoVehiculo] }}</mat-card-subtitle>
              </mat-card-header>
              <mat-card-content class="!pt-2 flex flex-col gap-2">
                <p class="m-0">
                  <span class="tc-pastilla" [class.tc-mal]="c.estado === 'TIEMPO_EXCEDIDO' || c.estado === 'FUERA_DE_SERVICIO'"
                        [class.tc-ok]="c.estado === 'RESIDENTE_EN_CAMINO'">
                    {{ estados[c.estado] }}
                  </span>
                  @if (c.placaOcupante) {
                    <span class="ml-2">Placa {{ c.placaOcupante }}</span>
                  }
                </p>
                @if (c.estado === 'FUERA_DE_SERVICIO' && c.celda.motivoFueraServicio) {
                  <p class="m-0">Motivo: {{ c.celda.motivoFueraServicio }}</p>
                }
                @if (c.prestamo; as p) {
                  <p class="m-0">
                    Prestada a visitantes hasta {{ p.hasta | date: 'dd/MM HH:mm' }}. Portería puede asignarla mientras
                    tanto.
                  </p>
                }
                @if (c.aviso; as a) {
                  <div class="tc-aviso" role="status">
                    <p class="m-0">
                      Avisaste que vienes llegando (hora estimada {{ a.horaEstimada | date: 'HH:mm' }}). Tu celda está
                      reservada para ti hasta las {{ a.venceEn | date: 'HH:mm' }}.
                    </p>
                    @if (a.celdaOcupada) {
                      <p class="mb-0 mt-1">Portería ya recibió la alerta para reubicar al visitante que está en tu celda.</p>
                    }
                  </div>
                }
                @if (c.ocupadaPorVisitanteAjeno && !c.aviso) {
                  <p class="tc-alerta m-0">
                    Un visitante de otra unidad está en tu celda. Cuando toques «Voy llegando», portería lo reubica en
                    otra celda antes de que llegues.
                  </p>
                }
              </mat-card-content>
              <mat-card-actions class="flex flex-wrap gap-2">
                @if (c.aviso) {
                  <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="cancelarAviso(c)">
                    Cancelar aviso
                  </button>
                } @else if (puedeAvisar(c)) {
                  <button mat-flat-button type="button" [disabled]="ocupado()" (click)="avisarLlegada(c)">
                    Voy llegando
                  </button>
                }
                @if (c.prestamo) {
                  <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="cancelarPrestamo(c)">
                    Cancelar préstamo
                  </button>
                } @else if (puedePrestar(c)) {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="prestar(c)">
                    Prestar mi parqueadero
                  </button>
                }
              </mat-card-actions>
            </mat-card>
          } @empty {
            <p>Tu unidad no tiene una celda asignada.</p>
          }
        </div>
        @if (d.celdas.length > 0) {
          <p class="mt-2 max-w-3xl text-sm">
            «Voy llegando» reserva tu celda durante {{ vigenciaAviso() }} para que portería no la asigne a visitantes.
            @if (!d.reglas.permitePrestamo) {
              El reglamento del conjunto no permite prestar las celdas.
            }
          </p>
        }
      </section>

      <section class="mt-6 max-w-4xl" aria-labelledby="mis-vehiculos">
        <h2 id="mis-vehiculos" class="text-lg">Mis vehículos</h2>
        <p class="mt-0 text-sm">Portería registra la entrada y la salida de tus vehículos en la portería vehicular.</p>
        <ul class="m-0 flex list-none flex-col gap-2 p-0">
          @for (e of vehiculos(); track e.vehiculo.id) {
            <li class="flex flex-wrap items-center gap-x-3 gap-y-1">
              <strong>{{ e.vehiculo.placa }}</strong>
              <span>{{ tipos[e.vehiculo.tipo] }}@if (e.vehiculo.marcaColor) { · {{ e.vehiculo.marcaColor }} }</span>
              @if (e.ocupacion; as o) {
                <span class="tc-pastilla tc-ok">
                  En el conjunto@if (e.codigoCelda) { · celda {{ e.codigoCelda }} } desde {{ o.inicio | date: 'dd/MM HH:mm' }}
                </span>
              } @else {
                <span class="tc-pastilla">Fuera del conjunto</span>
              }
            </li>
          } @empty {
            <li>No tienes vehículos registrados. Pide a la administración que los registre.</li>
          }
        </ul>
      </section>

      <section class="mt-6 max-w-4xl" aria-labelledby="mis-visitantes">
        <h2 id="mis-visitantes" class="text-lg">Dónde parquearon mis visitas</h2>
        <div class="flex flex-col gap-3">
          @for (v of d.visitantes; track v.ocupacion.id) {
            <mat-card appearance="outlined">
              <mat-card-header>
                <mat-card-title>Celda {{ v.celda.codigo }}</mat-card-title>
                <mat-card-subtitle>{{ v.celda.zona }} · {{ v.ocupacion.placa ?? 'Sin placa' }} · {{ tipos[v.ocupacion.tipoVehiculo] }}</mat-card-subtitle>
              </mat-card-header>
              <mat-card-content class="!pt-2 flex flex-col gap-1">
                <p class="m-0">Desde {{ v.ocupacion.inicio | date: 'dd/MM HH:mm' }}</p>
                @if (v.ocupacion.finPrevisto) {
                  <p class="m-0">
                    Fin previsto {{ v.ocupacion.finPrevisto | date: 'dd/MM HH:mm' }}
                    @if (v.ocupacion.excedida) {
                      <span class="tc-pastilla tc-mal ml-2">Tiempo excedido</span>
                    }
                  </p>
                }
                @if (v.enCurso; as e) {
                  <p class="m-0" aria-live="polite">
                    Valor acumulado: <strong>{{ pesos(e.valor) }}</strong> ({{ minutos(e.minutos) }})
                    @if (e.minutosGratisRestantes > 0) {
                      · quedan {{ minutos(e.minutosGratisRestantes) }} gratis
                    }
                  </p>
                }
              </mat-card-content>
              @if (d.metodosWompi) {
                <mat-card-actions>
                  <button mat-flat-button type="button" [disabled]="ocupado()" (click)="pagarVisitante(v)">
                    Pagar el parqueadero de mi visita
                  </button>
                </mat-card-actions>
              }
            </mat-card>
          } @empty {
            <p>Ninguna de tus visitas tiene un vehículo parqueado ahora.</p>
          }
        </div>
      </section>
    }
  `,
})
export class MiParqueadero {
  private readonly api = inject(ParqueaderosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly router = inject(Router);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly estados = NOMBRE_ESTADO_MI_CELDA;
  protected readonly pesos = formatearPesos;
  protected readonly minutos = formatearMinutos;

  protected readonly datos = signal<DatosMiParqueadero | null>(null);
  protected readonly sinParqueaderos = signal(false);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly vigenciaAviso = computed(() =>
    formatearMinutos(this.datos()?.reglas.minutosVigenciaAvisoLlegada ?? 0),
  );

  protected readonly vehiculos = computed<EstadoVehiculo[]>(() => {
    const d = this.datos();
    if (!d) return [];
    const codigos = new Map(d.celdas.map((c) => [c.celda.id, c.celda.codigo]));
    return d.vehiculos.map((vehiculo) => {
      const ocupacion = d.ocupacionesPropias.find((o) => o.vehiculoId === vehiculo.id) ?? null;
      return { vehiculo, ocupacion, codigoCelda: ocupacion ? (codigos.get(ocupacion.parqueaderoId) ?? null) : null };
    });
  });

  constructor() {
    void this.cargar();
    const destruir = inject(DestroyRef);
    recargarCon(
      inject(EventosService),
      destruir,
      () => void this.cargar(),
      'PARQUEADEROS',
      'AVISO_LLEGADA',
      'COBRO_PARQUEADERO',
      'TIEMPO_EXCEDIDO',
    );
    // El valor acumulado crece con el tiempo sin que haya eventos: se vuelve a pedir al servidor.
    const temporizador = setInterval(() => {
      const hayValores = this.datos()?.visitantes.some((v) => v.enCurso !== null) ?? false;
      if (hayValores && document.visibilityState === 'visible' && !this.ocupado()) void this.cargar();
    }, ACTUALIZACION_VALOR_MS);
    destruir.onDestroy(() => clearInterval(temporizador));
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      this.datos.set(await this.api.miParqueadero());
      this.sinParqueaderos.set(false);
      this.error.set('');
    } catch (error) {
      if (error instanceof ErrorApi && error.codigo === 'SIN_PARQUEADEROS') {
        this.datos.set(null);
        this.sinParqueaderos.set(true);
        this.error.set('');
      } else {
        this.error.set(mensajeDeError(error));
      }
    } finally {
      this.cargando.set(false);
    }
  }

  protected puedeAvisar(c: MiCelda): boolean {
    return c.estado !== 'OCUPADA_RESIDENTE' && c.estado !== 'FUERA_DE_SERVICIO';
  }

  protected puedePrestar(c: MiCelda): boolean {
    return (
      (this.datos()?.reglas.permitePrestamo ?? false) &&
      !c.aviso &&
      (c.estado === 'LIBRE' || c.estado === 'RESERVADA')
    );
  }

  /** Ejecuta una acción del residente, muestra el resultado y recarga el estado. */
  private async ejecutar(accion: () => Promise<unknown>, exito: string): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
      this.avisos.open(exito, 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async avisarLlegada(c: MiCelda): Promise<void> {
    const respuesta = await pedirAvisoLlegada(this.dialogo, {
      codigoCelda: c.celda.codigo,
      minutosVigencia: this.datos()?.reglas.minutosVigenciaAvisoLlegada ?? 0,
      ocupadaPorVisitante: c.ocupadaPorVisitanteAjeno,
    });
    if (!respuesta) return;
    await this.ejecutar(
      () => this.api.voyLlegando(c.celda.id, respuesta.minutos),
      `Portería sabe que vienes llegando a la celda ${c.celda.codigo}.`,
    );
  }

  protected async cancelarAviso(c: MiCelda): Promise<void> {
    await this.ejecutar(() => this.api.cancelarLlegada(c.celda.id), 'Cancelaste el aviso de llegada.');
  }

  protected async prestar(c: MiCelda): Promise<void> {
    const hasta = await pedirFinPrestamo(this.dialogo, { codigoCelda: c.celda.codigo });
    if (!hasta) return;
    await this.ejecutar(() => this.api.prestar(c.celda.id, hasta), `Prestaste la celda ${c.celda.codigo}.`);
  }

  protected async cancelarPrestamo(c: MiCelda): Promise<void> {
    await this.ejecutar(() => this.api.cancelarPrestamo(c.celda.id), 'Cancelaste el préstamo de tu celda.');
  }

  /** Liquida el parqueadero del visitante, muestra el valor fijo y lleva al checkout de Wompi. */
  protected async pagarVisitante(v: MiVisitante): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const cobro = await this.api.liquidarVisitante(v.ocupacion.id);
      if (!cobro) {
        // Dentro del tiempo gratis no hay cobro; si se queda más, portería cobra al salir.
        this.avisos.open(
          'Por ahora la visita no tiene costo. Si tu visitante se queda más tiempo, se cobrará al salir.',
          'Cerrar',
          { duration: 8000 },
        );
        return;
      }
      if (cobro.estado !== 'PENDIENTE') {
        // Ya saldado (pagado, exonerado o cargado a la unidad): se muestra el comprobante.
        await this.router.navigate(['/comprobante', cobro.tokenComprobante]);
        return;
      }
      this.ocupado.set(false);
      if (!(await confirmarPago(this.dialogo, cobro))) return;
      this.ocupado.set(true);
      const enlace = await this.api.enlaceDePago(cobro.id);
      window.location.assign(enlace.url);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
