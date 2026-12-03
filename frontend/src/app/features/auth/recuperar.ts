import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';
import { AutenticacionService } from '../../core/auth/autenticacion.service';
import { mensajeDeError } from '../../shared/errores';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-recuperar',
  imports: [ReactiveFormsModule, RouterLink, MatButtonModule, MatFormFieldModule, MatInputModule, MarcoAuth, VALIDACION],
  template: `
    <tc-marco-auth titulo="Recuperar contraseña" subtitulo="Te enviaremos un código a tu correo." [cargando]="enviando()">
      <form [formGroup]="formulario" (ngSubmit)="enviar()" class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Correo electrónico</mat-label>
          <input matInput type="email" formControlName="email" autocomplete="username" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" [disabled]="enviando()">Enviar código</button>
        <a mat-button routerLink="/auth/login">Volver a ingresar</a>
      </form>
    </tc-marco-auth>
  `,
})
export class Recuperar {
  private readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);

  protected readonly enviando = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    email: [this.auth.email(), [Validators.required, Validators.email]],
  });

  protected async enviar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.enviando.set(true);
    this.error.set('');
    try {
      await this.auth.solicitarRecuperacion(this.formulario.getRawValue().email.trim().toLowerCase());
      await this.router.navigate(['/auth/recuperar/confirmar']);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
