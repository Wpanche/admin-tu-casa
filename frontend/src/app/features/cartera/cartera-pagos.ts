import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { CarteraApi } from '../../core/api/cartera-api';
import type { CanalPagoCuota, EstadoPagoCuota, PagoCuota } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import { pedirAnulacion } from './dialogo-anulacion';
import {
  formatearPesos,
  NOMBRE_CANAL,
  NOMBRE_ESTADO_PAGO,
  requiereDevolucion,
} from './formato-cartera';

/** Por defecto se listan los pagos de los últimos tres meses: el mes en curso y los dos anteriores. */
export function rangoInicial(hoy: Date): { desde: string; hasta: string } {
  return {
    desde: aFechaLocal(new Date(hoy.getFullYear(), hoy.getMonth() - 2, 1)),
    hasta: aFechaLocal(hoy),
  };
}

/** Suma de los pagos aprobados de la lista (los anulados y rechazados no son recaudo). */
export function totalAprobado(pagos: readonly PagoCuota[]): number {
  return pagos.reduce((suma, p) => (p.estado === 'APROBADO' ? suma + p.monto : suma), 0);
}

/**
 * Todos los pagos del conjunto en un rango de fechas de pago, con su recibo. Los órganos de
 * control los consultan; solo la administración anula un pago aprobado.
 */
@Component({
  selector: 'tc-cartera-pagos',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTooltipModule,
    SELECTOR_FECHA,
    TABLA_FILTRABLE,
    Vacio,
  ],
  template: `
    <section class="flex flex-col gap-3" aria-labelledby="titulo-pagos">
      <h2 id="titulo-pagos" class="sr-only">Listado de pagos</h2>
      <form
        class="flex flex-wrap items-start gap-x-3"
        (ngSubmit)="cargar()"
        aria-label="Filtrar pagos"
      >
        <mat-form-field class="w-44">
          <mat-label>Estado</mat-label>
          <mat-select name="estado" [ngModel]="estado()" (ngModelChange)="estado.set($event)">
            <mat-option [value]="null">Todos</mat-option>
            @for (e of estados; track e) {
              <mat-option [value]="e">{{ nombresEstado[e] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field class="w-48">
          <mat-label>Canal</mat-label>
          <mat-select name="canal" [ngModel]="canal()" (ngModelChange)="canal.set($event)">
            <mat-option [value]="null">Todos</mat-option>
            @for (c of canales; track c) {
              <mat-option [value]="c">{{ nombresCanal[c] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field class="w-44">
          <mat-label>Pagados desde</mat-label>
          <input
            matInput
            name="desde"
            [matDatepicker]="selectorDesde"
            [max]="hasta()"
            [ngModel]="desde()"
            (ngModelChange)="desde.set($event)"
            required
          />
          <mat-datepicker-toggle matIconSuffix [for]="selectorDesde" />
          <mat-datepicker #selectorDesde />
        </mat-form-field>
        <mat-form-field class="w-44">
          <mat-label>Hasta</mat-label>
          <input
            matInput
            name="hasta"
            [matDatepicker]="selectorHasta"
            [min]="desde()"
            [max]="hoy"
            [ngModel]="hasta()"
            (ngModelChange)="hasta.set($event)"
            required
          />
          <mat-datepicker-toggle matIconSuffix [for]="selectorHasta" />
          <mat-datepicker #selectorHasta />
        </mat-form-field>
        <button mat-flat-button type="submit" class="mt-2" [disabled]="cargando()">
          Consultar
        </button>
      </form>

      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando pagos" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }

      @if (consultado() && !cargando() && !error()) {
        @if (pagos().length === 0) {
          <tc-vacio icono="receipt_long"
            >No hay pagos con estos filtros. Cambia el estado, el canal o las fechas.</tc-vacio
          >
        } @else {
          <p class="tc-secundario m-0" aria-live="polite">
            {{ tabla.filas().length }} de {{ pagos().length }} pagos · aprobados en la lista:
            <strong class="tabular-nums">{{ pesos(aprobado()) }}</strong>
          </p>
          <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por unidad, recibo o referencia" />
          <div
            class="tc-tabla-contenedor"
            tabindex="0"
            role="region"
            aria-label="Pagos del conjunto"
          >
            <table class="tc-tabla w-full">
              <caption class="sr-only">
                Pagos del conjunto
              </caption>
              <thead>
                <tr>
                  <th scope="col" tcColumna="recibo" [tabla]="tabla">Recibo</th>
                  <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha de pago</th>
                  <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                  <th scope="col" tcColumna="canal" [tabla]="tabla">Canal</th>
                  <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tabla">Valor</th>
                  <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                @for (p of tabla.filas(); track p.id) {
                  <tr>
                    <td>{{ p.recibo ?? '—' }}</td>
                    <td>{{ p.fechaPago | date: 'dd/MM/yyyy' }}</td>
                    <td>{{ p.unidadEtiqueta }}</td>
                    <td>
                      {{ nombresCanal[p.canal] }}
                      @if (p.referencia) {
                        <div class="tc-secundario text-sm [overflow-wrap:anywhere]">
                          {{ p.referencia }}
                        </div>
                      }
                    </td>
                    <td class="tc-num" [class.line-through]="p.estado === 'ANULADO'">
                      {{ pesos(p.monto) }}
                    </td>
                    <td>
                      <span class="tc-pastilla" [class.tc-ok]="p.estado === 'APROBADO'">
                        {{ nombresEstado[p.estado] }}
                      </span>
                      @if (p.motivoAnulacion) {
                        <div class="text-sm">
                          Anulado{{ p.anuladoEn ? ' el ' + (p.anuladoEn | date: 'dd/MM/yyyy') : ''
                          }}{{ p.anuladoPorNombre ? ' por ' + p.anuladoPorNombre : '' }}:
                          {{ p.motivoAnulacion }}
                        </div>
                      }
                      @if (p.devolucionFecha) {
                        <div class="text-sm">
                          Devuelto el {{ p.devolucionFecha | date: 'dd/MM/yyyy' }}
                        </div>
                      }
                    </td>
                    <td class="whitespace-nowrap">
                      @if (p.recibo) {
                        <button
                          mat-icon-button
                          type="button"
                          [attr.aria-label]="'Descargar el recibo ' + p.recibo"
                          [matTooltip]="'Descargar el recibo ' + p.recibo"
                          (click)="recibo(p)"
                        >
                          <mat-icon>download</mat-icon>
                        </button>
                      }
                      @if (p.tieneSoporteAnulacion) {
                        <button
                          mat-icon-button
                          type="button"
                          [attr.aria-label]="'Soporte de la anulación del recibo ' + p.recibo"
                          [matTooltip]="'Soporte de la anulación del recibo ' + p.recibo"
                          (click)="soporte(p)"
                        >
                          <mat-icon>attach_file</mat-icon>
                        </button>
                      }
                      @if (esAdmin() && p.estado === 'APROBADO') {
                        <button
                          mat-stroked-button
                          type="button"
                          [disabled]="ocupado()"
                          (click)="anular(p)"
                        >
                          Anular pago
                        </button>
                      }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      }
    </section>
  `,
})
export class CarteraPagos {
  readonly esAdmin = input.required<boolean>();

  private readonly api = inject(CarteraApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly nombresEstado = NOMBRE_ESTADO_PAGO;
  protected readonly nombresCanal = NOMBRE_CANAL;
  protected readonly estados = Object.keys(NOMBRE_ESTADO_PAGO) as EstadoPagoCuota[];
  protected readonly canales = Object.keys(NOMBRE_CANAL) as CanalPagoCuota[];
  protected readonly hoy = aFechaLocal(new Date());

  protected readonly estado = signal<EstadoPagoCuota | null>('APROBADO');
  protected readonly canal = signal<CanalPagoCuota | null>(null);
  protected readonly desde = signal(rangoInicial(new Date()).desde);
  protected readonly hasta = signal(rangoInicial(new Date()).hasta);

  protected readonly pagos = signal<PagoCuota[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly consultado = signal(false);
  protected readonly error = signal('');
  protected readonly aprobado = computed(() => totalAprobado(this.tabla.filas()));

  protected readonly tabla = new FiltroTabla<PagoCuota>(
    this.pagos,
    [
      { clave: 'recibo', titulo: 'Recibo', valor: (p) => p.recibo ?? '', filtro: 'texto' },
      { clave: 'fecha', titulo: 'Fecha de pago', valor: (p) => p.fechaPago, filtro: 'ninguno' },
      { clave: 'unidad', titulo: 'Unidad', valor: (p) => p.unidadEtiqueta, filtro: 'texto' },
      { clave: 'canal', titulo: 'Canal', valor: (p) => this.nombresCanal[p.canal] },
      { clave: 'valor', titulo: 'Valor', valor: (p) => p.monto, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => this.nombresEstado[p.estado] },
    ],
    (p) => `${p.referencia ?? ''} ${p.registradoPorNombre ?? ''}`,
  );

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  protected pesos(valor: number): string {
    return formatearPesos(valor);
  }

  protected async cargar(): Promise<void> {
    if (!this.desde() || !this.hasta()) return;
    this.cargando.set(true);
    this.error.set('');
    try {
      this.pagos.set(
        await this.api.pagos({
          estado: this.estado() ?? undefined,
          canal: this.canal() ?? undefined,
          desde: this.desde(),
          hasta: this.hasta(),
        }),
      );
      this.consultado.set(true);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected recibo(p: PagoCuota): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.recibo(p.id)));
  }

  protected soporte(p: PagoCuota): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.soporteAnulacion(p.id)));
  }

  protected async anular(p: PagoCuota): Promise<void> {
    const anulacion = await pedirAnulacion(this.dialogo, {
      titulo: `¿Anular el pago del recibo ${p.recibo}?`,
      consecuencias:
        `El pago de ${formatearPesos(p.monto)} deja de abonar a las cuentas de ` +
        `${p.unidadEtiqueta}: su deuda vuelve a subir y se recalculan los intereses. El recibo ` +
        'queda marcado como anulado y se reversa en la contabilidad con la fecha de hoy.',
      accion: 'Anular pago',
      pideDevolucion: requiereDevolucion(p.canal),
    });
    if (anulacion === null) return;
    await this.accion(async () => {
      await this.api.anularPago(
        p.id,
        { motivo: anulacion.motivo, devolucionFecha: anulacion.devolucionFecha },
        anulacion.soporte,
      );
      this.aviso.open(`Recibo ${p.recibo ?? ''} anulado.`, 'Cerrar', { duration: 5000 });
      await this.cargar();
    });
  }

  private async accion(trabajo: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await trabajo();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', { duration: 6000 });
    } finally {
      this.ocupado.set(false);
    }
  }
}
