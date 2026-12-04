import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

const CAMPOS = ['nombre', 'nit', 'direccion', 'ciudad', 'telefono', 'email_administracion'] as const;
type Campo = (typeof CAMPOS)[number];

/** Datos generales del conjunto: nombre, NIT, dirección y contacto. */
@Component({
  selector: 'tc-seccion-general',
  imports: [ReactiveFormsModule, MatFormFieldModule, MatInputModule, MatButtonModule, VALIDACION],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="proponer()" class="flex max-w-xl flex-col gap-1 pt-4">
      @for (campo of campos; track campo) {
        <mat-form-field>
          <mat-label>{{ etiqueta(campo) }}</mat-label>
          <input matInput [formControlName]="campo" />
          @if (pendientes().has(campo)) {
            <mat-hint>Hay una solicitud pendiente para este dato.</mat-hint>
          }
        </mat-form-field>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
      <div>
        <button mat-flat-button type="submit" [disabled]="ocupado() || soloLectura()">
          {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
        </button>
      </div>
      }
    </form>
  `,
})
export class SeccionGeneral {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly campos = CAMPOS;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.maxLength(200)]],
    nit: ['', [Validators.required, Validators.pattern(/^[0-9]{6,12}(-[0-9])?$/)]],
    direccion: ['', [Validators.required, Validators.maxLength(200)]],
    ciudad: ['', [Validators.required, Validators.maxLength(200)]],
    telefono: ['', [Validators.pattern(/^\+?[0-9 ]{7,20}$/)]],
    email_administracion: ['', [Validators.email]],
  });

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'GENERAL')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () => new Set(this.parametros().filter((p) => p.pendiente).map((p) => p.parametro.replace('general.', ''))),
  );

  constructor() {
    effect(() => {
      for (const p of this.parametros()) {
        const campo = p.parametro.replace('general.', '') as Campo;
        const control = this.formulario.controls[campo];
        control.setValue(p.valor === null ? '' : String(p.valor));
        if (this.soloLectura() || p.pendiente || this.configuracion().solicitudOperacion) control.disable();
        else control.enable();
      }
    });
  }

  protected etiqueta(campo: Campo): string {
    return this.parametros().find((p) => p.parametro === `general.${campo}`)?.etiqueta ?? campo;
  }

  protected async proponer(): Promise<void> {
    const cambios: CambioPropuesto[] = [];
    for (const p of this.parametros()) {
      const campo = p.parametro.replace('general.', '') as Campo;
      const control = this.formulario.controls[campo];
      if (control.disabled) continue;
      const nuevo = control.value.trim();
      const anterior = p.valor === null ? '' : String(p.valor);
      if (nuevo !== anterior) cambios.push({ parametro: p.parametro, valor: nuevo === '' ? null : nuevo });
    }
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, cambios));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
