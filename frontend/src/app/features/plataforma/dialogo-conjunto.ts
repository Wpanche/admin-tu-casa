import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Conjunto } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-dialogo-conjunto',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Nuevo conjunto</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>NIT</mat-label>
          <input matInput formControlName="nit" />
          <mat-hint>Sin puntos; con dígito de verificación separado por guion.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Dirección</mat-label>
          <input matInput formControlName="direccion" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Ciudad</mat-label>
          <input matInput formControlName="ciudad" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Teléfono (opcional)</mat-label>
          <input matInput formControlName="telefono" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Correo de la administración (opcional)</mat-label>
          <input matInput type="email" formControlName="emailAdministracion" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Crear</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoConjunto {
  private readonly api = inject(PlataformaApi);
  private readonly ref = inject<MatDialogRef<DialogoConjunto, Conjunto>>(MatDialogRef);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.maxLength(200)]],
    nit: ['', [Validators.required, Validators.pattern(/^[0-9]{6,12}(-[0-9])?$/)]],
    direccion: ['', Validators.required],
    ciudad: ['', Validators.required],
    telefono: [''],
    emailAdministracion: ['', Validators.email],
  });

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.ocupado.set(true);
    this.error.set('');
    const v = this.formulario.getRawValue();
    try {
      const creado = await this.api.crearConjunto({
        nombre: v.nombre.trim(),
        nit: v.nit.trim(),
        direccion: v.direccion.trim(),
        ciudad: v.ciudad.trim(),
        telefono: v.telefono.trim() || null,
        emailAdministracion: v.emailAdministracion.trim() || null,
      });
      this.ref.close(creado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
