import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';
import { CarteraApi, type PagoManual } from '../../core/api/cartera-api';
import type {
  CanalCuotas,
  EstadoCuentaCartera,
  MediosPagoCuota,
  MetodoPagoCuota,
} from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos, leerMonto, NOMBRE_METODO } from './formato-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosPagoCuota {
  readonly estado: EstadoCuentaCartera;
  readonly medios: MediosPagoCuota;
}

const NOMBRE_CANAL_CUOTA: Record<CanalCuotas, string> = {
  WOMPI: 'Pagar en línea',
  LLAVE_BRE_B: 'Llave Bre-B',
  COMPROBANTE: 'Subir comprobante',
};

/** Métodos que el residente declara al subir un comprobante (los demás llegan por otros canales). */
const METODOS_COMPROBANTE: readonly MetodoPagoCuota[] = [
  'TRANSFERENCIA',
  'CONSIGNACION',
  'PSE',
  'NEQUI',
  'DAVIPLATA',
  'OTRO',
];

/**
 * Pago de la cuota de administración por los canales que el conjunto habilitó: Wompi (redirige
 * al checkout), transferencia a la llave Bre-B o comprobante. Los dos últimos quedan en revisión
 * hasta que la administración los aprueba. Devuelve `true` si registró un pago.
 */
@Component({
  selector: 'tc-dialogo-pago-cuota',
  imports: [
    SELECTOR_FECHA,
    CampoArchivo,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Pagar la administración · {{ datos.estado.unidadEtiqueta }}</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      <p class="m-0">
        Saldo pendiente: <strong>{{ pesos(datos.estado.saldoPendiente) }}</strong>. Referencia de
        pago de tu unidad:
        <strong>{{ datos.estado.referenciaPago }}</strong>
      </p>
      <mat-button-toggle-group
        [value]="canal()"
        (change)="canal.set($event.value)"
        aria-label="Canal de pago"
      >
        @for (c of datos.medios.canales; track c) {
          <mat-button-toggle [value]="c">{{ canales[c] }}</mat-button-toggle>
        }
      </mat-button-toggle-group>

      @switch (canal()) {
        @case ('WOMPI') {
          <p class="m-0">
            Pagas el saldo pendiente con PSE, tarjeta, Nequi o Daviplata en la página segura de
            Wompi. El pago se aplica a tu estado de cuenta en cuanto Wompi lo confirma.
          </p>
        }
        @case ('LLAVE_BRE_B') {
          <div class="tc-aviso">
            <p class="m-0">
              Transfiere desde tu banco a la llave <strong>{{ datos.medios.llave }}</strong>
              @if (datos.medios.titular) {
                a nombre de {{ datos.medios.titular }}
              }
              @if (datos.medios.banco) {
                ({{ datos.medios.banco }})
              }
              y escribe en la descripción la referencia
              <strong>{{ datos.estado.referenciaPago }}</strong>.
            </p>
          </div>
        }
        @case ('COMPROBANTE') {
          <p class="m-0">Adjunta el soporte de la transferencia o consignación (PDF o imagen).</p>
        }
      }

      @if (canal() !== 'WOMPI') {
        <form [formGroup]="formulario" class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          <mat-form-field>
            <mat-label>Valor pagado</mat-label>
            <input matInput formControlName="monto" inputmode="numeric" />
            <span matTextPrefix>$&nbsp;</span>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Fecha del pago</mat-label>
            <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaPago" [max]="hoy" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          @if (canal() === 'COMPROBANTE') {
            <mat-form-field>
              <mat-label>Medio</mat-label>
              <mat-select formControlName="metodo">
                @for (m of metodos; track m) {
                  <mat-option [value]="m">{{ nombreMetodo[m] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <mat-form-field>
            <mat-label>Número de la transacción</mat-label>
            <input matInput formControlName="referencia" maxlength="80" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </form>
        <tc-campo-archivo
          [etiqueta]="canal() === 'COMPROBANTE' ? 'Comprobante' : 'Soporte (opcional)'"
          accept="application/pdf,image/png,image/jpeg"
          [obligatorio]="canal() === 'COMPROBANTE'"
          [(archivo)]="archivo"
        />
      }
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" [mat-dialog-close]="false">Cancelar</button>
      <button
        mat-flat-button
        type="button"
        [disabled]="enviando() || !puedeEnviar()"
        (click)="enviar()"
      >
        {{
          canal() === 'WOMPI'
            ? 'Ir a pagar ' + pesos(datos.estado.saldoPendiente)
            : 'Registrar pago'
        }}
      </button>
    </mat-dialog-actions>
  `,
})
export class DialogoPagoCuota {
  protected readonly datos = inject<DatosPagoCuota>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoPagoCuota, boolean>>(MatDialogRef);
  private readonly api = inject(CarteraApi);
  protected readonly canales = NOMBRE_CANAL_CUOTA;
  protected readonly metodos = METODOS_COMPROBANTE;
  protected readonly nombreMetodo = NOMBRE_METODO;
  protected readonly pesos = formatearPesos;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly canal = signal<CanalCuotas | null>(this.datos.medios.canales[0] ?? null);
  protected readonly enviando = signal(false);
  protected readonly error = signal<string | null>(null);
  private readonly archivo = signal<File | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    monto: [
      this.datos.estado.saldoPendiente > 0 ? String(this.datos.estado.saldoPendiente) : '',
      Validators.required,
    ],
    fechaPago: [this.hoy, Validators.required],
    metodo: ['TRANSFERENCIA' as MetodoPagoCuota, Validators.required],
    referencia: [''],
  });

  protected puedeEnviar(): boolean {
    const canal = this.canal();
    if (canal === 'WOMPI') return this.datos.estado.saldoPendiente > 0;
    if (canal === null || this.formulario.invalid) return false;
    return canal !== 'COMPROBANTE' || this.archivo() !== null;
  }

  protected async enviar(): Promise<void> {
    const canal = this.canal();
    if (!canal || !this.puedeEnviar()) return;
    this.enviando.set(true);
    this.error.set(null);
    try {
      if (canal === 'WOMPI') {
        const enlace = await this.api.pagarWompi(this.datos.estado.unidadId, null);
        window.location.assign(enlace.url);
        return;
      }
      const valores = this.formulario.getRawValue();
      const monto = leerMonto(valores.monto);
      if (monto === null) {
        this.error.set('Escribe el valor pagado en pesos, sin decimales.');
        return;
      }
      const pago: PagoManual = {
        unidadId: this.datos.estado.unidadId,
        monto,
        fechaPago: valores.fechaPago,
        referencia: valores.referencia.trim() || null,
        cuentaCobroId: null,
      };
      const archivo = this.archivo();
      if (canal === 'COMPROBANTE' && archivo) {
        await this.api.registrarComprobante(pago, valores.metodo, archivo);
      } else {
        await this.api.registrarPagoLlave(pago, archivo);
      }
      this.ref.close(true);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.enviando.set(false);
    }
  }
}

export async function pagarCuota(dialogo: MatDialog, datos: DatosPagoCuota): Promise<boolean> {
  const ref = dialogo.open<DialogoPagoCuota, DatosPagoCuota, boolean>(DialogoPagoCuota, {
    data: datos,
    width: '36rem',
  });
  return (await firstValueFrom(ref.afterClosed())) === true;
}
