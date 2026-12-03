import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { Comprobante } from '../../core/api/tipos';
import { ErrorApi } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import {
  describirEstadoPago,
  formatearMinutos,
  formatearPesos,
  NOMBRE_ESTADO_COBRO,
  NOMBRE_METODO_PAGO,
} from './residente-formato';

/**
 * Comprobante público del parqueadero de un visitante (enlace del QR o retorno de Wompi).
 * No requiere sesión ni muestra datos personales de los residentes. Se puede imprimir.
 */
@Component({
  selector: 'tc-comprobante-publico',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule],
  template: `
    <main class="mx-auto flex w-full max-w-lg flex-col gap-3 p-4">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando comprobante" />
      }
      @if (noEncontrado()) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title><h1 class="m-0 text-2xl">Comprobante no encontrado</h1></mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="mb-0">
              No encontramos este comprobante. Revisa que el enlace esté completo o pide en portería que te lo
              compartan de nuevo.
            </p>
          </mat-card-content>
        </mat-card>
      } @else if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
        <div>
          <button mat-stroked-button type="button" (click)="cargar()">Intentar de nuevo</button>
        </div>
      }

      @if (comprobante(); as c) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title><h1 class="m-0 text-xl">{{ c.conjuntoNombre }}</h1></mat-card-title>
            <mat-card-subtitle>NIT {{ c.conjuntoNit }}</mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-3 flex flex-col gap-3">
            <div>
              <h2 class="m-0 text-lg">Comprobante de parqueadero</h2>
              <p class="m-0">N.º {{ c.consecutivo }}</p>
            </div>

            <p class="m-0">
              <span class="tc-pastilla" [class.tc-ok]="c.estado !== 'PENDIENTE'" [class.tc-mal]="c.estado === 'PENDIENTE'">
                {{ estados[c.estado] }}
              </span>
            </p>
            @if (c.estado === 'PENDIENTE') {
              <div class="tc-aviso print:hidden" role="status">
                <p class="m-0">
                  Si acabas de pagar en línea, el pago puede tardar unos segundos en confirmarse. Actualiza para ver
                  el estado más reciente.
                </p>
                <button mat-stroked-button type="button" class="mt-2" [disabled]="cargando()" (click)="cargar()">
                  Actualizar estado
                </button>
              </div>
            }

            <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt>Celda</dt>
              <dd class="m-0">{{ c.parqueaderoCodigo }}</dd>
              <dt>Placa</dt>
              <dd class="m-0">{{ c.placa ?? 'Sin placa' }}</dd>
              <dt>Vehículo</dt>
              <dd class="m-0">{{ tipos[c.tipoVehiculo] }}</dd>
              <dt>Entrada</dt>
              <dd class="m-0">{{ c.entrada | date: 'dd/MM/yyyy HH:mm' }}</dd>
              <dt>Salida</dt>
              <dd class="m-0">{{ c.salida | date: 'dd/MM/yyyy HH:mm' }}</dd>
              <dt>Tiempo total</dt>
              <dd class="m-0">{{ minutos(c.minutosTotales) }}</dd>
              <dt>Tiempo cobrado</dt>
              <dd class="m-0">{{ minutos(c.minutosCobrados) }}</dd>
              <dt class="font-medium">Valor</dt>
              <dd class="m-0 text-xl font-medium">{{ pesos(c.valorFinal) }}</dd>
            </dl>

            <section aria-labelledby="pagos-comprobante">
              <h2 id="pagos-comprobante" class="m-0 text-base font-medium">Pagos</h2>
              <ul class="m-0 flex list-none flex-col gap-2 p-0 pt-1">
                @for (p of c.pagos; track p.id) {
                  <li class="flex flex-col">
                    <span>{{ metodos[p.metodo] }} · {{ pesos(p.monto) }}</span>
                    <span class="text-sm">
                      {{ estadoPago(p) }} · {{ p.actualizadoEn | date: 'dd/MM/yyyy HH:mm' }} · Ref. {{ p.referencia }}
                    </span>
                    @if (p.estado === 'PENDIENTE' && (p.metodo === 'WOMPI_OTRO' || p.metodo === 'WOMPI_NEQUI')) {
                      <button mat-button type="button" class="self-start print:hidden" [disabled]="cargando()" (click)="cargar()">
                        Actualizar estado del pago
                      </button>
                    }
                  </li>
                } @empty {
                  <li>
                    @switch (c.estado) {
                      @case ('EXONERADO') { Sin pagos: el conjunto exoneró este cobro. }
                      @case ('CARGADO_A_UNIDAD') { Sin pagos aquí: el valor se carga a la cuenta de la unidad visitada. }
                      @default { Aún no hay pagos registrados. }
                    }
                  </li>
                }
              </ul>
            </section>
          </mat-card-content>
          <mat-card-actions class="print:hidden">
            <button mat-flat-button type="button" (click)="imprimir()">Imprimir</button>
          </mat-card-actions>
        </mat-card>
        <p class="m-0 text-center text-sm">Generado por tuCasa</p>
      }
    </main>
  `,
})
export class ComprobantePublico {
  readonly token = input.required<string>();

  private readonly api = inject(ParqueaderosApi);
  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly estados = NOMBRE_ESTADO_COBRO;
  protected readonly metodos = NOMBRE_METODO_PAGO;
  protected readonly estadoPago = describirEstadoPago;
  protected readonly pesos = formatearPesos;
  protected readonly minutos = formatearMinutos;

  protected readonly comprobante = signal<Comprobante | null>(null);
  protected readonly cargando = signal(false);
  protected readonly noEncontrado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      this.token();
      untracked(() => void this.cargar());
    });
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.comprobante.set(await this.api.comprobante(this.token()));
      this.noEncontrado.set(false);
    } catch (error) {
      // 422: el token no tiene el formato esperado; igual que un comprobante inexistente.
      if (error instanceof ErrorApi && (error.estado === 404 || error.estado === 422)) {
        this.comprobante.set(null);
        this.noEncontrado.set(true);
      } else {
        this.error.set(mensajeDeError(error));
      }
    } finally {
      this.cargando.set(false);
    }
  }

  protected imprimir(): void {
    window.print();
  }
}
