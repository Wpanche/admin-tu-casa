import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  type MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ComunidadApi } from '../../core/api/comunidad-api';
import type { LlaveBreB, Reserva } from '../../core/api/tipos';
import { CampoArchivo } from '../../shared/campo-archivo';
import { mensajeDeError } from '../../shared/errores';
import { pesos } from '../../shared/formato';
import { VALIDACION } from '../../shared/validacion';

export interface DatosPagoReserva {
  readonly reserva: Reserva;
  /** Llave Bre-B del conjunto, o `null` si no la tiene habilitada. */
  readonly llave: LlaveBreB | null;
}

/**
 * Pago del alquiler de una zona: muestra a dónde transferir (la llave Bre-B del conjunto, si la
 * tiene) y recibe el comprobante. La reserva queda pendiente hasta que la administración verifica
 * el pago. Devuelve la reserva actualizada, o `undefined` si se cerró sin reportar.
 */
@Component({
  selector: 'tc-dialogo-pago-reserva',
  imports: [
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Pagar la reserva</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      <p class="m-0">
        {{ r.zonaNombre }} · {{ r.fecha | date: 'EEEE d MMM' }} de {{ r.horaInicio.slice(0, 5) }} a
        {{ r.horaFin.slice(0, 5) }}
      </p>
      <p class="tc-valor-pago m-0">
        <span class="tc-secundario block">Valor a pagar</span>
        <strong>{{ pesos(r.valor) }}</strong>
      </p>

      @if (r.pagoDevueltoMotivo) {
        <div class="tc-nota tc-nota-atencion" role="status">
          <mat-icon>error</mat-icon>
          <p>
            La administración no pudo verificar tu pago anterior: {{ r.pagoDevueltoMotivo }}.
            Revísalo y vuelve a enviar el comprobante.
          </p>
        </div>
      }

      @if (datos.llave; as llave) {
        <section class="tc-llave" aria-label="Llave Bre-B del conjunto">
          <p class="m-0">Transfiere desde tu banco o billetera a la llave Bre-B:</p>
          <div class="flex flex-wrap items-center gap-2">
            <strong class="tc-llave-valor">{{ llave.llave }}</strong>
            <button mat-stroked-button type="button" (click)="copiar(llave.llave)">
              <mat-icon>{{ copiada() ? 'check' : 'content_copy' }}</mat-icon>
              {{ copiada() ? 'Copiada' : 'Copiar' }}
            </button>
          </div>
          @if (llave.titular || llave.banco) {
            <p class="tc-secundario m-0">
              {{ llave.titular }}{{ llave.titular && llave.banco ? ' · ' : '' }}{{ llave.banco }}
            </p>
          }
        </section>
      } @else {
        <div class="tc-nota">
          <mat-icon>info</mat-icon>
          <p>Paga el valor exacto por el medio que indique la administración del conjunto.</p>
        </div>
      }

      <form [formGroup]="formulario" class="flex flex-col gap-1">
        <tc-campo-archivo
          etiqueta="Comprobante del pago"
          accept="application/pdf,image/jpeg,image/png"
          [(archivo)]="comprobante"
        />
        @if (faltaComprobante()) {
          <p class="tc-error m-0" role="alert">Adjunta el comprobante (PDF o foto).</p>
        }
        <mat-form-field class="mt-2">
          <mat-label>Número de la transferencia (opcional)</mat-label>
          <input matInput formControlName="referencia" maxlength="60" autocomplete="off" />
          <mat-hint>Aparece en el comprobante; ayuda a encontrar el pago más rápido.</mat-hint>
        </mat-form-field>
      </form>
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
      <button mat-flat-button type="button" [disabled]="ocupado()" (click)="enviar()">
        Enviar comprobante
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .tc-valor-pago strong {
      font: var(--mat-sys-headline-small);
      font-weight: 700;
      font-variant-numeric: tabular-nums;
    }

    .tc-llave {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      padding: 1rem;
      border-radius: 0.75rem;
      background: color-mix(in oklab, var(--mat-sys-primary) 8%, var(--mat-sys-surface));
    }

    .tc-llave-valor {
      font: var(--mat-sys-title-large);
      overflow-wrap: anywhere;
    }
  `,
})
export class DialogoPagoReserva {
  protected readonly datos = inject<DatosPagoReserva>(MAT_DIALOG_DATA);
  private readonly ref = inject(MatDialogRef<DialogoPagoReserva, Reserva>);
  private readonly api = inject(ComunidadApi);

  protected readonly r = this.datos.reserva;
  protected readonly pesos = pesos;
  protected readonly formulario = inject(NonNullableFormBuilder).group({ referencia: [''] });
  protected comprobante: File | null = null;
  protected readonly faltaComprobante = signal(false);
  protected readonly copiada = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected async copiar(texto: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(texto);
      this.copiada.set(true);
    } catch {
      // Sin permiso para el portapapeles: la llave sigue visible para copiarla a mano.
    }
  }

  protected async enviar(): Promise<void> {
    this.faltaComprobante.set(!this.comprobante);
    if (!this.comprobante) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      const reserva = await this.api.reportarPagoReserva(
        this.r.id,
        this.formulario.getRawValue().referencia,
        this.comprobante,
      );
      this.ref.close(reserva);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}

/**
 * Abre el pago de la reserva con la llave Bre-B del conjunto. Devuelve la reserva con el pago
 * reportado, o `undefined` si la persona cerró sin enviar el comprobante.
 */
export async function pagarReserva(
  dialogo: MatDialog,
  api: ComunidadApi,
  reserva: Reserva,
): Promise<Reserva | undefined> {
  let llave: LlaveBreB | null = null;
  try {
    llave = await api.llavePagoReservas();
  } catch {
    // Sin la llave, el diálogo pide pagar como indique la administración.
  }
  const ref = dialogo.open<DialogoPagoReserva, DatosPagoReserva, Reserva>(DialogoPagoReserva, {
    data: { reserva, llave },
    width: '32rem',
    maxWidth: '95vw',
    autoFocus: 'dialog',
  });
  return firstValueFrom(ref.afterClosed());
}
