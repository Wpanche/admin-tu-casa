import { Component, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router } from '@angular/router';
import { QRCodeComponent } from 'angularx-qrcode';
import { AutenticacionService, rutaDelPaso } from '../../core/auth/autenticacion.service';
import { CLIENTE_IDENTIDAD, type ConfiguracionTotp } from '../../core/auth/identidad';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { MarcoAuth } from './marco-auth';
import { VALIDACION } from '../../shared/validacion';

/**
 * Activa la app autenticadora. Atiende dos casos: el reto MFA_SETUP durante el
 * inicio de sesión, y la activación con sesión iniciada (obligatoria para ADMIN
 * y SUPER_ADMIN, opcional para el resto).
 */
@Component({
  selector: 'tc-configurar-mfa',
  imports: [ReactiveFormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, MarcoAuth, QRCodeComponent, VALIDACION],
  template: `
    <tc-marco-auth
      titulo="Verificación en dos pasos"
      subtitulo="Escanea el código con tu app autenticadora (Google Authenticator, Microsoft Authenticator u otra)."
      [cargando]="enviando()"
    >
      @if (totp(); as totp) {
        <div class="flex flex-col items-center gap-2">
          <qrcode role="img" aria-label="Código QR para la app autenticadora" [qrdata]="totp.uri" [width]="200" errorCorrectionLevel="M" />
          <p class="text-center text-sm">
            ¿No puedes escanearlo? Ingresa esta clave:<br />
            <code class="break-all">{{ totp.secreto }}</code>
          </p>
        </div>
        <form [formGroup]="formulario" (ngSubmit)="verificar()" class="mt-4 flex flex-col gap-2">
          <mat-form-field>
            <mat-label>Código de 6 dígitos</mat-label>
            <input matInput formControlName="codigo" inputmode="numeric" autocomplete="one-time-code" maxlength="6" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          <button mat-flat-button type="submit" [disabled]="enviando()">Activar</button>
        </form>
      } @else if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </tc-marco-auth>
  `,
})
export class ConfigurarMfa implements OnInit {
  private readonly auth = inject(AutenticacionService);
  private readonly cliente = inject(CLIENTE_IDENTIDAD);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);

  protected readonly totp = signal<ConfiguracionTotp | null>(null);
  protected readonly enviando = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    codigo: ['', [Validators.required, Validators.pattern(/^[0-9]{6}$/)]],
  });
  private enRetoDeIngreso = false;

  async ngOnInit(): Promise<void> {
    const pendiente = this.auth.totpPendiente;
    if (pendiente) {
      this.enRetoDeIngreso = true;
      this.totp.set(pendiente);
      return;
    }
    this.enviando.set(true);
    try {
      const perfil = await this.sesion.asegurar();
      this.totp.set(await this.cliente.prepararTotp(perfil.usuario.email));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }

  protected async verificar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.enviando.set(true);
    this.error.set('');
    const { codigo } = this.formulario.getRawValue();
    try {
      if (this.enRetoDeIngreso) {
        await this.router.navigateByUrl(rutaDelPaso(await this.auth.responderReto(codigo)));
      } else {
        await this.cliente.activarTotp(codigo);
        await this.router.navigateByUrl('/');
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.enviando.set(false);
    }
  }
}
