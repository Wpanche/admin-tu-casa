import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Acceso, UnidadPorteria } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AvisoPrivacidad } from './aviso-privacidad';
import { VALIDACION } from '../../shared/validacion';
import { documentoValido, LARGO_NOMBRE, limpiarDocumento, limpiarPlaca, placaValida } from './validacion-porteria';

/** Ingreso manual de un domicilio o un proveedor hacia una unidad. */
@Component({
  selector: 'tc-dialogo-acceso-manual',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatCheckboxModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    AvisoPrivacidad,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Ingreso a {{ unidad.torreBloque }} {{ unidad.numero }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="registrar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <tc-aviso-privacidad class="mb-3" />
        <mat-button-toggle-group formControlName="tipo" aria-label="Tipo de ingreso" class="mb-3 self-start">
          <mat-button-toggle value="DOMICILIO">Domicilio</mat-button-toggle>
          <mat-button-toggle value="PROVEEDOR">Proveedor</mat-button-toggle>
        </mat-button-toggle-group>
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombrePersona" maxlength="120" autocomplete="off" cdkFocusInitial />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <div class="flex gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Documento (opcional)</mat-label>
            <input matInput formControlName="documento" autocomplete="off" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Placa (opcional)</mat-label>
            <input matInput formControlName="placa" maxlength="10" autocomplete="off" autocapitalize="characters" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <mat-form-field>
          <mat-label>Observaciones (opcional)</mat-label>
          <input matInput formControlName="observaciones" maxlength="500" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-checkbox formControlName="documentoVerificado">Verifiqué el documento de identidad físico.</mat-checkbox>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions>
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar ingreso</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoAccesoManual {
  protected readonly unidad = inject<UnidadPorteria>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoAccesoManual, Acceso>>(MatDialogRef);
  private readonly api = inject(PorteriaApi);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['DOMICILIO' as 'DOMICILIO' | 'PROVEEDOR', Validators.required],
    nombrePersona: [
      '',
      [Validators.required, Validators.minLength(LARGO_NOMBRE.min), Validators.maxLength(LARGO_NOMBRE.max)],
    ],
    documento: ['', documentoValido],
    placa: ['', placaValida],
    observaciones: [''],
    documentoVerificado: [false],
  });

  protected async registrar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.registrarAccesoManual({
          unidadId: this.unidad.id,
          tipo: v.tipo,
          nombrePersona: v.nombrePersona.trim(),
          documento: limpiarDocumento(v.documento) || null,
          placa: limpiarPlaca(v.placa) || null,
          documentoVerificado: v.documentoVerificado,
          observaciones: v.observaciones.trim() || null,
        }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
