import { Component, inject } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import type { AppDomicilios, AppDomiciliosEntrada } from '../../../core/api/tipos';
import { VALIDACION } from '../../../shared/validacion';

/** Nombre y URL de eventos de una app de domicilios. La URL debe ser https. */
@Component({
  selector: 'tc-dialogo-app-domicilios',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>{{ app ? 'Editar ' + app.nombre : 'Registrar app de domicilios' }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" maxlength="80" cdkFocusInitial />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>URL de eventos</mat-label>
          <input matInput formControlName="urlEventos" type="url" maxlength="500" />
          <mat-hint>tuCasa envía aquí las entradas y salidas, firmadas con el secreto.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">{{ app ? 'Guardar' : 'Registrar' }}</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoAppDomicilios {
  protected readonly app = inject<AppDomicilios | null>(MAT_DIALOG_DATA);
  private readonly ref =
    inject<MatDialogRef<DialogoAppDomicilios, AppDomiciliosEntrada>>(MatDialogRef);

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: [this.app?.nombre ?? '', [Validators.required, Validators.minLength(2), Validators.maxLength(80)]],
    urlEventos: [
      this.app?.urlEventos ?? '',
      [Validators.required, Validators.pattern(/^https:\/\/[^\s/]+\.[^\s]+$/)],
    ],
  });

  protected guardar(): void {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    this.ref.close({ nombre: v.nombre.trim(), urlEventos: v.urlEventos.trim() });
  }
}
