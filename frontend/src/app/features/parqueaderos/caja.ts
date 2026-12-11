import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { MiTurno, TurnoCaja } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { EventosService, recargarCon } from '../../core/tiempo-real/eventos.service';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from './estado-celda';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

const DIAS_HISTORIAL = 30;

/** Turno de caja del guarda (efectivo de parqueaderos) y entrega del efectivo a quien lo recibe. */
@Component({
  selector: 'tc-caja',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
  ],
  template: `
    <div class="flex flex-wrap items-center gap-2">
      <h1 class="m-0 flex-1 text-2xl">Caja</h1>
      <a mat-button routerLink="/parqueaderos/mapa"
        ><mat-icon>local_parking</mat-icon> Mapa de parqueaderos</a
      >
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" class="mt-2" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esGuarda()) {
      <section
        aria-labelledby="mi-turno"
        class="mt-4 max-w-2xl rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-4"
      >
        <h2 id="mi-turno" class="m-0 mb-2 text-lg">Mi turno</h2>
        @if (miTurno(); as m) {
          @if (m.turno; as t) {
            <p class="m-0">Abierto desde {{ t.apertura | date: 'dd/MM/yyyy HH:mm' }}</p>
            <p class="m-0 mt-2 text-sm">Efectivo recibido en el turno</p>
            <p class="m-0 text-4xl font-bold" aria-live="polite">{{ pesos(m.efectivoRecibido) }}</p>

            <form class="mt-4 flex flex-col gap-1" (ngSubmit)="cerrarTurno()">
              <h3 class="m-0 mb-2 text-base">Cerrar turno</h3>
              <mat-form-field>
                <mat-label>Efectivo que entregas</mat-label>
                <span matTextPrefix>$&nbsp;</span>
                <input
                  tcPesos
                  matInput
                  min="0"
                  name="efectivo"
                  required
                  [ngModel]="efectivo()"
                  (ngModelChange)="efectivo.set($event)"
                />
                @if (diferencia() !== null && diferencia() !== 0) {
                  <mat-hint class="!text-[var(--mat-sys-error)]">
                    Diferencia de {{ pesos(diferencia() ?? 0) }} frente a lo esperado ({{
                      pesos(m.efectivoRecibido)
                    }}).
                  </mat-hint>
                }
              </mat-form-field>
              <mat-form-field>
                <mat-label>Observaciones{{ requiereObservacion() ? '' : ' (opcional)' }}</mat-label>
                <textarea
                  matInput
                  rows="2"
                  maxlength="1000"
                  name="observaciones"
                  [required]="requiereObservacion()"
                  [ngModel]="observaciones()"
                  (ngModelChange)="observaciones.set($event)"
                ></textarea>
                @if (requiereObservacion()) {
                  <mat-hint>Explica la diferencia entre lo esperado y lo entregado.</mat-hint>
                }
              </mat-form-field>
              <button
                mat-flat-button
                type="submit"
                class="self-start"
                [disabled]="!puedeCerrar() || ocupado()"
              >
                Cerrar turno y entregar
              </button>
            </form>
          } @else {
            <p class="m-0">
              No tienes un turno abierto. Ábrelo para poder recibir pagos en efectivo.
            </p>
            <button
              mat-flat-button
              type="button"
              class="mt-3 !h-12"
              [disabled]="ocupado()"
              (click)="abrirTurno()"
            >
              <mat-icon>lock_open</mat-icon> Abrir turno
            </button>
          }
        }
      </section>
    }

    <section aria-labelledby="turnos" class="mt-6">
      <div class="flex flex-wrap items-center gap-3">
        <h2 id="turnos" class="m-0 flex-1 text-lg">
          {{ esControl() ? 'Turnos de caja' : 'Mis turnos y entregas pendientes' }}
        </h2>
        <mat-form-field subscriptSizing="dynamic">
          <mat-label>Desde</mat-label>
          <input
            matInput
            [matDatepicker]="selectorFecha1"
            [ngModel]="desde()"
            (ngModelChange)="cambiarDesde($event)"
          />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
        </mat-form-field>
      </div>
      <ul class="m-0 mt-2 flex list-none flex-col gap-2 p-0">
        @for (t of turnos(); track t.id) {
          <li class="rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3">
            <div class="flex flex-wrap items-center gap-2">
              <strong class="flex-1">{{ t.guardaNombre }}</strong>
              @if (!t.cierre) {
                <span class="tc-pastilla">Abierto</span>
              } @else if (t.recibidoPorNombre) {
                <span class="tc-pastilla tc-ok">Recibido</span>
              } @else {
                <span class="tc-pastilla tc-mal">Por recibir</span>
              }
            </div>
            <p class="m-0 text-sm">
              {{ t.apertura | date: 'dd/MM/yyyy HH:mm' }}
              @if (t.cierre) {
                – {{ t.cierre | date: 'dd/MM/yyyy HH:mm' }}
              }
            </p>
            @if (t.cierre) {
              <dl
                class="m-0 mt-1 grid grid-cols-[auto_1fr] gap-x-4 text-sm sm:grid-cols-[auto_auto_auto_auto_auto_auto] sm:justify-start"
              >
                <dt>Esperado</dt>
                <dd class="m-0 font-medium">{{ pesos(t.efectivoEsperado ?? 0) }}</dd>
                <dt>Entregado</dt>
                <dd class="m-0 font-medium">{{ pesos(t.efectivoEntregado ?? 0) }}</dd>
                <dt>Diferencia</dt>
                <dd class="m-0 font-medium" [class.tc-error]="!!t.diferencia">
                  {{ pesos(t.diferencia ?? 0) }}
                </dd>
              </dl>
              @if (t.observaciones) {
                <p class="m-0 mt-1 text-sm">Observaciones: {{ t.observaciones }}</p>
              }
              @if (t.recibidoPorNombre) {
                <p class="m-0 mt-1 text-sm">
                  Recibió {{ t.recibidoPorNombre }} el {{ t.recibidoEn | date: 'dd/MM/yyyy HH:mm' }}
                </p>
              } @else if (puedeRecibir(t)) {
                @if (confirmando() === t.id) {
                  <div class="mt-2 flex flex-wrap items-center gap-2">
                    <span
                      >¿Recibiste {{ pesos(t.efectivoEntregado ?? 0) }} de
                      {{ t.guardaNombre }}?</span
                    >
                    <button
                      mat-flat-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="recibir(t)"
                    >
                      Sí, lo recibí
                    </button>
                    <button mat-button type="button" (click)="confirmando.set(null)">
                      Cancelar
                    </button>
                  </div>
                } @else {
                  <button
                    mat-stroked-button
                    type="button"
                    class="mt-2"
                    [disabled]="ocupado()"
                    (click)="confirmando.set(t.id)"
                  >
                    <mat-icon>savings</mat-icon> Recibir efectivo
                  </button>
                }
              }
            }
          </li>
        } @empty {
          @if (!cargando()) {
            <li>No hay turnos en este periodo.</li>
          }
        }
      </ul>
    </section>
  `,
})
export class Caja {
  private readonly api = inject(ParqueaderosApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  protected readonly pesos = pesos;

  protected readonly esGuarda = computed(() => this.sesion.roles().has('GUARD'));
  /** La administración (y control) ve todos los turnos. */
  protected readonly esControl = computed(() =>
    this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'),
  );
  private readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);

  protected readonly miTurno = signal<MiTurno | null>(null);
  protected readonly turnos = signal<TurnoCaja[]>([]);
  protected readonly desde = signal(
    aFechaLocal(new Date(Date.now() - DIAS_HISTORIAL * 86_400_000)),
  );
  protected readonly efectivo = signal<number | null>(null);
  protected readonly observaciones = signal('');
  protected readonly confirmando = signal<string | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly diferencia = computed(() => {
    const entregado = this.efectivo();
    const esperado = this.miTurno()?.efectivoRecibido;
    if (entregado === null || esperado === undefined || Number.isNaN(Number(entregado)))
      return null;
    return Number(entregado) - esperado;
  });
  protected readonly requiereObservacion = computed(() => {
    const d = this.diferencia();
    return d !== null && d !== 0;
  });
  protected readonly puedeCerrar = computed(() => {
    const entregado = this.efectivo();
    if (entregado === null || !Number.isInteger(Number(entregado)) || Number(entregado) < 0)
      return false;
    return !this.requiereObservacion() || this.observaciones().trim().length > 0;
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.recargar());
    });
    // Cada pago en efectivo cambia lo recibido en el turno.
    recargarCon(
      inject(EventosService),
      inject(DestroyRef),
      () => void this.recargar(),
      'COBRO_PARQUEADERO',
    );
  }

  protected puedeRecibir(t: TurnoCaja): boolean {
    return t.cierre !== null && t.recibidoPorNombre === null && t.guardaId !== this.usuarioId();
  }

  protected cambiarDesde(valor: string): void {
    this.desde.set(valor);
    void this.recargar();
  }

  private async recargar(): Promise<void> {
    this.cargando.set(true);
    try {
      const desde = this.desde() ? new Date(`${this.desde()}T00:00:00`).toISOString() : undefined;
      const [miTurno, turnos] = await Promise.all([
        this.esGuarda() ? this.api.miTurno() : Promise.resolve(null),
        this.api.turnos(desde),
      ]);
      this.miTurno.set(miTurno);
      this.turnos.set(turnos);
      this.error.set('');
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async abrirTurno(): Promise<void> {
    await this.ejecutar(async () => {
      await this.api.abrirTurno();
      this.aviso('Turno de caja abierto.');
    });
  }

  protected async cerrarTurno(): Promise<void> {
    if (!this.puedeCerrar()) return;
    await this.ejecutar(async () => {
      const turno = await this.api.cerrarTurno(
        Number(this.efectivo()),
        this.observaciones().trim() || null,
      );
      this.efectivo.set(null);
      this.observaciones.set('');
      this.aviso(
        `Turno cerrado. Entrega ${pesos(turno.efectivoEntregado ?? 0)} a quien lo recibe.`,
      );
    });
  }

  protected async recibir(t: TurnoCaja): Promise<void> {
    await this.ejecutar(async () => {
      await this.api.recibirTurno(t.id);
      this.confirmando.set(null);
      this.aviso(`Recibiste el efectivo del turno de ${t.guardaNombre}.`);
    });
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
      await this.recargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  private aviso(mensaje: string): void {
    this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
  }
}
