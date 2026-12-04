import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, ParametroConfiguracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

/** Administradores del conjunto: agregar o retirar (con aprobación del consejo en operación). */
@Component({
  selector: 'tc-seccion-administradores',
  imports: [ReactiveFormsModule, MatFormFieldModule, MatInputModule, MatButtonModule, VALIDACION],
  template: `
    <ul class="m-0 list-none p-0 pt-4">
      @for (p of administradores(); track p.parametro) {
        <li class="flex flex-wrap items-center gap-2 py-1">
          <span>{{ p.valor }}</span>
          @if (p.pendiente || pendiente(p)) {
            <span class="text-sm">Retiro en aprobación</span>
          } @else if (!soloLectura()) {
            <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(p)">Retirar</button>
          }
        </li>
      }
    </ul>
    @if (!soloLectura()) {
      <form [formGroup]="formulario" (ngSubmit)="agregar()" class="mt-4 flex max-w-xl flex-col gap-1">
        <h2 class="text-lg">Agregar administrador</h2>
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
        <div>
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Invitar' }}
          </button>
        </div>
      </form>
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
  `,
})
export class SeccionAdministradores {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
    email: ['', [Validators.required, Validators.email]],
  });

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  protected readonly administradores = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'ADMINISTRADORES')?.parametros ?? [],
  );
  private readonly pendientes = computed(
    () =>
      new Set(
        this.configuracion()
          .secciones.flatMap((s) => s.parametros)
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );

  protected pendiente(p: ParametroConfiguracion): boolean {
    return this.pendientes().has(`${p.parametro}.retirar`);
  }

  protected async retirar(p: ParametroConfiguracion): Promise<void> {
    await this.proponer([{ parametro: `${p.parametro}.retirar`, valor: true }], 'Retirar administrador');
  }

  protected async agregar(): Promise<void> {
    if (this.formulario.invalid) return;
    const { nombreCompleto, email } = this.formulario.getRawValue();
    const enviado = await this.proponer(
      [{ parametro: `administrador.agregar.${email.trim().toLowerCase()}`, valor: nombreCompleto.trim() }],
      'Agregar administrador',
    );
    if (enviado) this.formulario.reset();
  }

  private async proponer(cambios: CambioPropuesto[], titulo: string): Promise<boolean> {
    const motivo = await pedirTexto(this.dialogo, { titulo, etiqueta: 'Motivo', accion: 'Confirmar' });
    if (motivo === null) return false;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, cambios));
      return true;
    } catch (error) {
      this.error.set(mensajeDeError(error));
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }
}
