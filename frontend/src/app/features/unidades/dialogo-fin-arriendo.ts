import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Ocupante } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { VALIDACION } from '../../shared/validacion';

/** Un arriendo dura como máximo estos años desde su inicio (igual que en el servidor). */
export const ANIOS_MAX_ARRIENDO = 10;

/** Fechas válidas para el nuevo fin del arriendo: desde hoy (o su inicio) hasta el tope. */
export function rangoFinArriendo(hoy: string, fechaInicio: string): { min: string; max: string } {
  const [anio, mes, dia] = fechaInicio.split('-').map(Number);
  const tope = new Date(anio + ANIOS_MAX_ARRIENDO, mes - 1, dia);
  // El 29 de febrero pasa al 28 si el año del tope no es bisiesto.
  if (tope.getMonth() !== mes - 1) tope.setDate(0);
  return { min: fechaInicio > hoy ? fechaInicio : hoy, max: aFechaLocal(tope) };
}

export interface DatosDialogoFinArriendo {
  readonly arrendatario: Ocupante;
}

/** «Prorrogar arriendo»: el propietario o la administración cambian la fecha de fin. */
@Component({
  selector: 'tc-dialogo-fin-arriendo',
  imports: [
    DatePipe,
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Prorrogar arriendo</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <p class="m-0">
          {{ datos.arrendatario.nombreCompleto }}, arrendatario desde el
          {{ datos.arrendatario.fechaInicio | date: 'dd/MM/yyyy' : 'UTC' }}.
          @if (datos.arrendatario.fechaFin) {
            Hoy termina el {{ datos.arrendatario.fechaFin | date: 'dd/MM/yyyy' : 'UTC' }}.
          }
        </p>
        <mat-form-field>
          <mat-label>Nueva fecha de fin</mat-label>
          <input
            matInput
            [matDatepicker]="selectorFinArriendo"
            formControlName="fechaFin"
            [min]="rango.min"
            [max]="rango.max"
          />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFinArriendo" />
          <mat-datepicker #selectorFinArriendo />
          <mat-hint>Su hogar sigue la misma fecha. Queda en la auditoría.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Guardar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoFinArriendo {
  protected readonly datos = inject<DatosDialogoFinArriendo>(MAT_DIALOG_DATA);
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoFinArriendo, Ocupante>>(MatDialogRef);

  protected readonly rango = rangoFinArriendo(
    aFechaLocal(new Date()),
    this.datos.arrendatario.fechaInicio,
  );
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    fechaFin: [this.datos.arrendatario.fechaFin ?? '', [Validators.required]],
  });

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    this.ocupado.set(true);
    this.error.set('');
    try {
      const actualizado = await this.api.cambiarFinArriendo(this.datos.arrendatario.membresiaId, {
        fechaFin: this.formulario.getRawValue().fechaFin,
      });
      this.ref.close(actualizado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
