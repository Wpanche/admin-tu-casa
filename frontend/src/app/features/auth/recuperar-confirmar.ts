import { Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { AutenticacionService } from '../../core/auth/autenticacion.service';
import { contrasenaSegura, contrasenasIguales } from '../../shared/contrasena';
import { mensajeDeError } from '../../shared/errores';
import { ReglasContrasena } from '../../shared/reglas-contrasena';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-recuperar-confirmar',
  imports: [ReactiveFormsModule, RouterLink, MatButtonModule, MatFormFieldModule, MatInputModule, MarcoAuth, ReglasContrasena, VALIDACION],
  template: `
    <tc-marco-auth
      titulo="Nueva contraseña"
      subtitulo="Si el correo está registrado, te enviamos un código."
      [cargando]="enviando()"
    >
      <form [formGroup]="formulario" (ngSubmit)="guardar()" class="flex flex-col gap-2">
        @if (!auth.email()) {
          <mat-form-field>
            <mat-label>Correo electrónico</mat-label>
            <input matInput type="email" formControlName="email" autocomplete="username" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        <mat-form-field>
          <mat-label>Código recibido</mat-label>
          <input matInput formControlName="codigo" inputmode="numeric" autocomplete="one-time-code" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Nueva contraseña</mat-label>
          <input matInput type="password" formControlName="contrasena" autocomplete="new-password" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <tc-reglas-contrasena [valor]="contrasena() ?? ''" />
        <mat-form-field class="mt-2">
          <mat-label>Confirma la contraseña</mat-label>
          <input matInput type="password" formControlName="confirmacion" autocomplete="new-password" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" [disabled]="enviando()">Cambiar contraseña</button>
        <a mat-button routerLink="/auth/recuperar">Solicitar otro código</a>
      </form>
    </tc-marco-auth>
  `,
})
export class RecuperarConfirmar {
  protected readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly enviando = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      email: [this.auth.email(), [Validators.required, Validators.email]],
      codigo: ['', [Validators.required, Validators.pattern(/^[0-9]{6}$/)]],
      contrasena: ['', [Validators.required, contrasenaSegura]],
      confirmacion: ['', Validators.required],
    },
    { validators: contrasenasIguales },
  );
  protected readonly contrasena = toSignal(this.formulario.controls.contrasena.valueChanges);

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.enviando.set(true);
    this.error.set('');
    const { email, codigo, contrasena } = this.formulario.getRawValue();
    try {
      this.auth.email.set(email.trim().toLowerCase());
      await this.auth.confirmarRecuperacion(codigo, contrasena);
      this.avisos.open('Contraseña actualizada. Ya puedes ingresar.', 'Cerrar', { duration: 5000 });
      await this.router.navigate(['/auth/login']);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
