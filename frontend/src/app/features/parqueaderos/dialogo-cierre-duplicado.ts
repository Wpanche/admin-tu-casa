import { Component, inject } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type {
  CierrePagoDuplicado,
  PagoDuplicado,
  ResolucionPagoDuplicado,
} from '../../core/api/tipos';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { formatearPesos } from './residente-formato';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export const NOMBRE_RESOLUCION_DUPLICADO: Record<ResolucionPagoDuplicado, string> = {
  DEVUELTO: 'Devuelto a quien pagó',
  ABONADO_A_UNIDAD: 'Abonado a otra obligación de la unidad',
  OTRO: 'Otra resolución',
};

/** Cierre de un pago duplicado: resolución, motivo y fecha. El cierre es definitivo. */
@Component({
  selector: 'tc-dialogo-cierre-duplicado',
  imports: [
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Cerrar pago duplicado</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p class="m-0">
          {{ pesos(duplicado.monto) }} del cobro {{ duplicado.cobroConsecutivo }}
          ({{ duplicado.unidadEtiqueta }}). Registra cómo se resolvió: el cierre queda en la
          auditoría y no se puede reabrir.
        </p>
        <mat-form-field class="w-full">
          <mat-label>Resolución</mat-label>
          <mat-select formControlName="resolucion">
            @for (r of resoluciones; track r[0]) {
              <mat-option [value]="r[0]">{{ r[1] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="w-full">
          <mat-label>Motivo</mat-label>
          <textarea matInput formControlName="motivo" rows="3" maxlength="1000"></textarea>
          <mat-hint>Por ejemplo, el número del reembolso o la obligación a la que se abonó.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="w-full sm:w-56">
          <mat-label>Fecha de la resolución</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaResolucion" [max]="hoy" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">Cerrar pago</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoCierreDuplicado {
  protected readonly duplicado = inject<PagoDuplicado>(MAT_DIALOG_DATA);
  private readonly ref =
    inject<MatDialogRef<DialogoCierreDuplicado, CierrePagoDuplicado>>(MatDialogRef);
  protected readonly pesos = formatearPesos;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly resoluciones = Object.entries(NOMBRE_RESOLUCION_DUPLICADO) as [
    ResolucionPagoDuplicado,
    string,
  ][];
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    resolucion: ['' as ResolucionPagoDuplicado | '', Validators.required],
    motivo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(1000)]],
    fechaResolucion: [this.hoy, Validators.required],
  });

  protected aceptar(): void {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const { resolucion, motivo, fechaResolucion } = this.formulario.getRawValue();
    if (!resolucion) return;
    this.ref.close({ resolucion, motivo: motivo.trim(), fechaResolucion });
  }
}
