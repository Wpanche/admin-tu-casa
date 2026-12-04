import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { TipoUnidad, Unidad } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';

/** Corrige torre, número y tipo de una unidad (cambio directo, sin aprobación). */
@Component({
  selector: 'tc-dialogo-unidad',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSelectModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Editar unidad</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <mat-form-field>
          <mat-label>Torre o bloque</mat-label>
          <input matInput formControlName="torreBloque" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Número</mat-label>
          <input matInput formControlName="numero" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Tipo</mat-label>
          <mat-select formControlName="tipo">
            @for (t of tipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <p class="text-sm">El coeficiente se cambia desde el borrador de coeficientes.</p>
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
export class DialogoUnidad {
  private readonly unidad = inject<Unidad>(MAT_DIALOG_DATA);
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoUnidad, Unidad>>(MatDialogRef);

  protected readonly tipos = Object.entries(NOMBRE_TIPO_UNIDAD) as [TipoUnidad, string][];
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    torreBloque: [this.unidad.torreBloque, [Validators.maxLength(40)]],
    numero: [this.unidad.numero, [Validators.required, Validators.maxLength(40)]],
    tipo: [this.unidad.tipo as TipoUnidad, [Validators.required]],
  });

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.ocupado.set(true);
    this.error.set('');
    const { torreBloque, numero, tipo } = this.formulario.getRawValue();
    try {
      this.ref.close(
        await this.api.actualizarUnidad(this.unidad.id, { torreBloque: torreBloque.trim(), numero: numero.trim(), tipo }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
