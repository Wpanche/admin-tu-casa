import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Conjunto } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-dialogo-invitar-administrador',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Invitar administrador</h2>
    <form [formGroup]="formulario" (ngSubmit)="invitar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p>{{ conjunto.nombre }}</p>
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
        <p class="text-sm">Recibirá un correo con una contraseña temporal válida por 7 días.</p>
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
export class DialogoInvitarAdministrador {
  protected readonly conjunto = inject<Conjunto>(MAT_DIALOG_DATA);
  private readonly api = inject(PlataformaApi);
  private readonly ref = inject(MatDialogRef<DialogoInvitarAdministrador>);
  private readonly avisos = inject(MatSnackBar);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
    email: ['', [Validators.required, Validators.email]],
  });

  protected async invitar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.ocupado.set(true);
    this.error.set('');
    const { nombreCompleto, email } = this.formulario.getRawValue();
    try {
      await this.api.invitarAdministrador(this.conjunto.id, {
        nombreCompleto: nombreCompleto.trim(),
        email: email.trim().toLowerCase(),
      });
      this.avisos.open('Invitación enviada.', 'Cerrar', { duration: 4000 });
      this.ref.close(true);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
