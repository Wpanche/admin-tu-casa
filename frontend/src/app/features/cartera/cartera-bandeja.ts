import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatRadioModule } from '@angular/material/radio';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { PagoEnRevision } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos, NOMBRE_CANAL, NOMBRE_METODO } from './formato-cartera';
import { Vacio } from '../../shared/vacio';

/**
 * Bandeja de pagos en revisión (comprobantes y Bre-B). Para cada pago se sugieren los movimientos
 * del extracto que coinciden; al aprobar con uno de ellos el pago queda conciliado. Los órganos
 * de control la consultan sin aprobar ni rechazar (`esAdmin` falso).
 */
@Component({
  selector: 'tc-cartera-bandeja',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule, MatRadioModule, Vacio],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!esAdmin()) {
        <p class="tc-nota m-0 max-w-3xl" role="note">
          Pagos que esperan la revisión de la administración. Los consultas en solo lectura: la
          administración los aprueba o los rechaza.
        </p>
      }
      @for (item of pagos(); track item.pago.id) {
        <mat-card appearance="outlined" class="max-w-3xl">
          <mat-card-header>
            <mat-card-title
              >{{ item.pago.unidadEtiqueta }} · {{ pesos(item.pago.monto) }}</mat-card-title
            >
            <mat-card-subtitle>
              {{ canales[item.pago.canal] }} · {{ metodos[item.pago.metodo] }} · pagado el
              {{ item.pago.fechaPago | date: 'dd/MM/yyyy' }}
              @if (item.pago.registradoPorNombre) {
                · registró {{ item.pago.registradoPorNombre }}
              }
            </mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            @if (item.pago.referencia) {
              <p class="m-0">Transacción: {{ item.pago.referencia }}</p>
            }
            @if (item.sugeridos.length > 0 && !esAdmin()) {
              <p class="mb-1 mt-2">Movimientos del extracto que coinciden:</p>
              <ul class="m-0 pl-5">
                @for (m of item.sugeridos; track m.id) {
                  <li>
                    {{ m.fecha | date: 'dd/MM/yyyy' }} · {{ pesos(m.valor) }} · {{ m.banco }} ·
                    {{ m.descripcion }}
                  </li>
                }
              </ul>
            } @else if (item.sugeridos.length > 0) {
              <p class="mb-1 mt-2">Movimientos del extracto que coinciden:</p>
              <mat-radio-group
                class="flex flex-col"
                [value]="eleccion()[item.pago.id] ?? null"
                (change)="elegir(item.pago.id, $event.value)"
                [attr.aria-label]="'Movimiento para el pago de ' + item.pago.unidadEtiqueta"
              >
                @for (m of item.sugeridos; track m.id) {
                  <mat-radio-button [value]="m.id">
                    {{ m.fecha | date: 'dd/MM/yyyy' }} · {{ pesos(m.valor) }} · {{ m.banco }} ·
                    {{ m.descripcion }}
                  </mat-radio-button>
                }
                <mat-radio-button [value]="null"
                  >Aprobar sin conciliar con el extracto</mat-radio-button
                >
              </mat-radio-group>
            } @else if (esAdmin()) {
              <p class="mb-0 mt-2 text-sm">
                Ningún movimiento importado coincide. Importa el extracto del banco para
                conciliarlo, o apruébalo si ya verificaste el ingreso.
              </p>
            } @else {
              <p class="mb-0 mt-2 text-sm">Ningún movimiento importado del extracto coincide.</p>
            }
          </mat-card-content>
          @if (esAdmin() || item.pago.tieneComprobante) {
            <mat-card-actions class="flex flex-wrap gap-2">
              @if (item.pago.tieneComprobante) {
                <button mat-button type="button" (click)="verComprobante(item.pago.id)">
                  Ver comprobante
                </button>
              }
              @if (esAdmin()) {
                <button
                  mat-flat-button
                  type="button"
                  [disabled]="ocupado()"
                  (click)="aprobar(item)"
                >
                  Aprobar
                </button>
                <button
                  mat-stroked-button
                  type="button"
                  [disabled]="ocupado()"
                  (click)="rechazar(item)"
                >
                  Rechazar
                </button>
              }
            </mat-card-actions>
          }
        </mat-card>
      } @empty {
        @if (!cargando()) {
          <tc-vacio icono="payments">No hay pagos por revisar.</tc-vacio>
        }
      }
    </div>
  `,
})
export class CarteraBandeja implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  protected readonly pagos = signal<PagoEnRevision[]>([]);
  protected readonly eleccion = signal<Record<string, string | null>>({});
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;
  protected readonly canales = NOMBRE_CANAL;
  protected readonly metodos = NOMBRE_METODO;

  ngOnInit(): void {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const pagos = await this.api.bandeja();
      this.pagos.set(pagos);
      this.eleccion.set(
        Object.fromEntries(
          pagos.map((p) => [p.pago.id, p.sugeridos.length === 1 ? p.sugeridos[0].id : null]),
        ),
      );
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected elegir(pagoId: string, movimientoId: string | null): void {
    this.eleccion.update((actual) => ({ ...actual, [pagoId]: movimientoId }));
  }

  protected verComprobante(pagoId: string): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.comprobante(pagoId)));
  }

  protected aprobar(item: PagoEnRevision): Promise<void> {
    return this.accion(async () => {
      const pago = await this.api.aprobarPago(item.pago.id, this.eleccion()[item.pago.id] ?? null);
      this.aviso.open(`Pago aprobado. Recibo ${pago.recibo ?? ''}`.trim(), 'Cerrar', {
        duration: 5000,
      });
      await this.cargar();
    });
  }

  protected async rechazar(item: PagoEnRevision): Promise<void> {
    const observacion = await pedirTexto(this.dialogo, {
      titulo: `Rechazar el pago de ${item.pago.unidadEtiqueta}`,
      etiqueta: 'Motivo (lo verá el residente)',
      accion: 'Rechazar',
    });
    if (!observacion) return;
    await this.accion(async () => {
      await this.api.rechazarPago(item.pago.id, observacion);
      await this.cargar();
    });
  }

  private async accion(trabajo: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await trabajo();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
