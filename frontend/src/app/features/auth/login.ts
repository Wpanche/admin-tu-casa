import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AutenticacionService, rutaDelPaso } from '../../core/auth/autenticacion.service';
import { ErrorIdentidad } from '../../core/auth/identidad';
import { mensajeDeError } from '../../shared/errores';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-login',
  imports: [
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MarcoAuth,
    VALIDACION,
  ],
  template: `
    <tc-marco-auth
      titulo="Ingresar a tuCasa"
      subtitulo="Usa tu correo y contraseña registrados en el conjunto."
      [cargando]="enviando()"
    >
      <form [formGroup]="formulario" (ngSubmit)="ingresar()" class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Correo electrónico</mat-label>
          <input matInput type="email" formControlName="email" autocomplete="username" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Contraseña</mat-label>
          <input
            matInput
            [type]="verClave() ? 'text' : 'password'"
            formControlName="contrasena"
            autocomplete="current-password"
          />
          <button
            mat-icon-button
            matSuffix
            type="button"
            [attr.aria-label]="verClave() ? 'Ocultar clave' : 'Mostrar clave'"
            [attr.aria-pressed]="verClave()"
            (click)="verClave.set(!verClave())"
          >
            <mat-icon>{{ verClave() ? 'visibility_off' : 'visibility' }}</mat-icon>
          </button>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <button mat-flat-button type="submit" class="mt-1" [disabled]="enviando()">Ingresar</button>
        <a mat-button routerLink="/auth/recuperar">¿Olvidaste tu contraseña?</a>
      </form>
    </tc-marco-auth>
  `,
})
export class Login {
  private readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);
  private readonly ruta = inject(ActivatedRoute);

  protected readonly enviando = signal(false);
  protected readonly verClave = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    email: ['', [Validators.required, Validators.email]],
    contrasena: ['', Validators.required],
  });

  protected async ingresar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.enviando.set(true);
    this.error.set('');
    const { email, contrasena } = this.formulario.getRawValue();
    try {
      const paso = await this.auth.iniciarSesion(email.trim().toLowerCase(), contrasena);
      const retorno = this.ruta.snapshot.queryParamMap.get('retorno');
      const destino = paso.tipo === 'LISTO' && retorno?.startsWith('/') ? retorno : rutaDelPaso(paso);
      await this.router.navigateByUrl(destino);
    } catch (error) {
      if (error instanceof ErrorIdentidad && error.motivo === 'INVITACION_VENCIDA') {
        await this.router.navigate(['/auth/invitacion-vencida']);
        return;
      }
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
