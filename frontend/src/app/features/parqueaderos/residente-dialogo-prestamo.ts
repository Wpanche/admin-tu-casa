import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { aFechaHoraLocal } from '../../shared/fechas';
import { errorHastaPrestamo, MAX_HORAS_PRESTAMO } from './residente-formato';
import { VALIDACION } from '../../shared/validacion';

export interface DatosDialogoPrestamo {
  readonly codigoCelda: string;
}

/** Horas propuestas al abrir el diálogo; el residente las ajusta. */
const HORAS_SUGERIDAS = 2;

/** «Mi parqueadero está libre hasta…»: pide la hora de fin del préstamo (máximo 24 h). */
@Component({
  selector: 'tc-residente-dialogo-prestamo',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Prestar la celda {{ datos.codigoCelda }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p class="m-0">
          Mientras tu celda esté prestada, portería puede asignarla a visitantes del conjunto. Puedes prestarla
          máximo {{ maxHoras }} horas y cancelar el préstamo cuando quieras.
        </p>
        <mat-form-field class="w-full">
          <mat-label>Libre hasta</mat-label>
          <input matInput type="datetime-local" formControlName="hasta" [min]="minimo" [max]="maximo" required />
          <mat-hint>Si vuelves antes, avisa con «Voy llegando».</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error m-0" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">Prestar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class ResidenteDialogoPrestamo {
  protected readonly datos = inject<DatosDialogoPrestamo>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<ResidenteDialogoPrestamo, string>>(MatDialogRef);
  protected readonly maxHoras = MAX_HORAS_PRESTAMO;
  protected readonly minimo = aFechaHoraLocal(new Date());
  protected readonly maximo = aFechaHoraLocal(new Date(Date.now() + MAX_HORAS_PRESTAMO * 3_600_000));
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    hasta: [aFechaHoraLocal(new Date(Date.now() + HORAS_SUGERIDAS * 3_600_000)), Validators.required],
  });

  protected aceptar(): void {
    if (this.formulario.invalid) return;
    const hasta = new Date(this.formulario.getRawValue().hasta);
    const error = errorHastaPrestamo(hasta, new Date());
    this.error.set(error ?? '');
    if (!error) this.ref.close(hasta.toISOString());
  }
}

/** Abre el diálogo y devuelve la hora de fin en ISO 8601, o `null` si el residente cancela. */
export async function pedirFinPrestamo(dialogo: MatDialog, datos: DatosDialogoPrestamo): Promise<string | null> {
  const ref = dialogo.open<ResidenteDialogoPrestamo, DatosDialogoPrestamo, string>(ResidenteDialogoPrestamo, {
    data: datos,
    width: '32rem',
  });
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
