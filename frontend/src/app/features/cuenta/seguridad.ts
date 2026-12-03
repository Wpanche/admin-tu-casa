import { Component, inject, OnInit, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { AutenticacionService } from '../../core/auth/autenticacion.service';
import { CLIENTE_IDENTIDAD } from '../../core/auth/identidad';
import { NotificacionesPushService } from '../../core/push/notificaciones-push.service';
import { SesionService } from '../../core/sesion/sesion.service';
import { contrasenaSegura, contrasenasIguales } from '../../shared/contrasena';
import { mensajeDeError } from '../../shared/errores';
import { ReglasContrasena } from '../../shared/reglas-contrasena';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-seguridad',
  imports: [ReactiveFormsModule, RouterLink, MatButtonModule, MatCardModule, MatFormFieldModule, MatInputModule, ReglasContrasena, VALIDACION],
  template: `
    <h1 class="text-2xl">Seguridad</h1>
    <div class="flex max-w-xl flex-col gap-4">
      <mat-card appearance="outlined">
        <mat-card-header><mat-card-title>Cambiar contraseña</mat-card-title></mat-card-header>
        <mat-card-content class="!pt-4">
          <form [formGroup]="formulario" (ngSubmit)="cambiarContrasena()" class="flex flex-col gap-2">
            <mat-form-field>
              <mat-label>Contraseña actual</mat-label>
              <input matInput type="password" formControlName="actual" autocomplete="current-password" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Nueva contraseña</mat-label>
              <input matInput type="password" formControlName="contrasena" autocomplete="new-password" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <tc-reglas-contrasena [valor]="contrasena() ?? ''" />
            <mat-form-field class="mt-2">
              <mat-label>Confirma la nueva contraseña</mat-label>
              <input matInput type="password" formControlName="confirmacion" autocomplete="new-password" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button mat-flat-button type="submit" class="self-start" [disabled]="ocupado()">
              Cambiar contraseña
            </button>
          </form>
        </mat-card-content>
      </mat-card>

      <mat-card appearance="outlined">
        <mat-card-header>
          <mat-card-title>Verificación en dos pasos</mat-card-title>
          <mat-card-subtitle>{{ mfaActivo() ? 'Activa' : 'Inactiva' }}</mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-4">
          @if (!mfaActivo()) {
            <a mat-flat-button routerLink="/auth/configurar-mfa">Activar app autenticadora</a>
          } @else if (sesion.perfil()?.mfaRequerido) {
            <p>Tu rol exige la verificación en dos pasos; no se puede desactivar.</p>
          } @else {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="desactivarMfa()">Desactivar</button>
          }
        </mat-card-content>
      </mat-card>

      <mat-card appearance="outlined">
        <mat-card-header><mat-card-title>Sesiones</mat-card-title></mat-card-header>
        <mat-card-content class="!pt-4">
          <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="cerrarTodas()">
            Cerrar sesión en todos los dispositivos
          </button>
        </mat-card-content>
      </mat-card>
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </div>
  `,
})
export class Seguridad implements OnInit {
  protected readonly sesion = inject(SesionService);
  private readonly cliente = inject(CLIENTE_IDENTIDAD);
  private readonly auth = inject(AutenticacionService);
  private readonly router = inject(Router);
  private readonly push = inject(NotificacionesPushService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly mfaActivo = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      actual: ['', Validators.required],
      contrasena: ['', [Validators.required, contrasenaSegura]],
      confirmacion: ['', Validators.required],
    },
    { validators: contrasenasIguales },
  );
  protected readonly contrasena = toSignal(this.formulario.controls.contrasena.valueChanges);

  async ngOnInit(): Promise<void> {
    await this.ejecutar(async () => this.mfaActivo.set(await this.cliente.totpActivo()));
  }

  private async ejecutar(operacion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await operacion();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected cambiarContrasena(): Promise<void> {
    return this.ejecutar(async () => {
      const { actual, contrasena } = this.formulario.getRawValue();
      await this.cliente.cambiarContrasena(actual, contrasena);
      this.formulario.reset();
      this.avisos.open('Contraseña actualizada.', 'Cerrar', { duration: 4000 });
    });
  }

  protected desactivarMfa(): Promise<void> {
    return this.ejecutar(async () => {
      await this.cliente.desactivarTotp();
      this.mfaActivo.set(false);
    });
  }

  protected cerrarTodas(): Promise<void> {
    return this.ejecutar(async () => {
      await this.push.desactivar().catch(() => undefined);
      await this.auth.cerrarSesion(true);
      this.sesion.limpiar();
      await this.router.navigate(['/auth/login']);
    });
  }
}
