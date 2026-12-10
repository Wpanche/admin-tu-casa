import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { RegistrosApi } from '../../core/api/registros-api';
import type { TipoVehiculo, Vehiculo } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';

export interface DatosDialogoVehiculo {
  readonly unidadId: string;
}

/** Registro de un vehículo de la unidad. Al guardarlo, quien lo registra sigue con sus documentos. */
@Component({
  selector: 'tc-dialogo-vehiculo',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, MatSelectModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Registrar vehículo</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content>
        <mat-form-field>
          <mat-label>Placa</mat-label>
          <input matInput formControlName="placa" autocomplete="off" class="uppercase" />
          <mat-hint>Ej.: ABC123</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Tipo</mat-label>
          <mat-select formControlName="tipo">
            @for (t of tipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field class="w-full">
          <mat-label>Marca y color</mat-label>
          <input matInput formControlName="marcaColor" />
          <mat-hint>Opcional. Ej.: Mazda 3 gris</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <p class="m-0 mt-2 text-sm" role="note">
          Al guardarlo te pediremos sus documentos. La administración los revisa y solo los vehículos
          aprobados participan en el sorteo de parqueaderos.
        </p>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoVehiculo {
  private readonly datos = inject<DatosDialogoVehiculo>(MAT_DIALOG_DATA);
  private readonly api = inject(RegistrosApi);
  private readonly ref = inject<MatDialogRef<DialogoVehiculo, Vehiculo>>(MatDialogRef);

  protected readonly tipos = Object.entries(NOMBRE_TIPO_VEHICULO) as [TipoVehiculo, string][];
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    placa: ['', [Validators.required, Validators.maxLength(10)]],
    tipo: ['CARRO' as TipoVehiculo],
    marcaColor: ['', [Validators.maxLength(200)]],
  });

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      const vehiculo = await this.api.registrarVehiculo(this.datos.unidadId, {
        placa: v.placa.trim(),
        tipo: v.tipo,
        marcaColor: v.marcaColor.trim() || null,
      });
      this.ref.close(vehiculo);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
