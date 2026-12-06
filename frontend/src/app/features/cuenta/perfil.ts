import { Component, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { CuentaApi } from '../../core/api/cuenta-api';
import { CLIENTE_IDENTIDAD } from '../../core/auth/identidad';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

@Component({
  selector: 'tc-perfil',
  imports: [ReactiveFormsModule, RouterLink, MatButtonModule, MatCardModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h1 class="text-2xl">Mi perfil</h1>
    <div class="flex max-w-xl flex-col gap-4">
      <mat-card appearance="outlined">
        <mat-card-header><mat-card-title>Datos personales</mat-card-title></mat-card-header>
        <mat-card-content class="!pt-4">
          <form [formGroup]="datos" (ngSubmit)="guardarDatos()" class="flex flex-col gap-2">
            <mat-form-field>
              <mat-label>Nombre completo</mat-label>
              <input matInput formControlName="nombreCompleto" autocomplete="name" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Teléfono</mat-label>
              <input matInput formControlName="telefono" autocomplete="tel" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Documento de identidad</mat-label>
              <input matInput formControlName="documentoIdentidad" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button mat-flat-button type="submit" class="self-start" [disabled]="ocupado()">Guardar</button>
          </form>
        </mat-card-content>
      </mat-card>

      <mat-card appearance="outlined">
        <mat-card-header>
          <mat-card-title>Correo electrónico</mat-card-title>
          <mat-card-subtitle>Actual: {{ sesion.perfil()?.usuario?.email }}</mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-4">
          @if (!esperandoCodigo()) {
            <form [formGroup]="correo" (ngSubmit)="cambiarEmail()" class="flex flex-col gap-2">
              <mat-form-field>
                <mat-label>Nuevo correo</mat-label>
                <input matInput type="email" formControlName="email" autocomplete="email" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-stroked-button type="submit" class="self-start" [disabled]="ocupado()">
                Enviar código de verificación
              </button>
            </form>
          } @else {
            <form [formGroup]="verificacion" (ngSubmit)="confirmarEmail()" class="flex flex-col gap-2">
              <p>Te enviamos un código al nuevo correo. El cambio se aplica al confirmarlo.</p>
              <mat-form-field>
                <mat-label>Código</mat-label>
                <input matInput formControlName="codigo" inputmode="numeric" autocomplete="one-time-code" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-flat-button type="submit" class="self-start" [disabled]="ocupado()">
                Confirmar
              </button>
            </form>
          }
        </mat-card-content>
      </mat-card>
      <mat-card appearance="outlined">
        <mat-card-header>
          <mat-card-title>Mis datos</mat-card-title>
          <mat-card-subtitle>Ley 1581 de 2012 (habeas data)</mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-2">
          <p>
            Descarga una copia de todo lo que guardamos de ti, o pide consultar, corregir o
            suprimir tus datos y revocar tu autorización.
          </p>
        </mat-card-content>
        <mat-card-actions>
          <a mat-stroked-button routerLink="/cuenta/mis-datos">Ir a Mis datos</a>
        </mat-card-actions>
      </mat-card>
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </div>
  `,
})
export class PerfilCuenta implements OnInit {
  protected readonly sesion = inject(SesionService);
  private readonly api = inject(CuentaApi);
  private readonly cliente = inject(CLIENTE_IDENTIDAD);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly esperandoCodigo = signal(false);
  protected readonly datos = this.fb.group({
    nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
    telefono: ['', Validators.maxLength(30)],
    documentoIdentidad: ['', Validators.maxLength(30)],
  });
  protected readonly correo = this.fb.group({ email: ['', [Validators.required, Validators.email]] });
  protected readonly verificacion = this.fb.group({
    codigo: ['', [Validators.required, Validators.pattern(/^[0-9]{6}$/)]],
  });

  async ngOnInit(): Promise<void> {
    const { usuario } = await this.sesion.asegurar();
    this.datos.setValue({
      nombreCompleto: usuario.nombreCompleto,
      telefono: usuario.telefono ?? '',
      documentoIdentidad: usuario.documentoIdentidad ?? '',
    });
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

  protected guardarDatos(): Promise<void> {
    return this.ejecutar(async () => {
      const { nombreCompleto, telefono, documentoIdentidad } = this.datos.getRawValue();
      await this.api.actualizarPerfil({
        nombreCompleto: nombreCompleto.trim(),
        telefono: telefono.trim() || null,
        documentoIdentidad: documentoIdentidad.trim() || null,
      });
      await this.sesion.cargar();
      this.avisos.open('Datos actualizados.', 'Cerrar', { duration: 4000 });
    });
  }

  protected cambiarEmail(): Promise<void> {
    return this.ejecutar(async () => {
      const resultado = await this.cliente.cambiarEmail(this.correo.getRawValue().email.trim().toLowerCase());
      if (resultado === 'CONFIRMAR_CODIGO') {
        this.esperandoCodigo.set(true);
      } else {
        await this.sincronizar();
      }
    });
  }

  protected confirmarEmail(): Promise<void> {
    return this.ejecutar(async () => {
      await this.cliente.confirmarEmail(this.verificacion.getRawValue().codigo);
      await this.sincronizar();
      this.esperandoCodigo.set(false);
      this.correo.reset();
      this.verificacion.reset();
    });
  }

  private async sincronizar(): Promise<void> {
    await this.api.sincronizarEmail();
    await this.sesion.cargar();
    this.avisos.open('Correo actualizado.', 'Cerrar', { duration: 4000 });
  }
}
