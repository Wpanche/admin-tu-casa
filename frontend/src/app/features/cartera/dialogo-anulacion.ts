import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { CampoArchivo } from '../../shared/campo-archivo';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { VALIDACION } from '../../shared/validacion';

/** Mismos límites que la API (`MOTIVO_REQUERIDO`, `MOTIVO_INVALIDO`). */
export const MOTIVO_MINIMO = 10;
export const MOTIVO_MAXIMO = 500;

export interface DatosDialogoAnulacion {
  readonly titulo: string;
  /** Qué pasa al anular, en palabras de la persona que administra. */
  readonly consecuencias: string;
  readonly accion: string;
  /** Algo que conviene saber antes de confirmar (por ejemplo, que el fondo quedará en negativo). */
  readonly advertencia?: string;
  /** Pagos en línea y de recaudo bancario: la devolución se hace por fuera y se declara aquí. */
  readonly pideDevolucion?: boolean;
}

export interface Anulacion {
  readonly motivo: string;
  readonly devolucionFecha: string | null;
  readonly soporte: File | null;
}

/** Pide el motivo de una anulación y, si aplica, la fecha y el soporte de la devolución. */
@Component({
  selector: 'tc-dialogo-anulacion',
  imports: [
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    CampoArchivo,
    SELECTOR_FECHA,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>{{ datos.titulo }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p>{{ datos.consecuencias }}</p>
        @if (datos.advertencia) {
          <p class="tc-aviso-error m-0" role="alert">
            <strong>Atención:</strong> {{ datos.advertencia }}
          </p>
        }
        <p>Se avisará al consejo y a la revisoría fiscal. La anulación no se puede deshacer.</p>
        <mat-form-field class="w-full">
          <mat-label>Motivo de la anulación</mat-label>
          <textarea matInput formControlName="motivo" rows="3" [attr.maxlength]="maximo"></textarea>
          <mat-hint
            >Entre {{ minimo }} y {{ maximo }} caracteres. Lo verán los residentes.</mat-hint
          >
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (datos.pideDevolucion) {
          <p>
            tuCasa no devuelve el dinero: haz la devolución por fuera (en la pasarela o en el banco)
            y registra aquí cuándo la hiciste y su soporte.
          </p>
          <mat-form-field>
            <mat-label>Día de la devolución</mat-label>
            <input
              matInput
              [matDatepicker]="selectorDevolucion"
              formControlName="devolucionFecha"
              [max]="hoy"
            />
            <mat-datepicker-toggle matIconSuffix [for]="selectorDevolucion" />
            <mat-datepicker #selectorDevolucion />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        <tc-campo-archivo
          [etiqueta]="
            datos.pideDevolucion
              ? 'Soporte de la devolución'
              : 'Soporte de la anulación (si lo tienes)'
          "
          accept="application/pdf,image/png,image/jpeg"
          [obligatorio]="!!datos.pideDevolucion"
          [(archivo)]="soporte"
        />
        @if (faltaSoporte()) {
          <p class="tc-error" role="alert">Adjunta el soporte de la devolución.</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">{{ datos.accion }}</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoAnulacion {
  protected readonly datos = inject<DatosDialogoAnulacion>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoAnulacion, Anulacion>>(MatDialogRef);
  protected readonly minimo = MOTIVO_MINIMO;
  protected readonly maximo = MOTIVO_MAXIMO;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly soporte = signal<File | null>(null);
  protected readonly faltaSoporte = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    motivo: [
      '',
      [
        Validators.required,
        Validators.minLength(MOTIVO_MINIMO),
        Validators.maxLength(MOTIVO_MAXIMO),
      ],
    ],
    devolucionFecha: ['', this.datos.pideDevolucion ? [Validators.required] : []],
  });

  /** Solo llega con el formulario válido (`ValidarAlEnviar`); falta revisar el soporte. */
  protected aceptar(): void {
    const motivo = this.formulario.controls.motivo.value.trim();
    this.faltaSoporte.set(!!this.datos.pideDevolucion && this.soporte() === null);
    if (motivo.length < MOTIVO_MINIMO) {
      this.formulario.controls.motivo.setValue(motivo);
      return;
    }
    if (this.faltaSoporte()) return;
    const fecha = this.formulario.controls.devolucionFecha.value;
    this.ref.close({
      motivo,
      devolucionFecha: this.datos.pideDevolucion && fecha ? fecha : null,
      soporte: this.soporte(),
    });
  }
}

/** Abre el diálogo y devuelve lo escrito, o `null` si la persona cancela. */
export async function pedirAnulacion(
  dialogo: MatDialog,
  datos: DatosDialogoAnulacion,
): Promise<Anulacion | null> {
  const ref = dialogo.open<DialogoAnulacion, DatosDialogoAnulacion, Anulacion>(DialogoAnulacion, {
    data: datos,
    width: '34rem',
  });
  // «Cancelar» (`mat-dialog-close` sin valor) cierra con '': también es cancelar.
  return (await firstValueFrom(ref.afterClosed())) || null;
}
