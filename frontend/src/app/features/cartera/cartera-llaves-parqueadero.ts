import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatRadioModule } from '@angular/material/radio';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import { pedirTexto } from '../../shared/dialogo-texto';
import type { PagoLlaveParqueadero } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos } from './formato-cartera';
import { Vacio } from '../../shared/vacio';

/**
 * Pagos de parqueadero por llave Bre-B que el guarda registró en la salida. Cada uno se cruza
 * con el movimiento del extracto que trae el mismo valor y la referencia de la transferencia.
 */
@Component({
  selector: 'tc-cartera-llaves-parqueadero',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule, MatRadioModule, Vacio],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @for (item of pagos(); track pagoId(item)) {
        <mat-card appearance="outlined" class="max-w-3xl">
          <mat-card-header>
            <mat-card-title
              >Cobro {{ item.linea.cobro.consecutivo }} ·
              {{ pesos(item.linea.pago?.monto ?? 0) }}</mat-card-title
            >
            <mat-card-subtitle>
              {{ item.linea.cobro.unidadEtiqueta }}
              @if (item.linea.cobro.placa) {
                · placa {{ item.linea.cobro.placa }}
              }
              · salida {{ item.linea.cobro.salida | date: 'dd/MM/yyyy HH:mm' }}
              @if (item.linea.guardaNombre) {
                · registró {{ item.linea.guardaNombre }}
              }
            </mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="m-0">Referencia: {{ item.linea.pago?.referenciaTransferencia }}</p>
            @if (item.sugeridos.length > 0) {
              <p class="mb-1 mt-2">Movimientos del extracto que coinciden:</p>
              <mat-radio-group
                class="flex flex-col"
                [value]="eleccion()[pagoId(item)] ?? null"
                (change)="elegir(pagoId(item), $event.value)"
                [attr.aria-label]="'Movimiento para el cobro ' + item.linea.cobro.consecutivo"
              >
                @for (m of item.sugeridos; track m.id) {
                  <mat-radio-button [value]="m.id">
                    {{ m.fecha | date: 'dd/MM/yyyy' }} · {{ pesos(m.valor) }} · {{ m.banco }} ·
                    {{ m.descripcion }}
                  </mat-radio-button>
                }
              </mat-radio-group>
            } @else {
              <p class="mb-0 mt-2 text-sm">
                Ningún movimiento importado coincide todavía. Importa el extracto del banco para
                conciliarlo.
              </p>
            }
          </mat-card-content>
          @if (esAdmin()) {
            <mat-card-actions class="flex flex-wrap gap-2">
              @if (item.sugeridos.length > 0) {
                <button
                  mat-flat-button
                  type="button"
                  [disabled]="ocupado() || !eleccion()[pagoId(item)]"
                  (click)="conciliar(item)"
                >
                  Conciliar
                </button>
              }
              <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(item)">
                Rechazar
              </button>
            </mat-card-actions>
          }
        </mat-card>
      } @empty {
        @if (!cargando()) {
          <tc-vacio icono="qr_code">No hay pagos de parqueadero por llave Bre-B pendientes de conciliar.</tc-vacio>
        }
      }
    </div>
  `,
})
export class CarteraLlavesParqueadero implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly parqueaderos = inject(ParqueaderosApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);
  protected readonly pagos = signal<PagoLlaveParqueadero[]>([]);
  protected readonly eleccion = signal<Record<string, string | null>>({});
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;

  ngOnInit(): void {
    void this.cargar();
  }

  protected pagoId(item: PagoLlaveParqueadero): string {
    return item.linea.pago?.id ?? item.linea.cobro.id;
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const pagos = await this.api.llavesParqueadero();
      this.pagos.set(pagos);
      this.eleccion.set(
        Object.fromEntries(
          pagos.map((p) => [this.pagoId(p), p.sugeridos.length === 1 ? p.sugeridos[0].id : null]),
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

  protected async conciliar(item: PagoLlaveParqueadero): Promise<void> {
    const movimientoId = this.eleccion()[this.pagoId(item)];
    if (!movimientoId) return;
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await this.api.conciliarLlaveParqueadero(this.pagoId(item), movimientoId);
      this.aviso.open('Pago de parqueadero conciliado', 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  /** La transferencia no aparece en el extracto: el pago se rechaza y el cobro se reabre. */
  protected async rechazar(item: PagoLlaveParqueadero): Promise<void> {
    const cobro = item.linea.cobro;
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar el pago del cobro ${cobro.consecutivo}`,
      etiqueta: 'Motivo del rechazo',
      descripcion:
        'El cobro vuelve a quedar pendiente para cargarlo a la unidad o exonerarlo. Queda registrado en la auditoría.',
      accion: 'Rechazar',
    });
    if (!motivo) return;
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await this.api.rechazarLlaveParqueadero(this.pagoId(item), motivo);
      await this.cargar();
      const aviso = this.aviso.open(`Pago rechazado. El cobro ${cobro.consecutivo} quedó pendiente.`, 'Cargar a la unidad', {
        duration: 10000,
      });
      aviso.onAction().subscribe(() => void this.cargarAUnidad(cobro.id, cobro.consecutivo));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }

  private async cargarAUnidad(cobroId: string, consecutivo: string): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await this.parqueaderos.cargarAUnidad(cobroId);
      this.aviso.open(`El cobro ${consecutivo} se cargó a la unidad visitada.`, 'Cerrar', { duration: 5000 });
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
