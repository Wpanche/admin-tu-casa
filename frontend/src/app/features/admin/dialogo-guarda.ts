import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Miembro } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-dialogo-guarda',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Invitar guarda de portería</h2>
    <form [formGroup]="formulario" (ngSubmit)="invitar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <mat-form-field>
          <mat-label>Nombre completo</mat-label>
          <input matInput formControlName="nombreCompleto" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Correo electrónico</mat-label>
          <input matInput type="email" formControlName="email" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Invitar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoGuarda {
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoGuarda, Miembro>>(MatDialogRef);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
    email: ['', [Validators.required, Validators.email]],
  });

  /** Nombre que escribió el administrador (para avisar si la cuenta existente conserva otro). */
  readonly nombreEscrito = signal('');

  protected async invitar(): Promise<void> {
    if (this.formulario.invalid) return;
    const { nombreCompleto, email } = this.formulario.getRawValue();
    this.nombreEscrito.set(nombreCompleto.trim());
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.invitarGuarda({ nombreCompleto: nombreCompleto.trim(), email: email.trim().toLowerCase() }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
