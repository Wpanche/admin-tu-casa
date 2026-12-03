import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router } from '@angular/router';
import { AutenticacionService, rutaDelPaso } from '../../core/auth/autenticacion.service';
import { mensajeDeError } from '../../shared/errores';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-verificar-mfa',
  imports: [ReactiveFormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MarcoAuth, VALIDACION],
  template: `
    <tc-marco-auth titulo="Verificación en dos pasos" subtitulo="Ingresa el código de tu app autenticadora." [cargando]="enviando()">
      <form [formGroup]="formulario" (ngSubmit)="verificar()" class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Código de 6 dígitos</mat-label>
          <input matInput formControlName="codigo" inputmode="numeric" autocomplete="one-time-code" maxlength="6" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" [disabled]="enviando()">Verificar</button>
      </form>
    </tc-marco-auth>
  `,
})
export class VerificarMfa {
  private readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);

  protected readonly enviando = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    codigo: ['', [Validators.required, Validators.pattern(/^[0-9]{6}$/)]],
  });

  protected async verificar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.enviando.set(true);
    this.error.set('');
    try {
      const paso = await this.auth.responderReto(this.formulario.getRawValue().codigo);
      await this.router.navigateByUrl(rutaDelPaso(paso));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
