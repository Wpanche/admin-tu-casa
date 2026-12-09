import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ReservasExternasApi } from '../../core/api/reservas-externas-api';
import { ErrorApi } from '../../core/api/tipos';
import type { ReservaExternaPublica } from '../../core/api/tipos';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { mensajeDeError } from '../../shared/errores';
import { pesos } from '../../shared/formato';
import { VALIDACION } from '../../shared/validacion';
import {
  franjaReservaExterna,
  NOMBRE_ESTADO_PAGO_EXTERNO,
  NOMBRE_ESTADO_RESERVA_EXTERNA,
} from './etiquetas-reservas-externas';

/** Qué significa cada estado para quien reservó. */
const EXPLICACION: Record<ReservaExternaPublica['estado'], string> = {
  SOLICITADA:
    'La administración revisará tu solicitud y te escribiremos con su respuesta. Mientras tanto la franja queda separada para ti.',
  APROBADA: 'La administración aprobó tu reserva. Págala dentro del plazo para confirmarla.',
  PAGO_EN_REVISION:
    'Recibimos el reporte de tu transferencia. La administración la verificará y te escribiremos.',
  CONFIRMADA: 'Tu reserva está confirmada. Presenta tu documento en portería.',
  RECHAZADA: 'La administración no aprobó esta solicitud.',
  CANCELADA: 'Esta reserva se canceló.',
  VENCIDA: 'Esta reserva venció. Si aún te interesa, haz una nueva solicitud.',
};

/**
 * Página de quien reservó sin vivir en el conjunto (enlace que le llegó por correo): estado de
 * la reserva, pago con Wompi o con la llave Bre-B del conjunto y cancelación.
 */
@Component({
  selector: 'tc-reserva-externa',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
  template: `
    <main class="mx-auto flex w-full max-w-2xl flex-col gap-4 p-4">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
      }
      @if (noValido()) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title><h1 class="m-0 text-2xl">Enlace no válido</h1></mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="mb-0">
              Este enlace no existe o la reserva ya no está disponible. Si crees que es un error,
              escríbele a la administración del conjunto.
            </p>
          </mat-card-content>
        </mat-card>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (reserva(); as r) {
        <header>
          <p class="tc-secundario m-0">{{ r.conjuntoNombre }} · reserva de {{ r.nombre }}</p>
          <h1 class="m-0 text-2xl">{{ franja(r) }}</h1>
        </header>
        <p class="m-0">
          <span class="tc-pastilla" [class.tc-ok]="r.estado === 'CONFIRMADA'">{{
            estados[r.estado]
          }}</span>
        </p>
        <p class="m-0" role="status">{{ explicacion[r.estado] }}</p>
        @if (r.motivo) {
          <p class="m-0"><strong>Motivo:</strong> {{ r.motivo }}</p>
        }
        <dl class="tc-datos-reserva">
          <div>
            <dt>Valor</dt>
            <dd>{{ r.valor ? pesos(r.valor) : 'Sin costo' }}</dd>
          </div>
          <div>
            <dt>Desde</dt>
            <dd>{{ r.desde | date: 'dd/MM/yyyy HH:mm' }}</dd>
          </div>
          <div>
            <dt>Hasta</dt>
            <dd>{{ r.hasta | date: 'dd/MM/yyyy HH:mm' }}</dd>
          </div>
          @if (r.puedePagar && r.pagarAntes) {
            <div>
              <dt>Paga antes del</dt>
              <dd>{{ r.pagarAntes | date: 'dd/MM/yyyy HH:mm' }}</dd>
            </div>
          }
        </dl>

        @if (r.puedePagar) {
          <mat-card appearance="outlined">
            <mat-card-content class="!pt-4">
              <h2 class="tc-titulo-seccion mt-0">Pagar {{ pesos(r.valor) }}</h2>
              @if (r.wompi) {
                <p class="tc-secundario">
                  Con tarjeta, PSE o Nequi en la página segura de Wompi. Al terminar vuelves aquí.
                </p>
                <button
                  mat-flat-button
                  type="button"
                  [disabled]="ocupado()"
                  (click)="pagarConWompi()"
                >
                  Pagar con Wompi
                </button>
              }
              @if (r.llaveBreb; as llave) {
                <h3 class="mb-1 mt-4 text-base font-medium">Transferencia a la llave Bre-B</h3>
                <p class="m-0">
                  Llave <strong class="select-all">{{ llave.llave }}</strong>
                  @if (llave.titular) {
                    · a nombre de {{ llave.titular }}
                  }
                  @if (llave.banco) {
                    · {{ llave.banco }}
                  }
                </p>
                <p class="tc-secundario">
                  Transfiere exactamente {{ pesos(r.valor) }} y escribe la referencia o el número de
                  aprobación que te dio tu banco. La administración la verifica.
                </p>
                <form
                  [formGroup]="transferencia"
                  (ngSubmit)="reportar()"
                  class="flex flex-wrap items-start gap-2"
                >
                  <mat-form-field class="min-w-0 flex-1">
                    <mat-label>Referencia de la transferencia</mat-label>
                    <input matInput formControlName="referencia" maxlength="60" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <button mat-stroked-button type="submit" [disabled]="ocupado()">
                    Ya transferí
                  </button>
                </form>
              }
            </mat-card-content>
          </mat-card>
        }

        @if (r.pagos.length) {
          <section aria-labelledby="titulo-pagos">
            <h2 id="titulo-pagos" class="tc-titulo-seccion">Pagos</h2>
            <ul class="m-0 flex list-none flex-col gap-1 p-0">
              @for (p of r.pagos; track p.id) {
                <li class="text-sm">
                  {{ p.creadoEn | date: 'dd/MM/yyyy HH:mm' }} ·
                  {{ p.metodo === 'WOMPI' ? 'Wompi' : 'Llave Bre-B' }} · {{ pesos(p.monto) }} ·
                  {{ estadosPago[p.estado] }}
                  @if (p.motivoRechazo) {
                    ({{ p.motivoRechazo }})
                  }
                </li>
              }
            </ul>
          </section>
        }

        @if (r.puedeCancelar) {
          <div class="flex justify-end">
            <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">
              Cancelar mi reserva
            </button>
          </div>
        }
      }
    </main>
  `,
  styles: `
    .tc-datos-reserva {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr));
      gap: 0.75rem;
      margin: 0;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font-variant-numeric: tabular-nums;
      }
    }
  `,
})
export class ReservaExternaPagina {
  readonly token = input.required<string>();

  private readonly api = inject(ReservasExternasApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly pesos = pesos;
  protected readonly franja = franjaReservaExterna;
  protected readonly estados = NOMBRE_ESTADO_RESERVA_EXTERNA;
  protected readonly estadosPago = NOMBRE_ESTADO_PAGO_EXTERNO;
  protected readonly explicacion = EXPLICACION;
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly noValido = signal(false);
  protected readonly error = signal('');
  protected readonly reserva = signal<ReservaExternaPublica | null>(null);

  protected readonly transferencia = inject(NonNullableFormBuilder).group({
    referencia: ['', [Validators.required, Validators.minLength(4), Validators.maxLength(60)]],
  });

  constructor() {
    effect(() => {
      const token = this.token();
      untracked(() => void this.cargar(token));
    });
  }

  private async cargar(token: string): Promise<void> {
    this.cargando.set(true);
    try {
      let reserva = await this.api.consultar(token);
      // Al volver del checkout el webhook puede no haber llegado: se pregunta a Wompi.
      if (reserva.pagos.some((p) => p.metodo === 'WOMPI' && p.estado === 'PENDIENTE')) {
        reserva = await this.api.verificarPago(token);
      }
      this.reserva.set(reserva);
    } catch (error) {
      if (error instanceof ErrorApi && error.estado === 404) this.noValido.set(true);
      else this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async hacer(accion: () => Promise<ReservaExternaPublica>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.reserva.set(await accion());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async pagarConWompi(): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const enlace = await this.api.pagarConWompi(this.token());
      window.location.assign(enlace.url);
    } catch (error) {
      this.error.set(mensajeDeError(error));
      this.ocupado.set(false);
    }
  }

  protected async reportar(): Promise<void> {
    if (this.transferencia.invalid) {
      this.transferencia.markAllAsTouched();
      return;
    }
    const referencia = this.transferencia.getRawValue().referencia.trim();
    await this.hacer(() => this.api.reportarTransferencia(this.token(), referencia));
    if (!this.error()) this.transferencia.reset();
  }

  protected async cancelar(): Promise<void> {
    const ok = await confirmar(this.dialogo, {
      titulo: 'Cancelar la reserva',
      mensaje:
        'La franja queda libre para otras personas. Para volver a reservar debes pedirla de nuevo.',
      accion: 'Cancelar la reserva',
    });
    if (ok) await this.hacer(() => this.api.cancelarComoExterno(this.token()));
  }
}
