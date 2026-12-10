import { Component, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatRadioModule } from '@angular/material/radio';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Ocupante, PeriodoResidencia } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { rangoFechaEfectiva } from './residencia';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosDialogoResidencia {
  readonly propietario: Ocupante;
  /** Periodo de residencia vigente del propietario, si está registrado. */
  readonly periodoVigente?: PeriodoResidencia;
}

/** «Cambiar residencia»: la administración marca si el propietario vive en la unidad. */
@Component({
  selector: 'tc-dialogo-residencia',
  imports: [
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatRadioModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Cambiar residencia</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <p class="m-0">{{ datos.propietario.nombreCompleto }}, propietario.</p>
        @if (datos.periodoVigente?.porConfirmar) {
          <p class="tc-aviso m-0 text-sm" role="note">
            Terminó el arriendo por el que dejó de residir. Confirma si vuelve a vivir en la unidad.
          </p>
        }
        <mat-radio-group
          formControlName="resideEnUnidad"
          class="my-2 flex flex-col gap-1"
          aria-label="¿Vive en la unidad?"
        >
          <mat-radio-button [value]="true">Vive en la unidad</mat-radio-button>
          <mat-radio-button [value]="false">No vive en la unidad</mat-radio-button>
        </mat-radio-group>
        <mat-form-field>
          <mat-label>Fecha efectiva</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaEfectiva" [max]="rango.max" [min]="rango.min ?? ''" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-hint>Desde cuándo aplica. No puede ser futura.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Motivo</mat-label>
          <textarea matInput formControlName="motivo" rows="3" maxlength="500"></textarea>
          <mat-hint>Queda en el historial de la unidad y en la auditoría.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="!valido() || ocupado()">Guardar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoResidencia {
  protected readonly datos = inject<DatosDialogoResidencia>(MAT_DIALOG_DATA);
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoResidencia, boolean>>(MatDialogRef);

  protected readonly rango = rangoFechaEfectiva(aFechaLocal(new Date()), this.datos.periodoVigente);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    // Por defecto, lo contrario de lo actual; si está por confirmar, que vuelve a vivir ahí.
    resideEnUnidad: [this.datos.periodoVigente?.porConfirmar ? true : !this.datos.propietario.resideEnUnidad],
    fechaEfectiva: [this.rango.max, [Validators.required]],
    motivo: ['', [Validators.required, Validators.maxLength(500)]],
  });
  private readonly cambios = signal(0);
  protected readonly valido = computed(() => {
    this.cambios();
    const v = this.formulario.getRawValue();
    return this.formulario.valid && v.motivo.trim().length > 0;
  });

  constructor() {
    this.formulario.valueChanges.subscribe(() => this.cambios.update((n) => n + 1));
  }

  protected async guardar(): Promise<void> {
    if (!this.valido()) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.api.cambiarResidencia(this.datos.propietario.membresiaId, {
        resideEnUnidad: v.resideEnUnidad,
        fechaEfectiva: v.fechaEfectiva,
        motivo: v.motivo.trim(),
      });
      this.ref.close(true);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
