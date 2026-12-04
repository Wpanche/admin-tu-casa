import { Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router } from '@angular/router';
import { AutenticacionService, rutaDelPaso } from '../../core/auth/autenticacion.service';
import { contrasenaSegura, contrasenasIguales } from '../../shared/contrasena';
import { mensajeDeError } from '../../shared/errores';
import { ReglasContrasena } from '../../shared/reglas-contrasena';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

/** Primer ingreso: reemplaza la contraseña temporal de la invitación. */
@Component({
  selector: 'tc-nueva-contrasena',
  imports: [ReactiveFormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MarcoAuth, ReglasContrasena, VALIDACION],
  template: `
    <tc-marco-auth titulo="Define tu contraseña" subtitulo="Es tu primer ingreso a tuCasa." [cargando]="enviando()">
      <form [formGroup]="formulario" (ngSubmit)="guardar()" class="flex flex-col gap-2">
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
        @if (formulario.hasError('noCoinciden') && formulario.controls.confirmacion.dirty) {
          <p class="tc-error" role="alert">Las contraseñas no coinciden.</p>
        }
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" [disabled]="enviando()">Guardar y continuar</button>
      </form>
    </tc-marco-auth>
  `,
})
export class NuevaContrasena {
  private readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);

  protected readonly enviando = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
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
    try {
      const paso = await this.auth.responderReto(this.formulario.getRawValue().contrasena);
      await this.router.navigateByUrl(rutaDelPaso(paso));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
