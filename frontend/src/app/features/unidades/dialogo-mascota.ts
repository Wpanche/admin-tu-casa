import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { RegistrosApi } from '../../core/api/registros-api';
import type { Mascota, MascotaEntrada } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosDialogoMascota {
  readonly unidadId: string;
  readonly mascota: Mascota | null;
}

/** Registro o edición de una mascota. Las razas potencialmente peligrosas exigen póliza. */
@Component({
  selector: 'tc-dialogo-mascota',
  imports: [SELECTOR_FECHA, ReactiveFormsModule, MatDialogModule, MatButtonModule, MatCheckboxModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>{{ datos.mascota ? 'Editar mascota' : 'Registrar mascota' }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Especie</mat-label>
          <input matInput formControlName="especie" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Raza</mat-label>
          <input matInput formControlName="raza" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Vacunas vigentes hasta</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="vacunasVigentesHasta" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-checkbox formControlName="potencialmentePeligrosa">Raza potencialmente peligrosa</mat-checkbox>
        @if (formulario.controls.potencialmentePeligrosa.value) {
          <mat-form-field>
            <mat-label>Vencimiento de la póliza de responsabilidad civil</mat-label>
            <input matInput [matDatepicker]="selectorFecha2" formControlName="polizaVence" required />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
            <mat-datepicker #selectorFecha2 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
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
export class DialogoMascota {
  protected readonly datos = inject<DatosDialogoMascota>(MAT_DIALOG_DATA);
  private readonly api = inject(RegistrosApi);
  private readonly ref = inject<MatDialogRef<DialogoMascota, Mascota>>(MatDialogRef);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: [this.datos.mascota?.nombre ?? '', [Validators.required, Validators.maxLength(200)]],
    especie: [this.datos.mascota?.especie ?? '', [Validators.required, Validators.maxLength(200)]],
    raza: [this.datos.mascota?.raza ?? '', [Validators.maxLength(200)]],
    potencialmentePeligrosa: [this.datos.mascota?.potencialmentePeligrosa ?? false],
    vacunasVigentesHasta: [this.datos.mascota?.vacunasVigentesHasta ?? ''],
    polizaVence: [this.datos.mascota?.polizaVence ?? ''],
  });

  protected async guardar(): Promise<void> {
    const v = this.formulario.getRawValue();
    if (v.potencialmentePeligrosa && !v.polizaVence) {
      this.error.set('Indica el vencimiento de la póliza.');
      return;
    }
    const entrada: MascotaEntrada = {
      nombre: v.nombre.trim(),
      especie: v.especie.trim(),
      raza: v.raza.trim() || null,
      potencialmentePeligrosa: v.potencialmentePeligrosa,
      vacunasVigentesHasta: v.vacunasVigentesHasta || null,
      polizaVence: v.potencialmentePeligrosa ? v.polizaVence : v.polizaVence || null,
    };
    this.ocupado.set(true);
    this.error.set('');
    try {
      const mascota = this.datos.mascota
        ? await this.api.actualizarMascota(this.datos.mascota.id, entrada)
        : await this.api.registrarMascota(this.datos.unidadId, entrada);
      this.ref.close(mascota);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
