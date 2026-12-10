import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import {
  type AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  type ValidationErrors,
  type ValidatorFn,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { correoConDominio, VALIDACION } from '../../shared/validacion';
import { SeccionLogo } from './seccion-logo';

type Campo = 'nombre' | 'nit' | 'direccion' | 'ciudad' | 'telefono' | 'email_administracion';

/** Cómo se presenta cada dato; la etiqueta y el valor vienen del servidor. */
interface DetalleCampo {
  tipo: 'text' | 'tel' | 'email';
  autocompletar: string;
  teclado?: 'numeric' | 'tel' | 'email';
  ayuda?: string;
  /** Ocupa toda la fila. */
  ancho?: boolean;
}

const DETALLE: Record<Campo, DetalleCampo> = {
  nombre: { tipo: 'text', autocompletar: 'organization', ancho: true },
  nit: {
    tipo: 'text',
    autocompletar: 'off',
    teclado: 'numeric',
    ayuda: 'Sin puntos; el dígito de verificación va tras un guion.',
  },
  direccion: { tipo: 'text', autocompletar: 'street-address', ancho: true },
  ciudad: { tipo: 'text', autocompletar: 'address-level2' },
  telefono: {
    tipo: 'tel',
    autocompletar: 'tel',
    teclado: 'tel',
    ayuda: 'Fijo o celular; puede llevar + y el indicativo.',
  },
  email_administracion: { tipo: 'email', autocompletar: 'email', teclado: 'email' },
};

const GRUPOS: readonly { titulo: string; campos: readonly Campo[] }[] = [
  { titulo: 'Identificación', campos: ['nombre', 'nit'] },
  { titulo: 'Ubicación', campos: ['direccion', 'ciudad'] },
  { titulo: 'Contacto de la administración', campos: ['telefono', 'email_administracion'] },
];

/** Mismo formato que valida el servidor, con un mensaje que dice cómo corregirlo. */
function formato(patron: RegExp, mensaje: string): ValidatorFn {
  return (control: AbstractControl): ValidationErrors | null => {
    const valor = String(control.value ?? '').trim();
    return !valor || patron.test(valor) ? null : { formato: mensaje };
  };
}

/** Datos generales del conjunto: nombre, NIT, dirección y contacto. */
@Component({
  selector: 'tc-seccion-general',
  imports: [
    ReactiveFormsModule,
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    VALIDACION,
    SeccionLogo,
  ],
  template: `
    <tc-seccion-logo class="mb-4 block" [soloLectura]="soloLectura()" />
    <form [formGroup]="formulario" (ngSubmit)="proponer()" class="tc-general">
      @for (grupo of grupos; track grupo.titulo) {
        <fieldset class="tc-general-grupo">
          <legend>{{ grupo.titulo }}</legend>
          <div class="tc-general-campos">
            @for (campo of grupo.campos; track campo) {
              @let d = detalle[campo];
              <mat-form-field [class.tc-general-ancho]="d.ancho">
                <mat-label>{{ etiqueta(campo) }}</mat-label>
                <input
                  matInput
                  [formControlName]="campo"
                  [type]="d.tipo"
                  [attr.autocomplete]="d.autocompletar"
                  [attr.inputmode]="d.teclado ?? null"
                />
                @if (pendientes().has(campo)) {
                  <mat-hint>Hay una solicitud pendiente para este dato.</mat-hint>
                } @else if (d.ayuda) {
                  <mat-hint>{{ d.ayuda }}</mat-hint>
                }
                <mat-error tcErrorCampo />
              </mat-form-field>
            }
          </div>
        </fieldset>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div class="flex flex-wrap items-center gap-3">
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
          <span class="tc-secundario text-sm">Al guardar se te pide el motivo del cambio.</span>
        </div>
      }
    </form>
  `,
  styles: `
    .tc-general {
      display: flex;
      flex-direction: column;
      gap: 1.5rem;
      max-width: 48rem;
      padding-top: 1rem;
    }
    .tc-general-grupo {
      margin: 0;
      padding: 0;
      border: 0;
    }
    .tc-general-grupo legend {
      margin-bottom: 0.5rem;
      padding: 0;
      font: var(--mat-sys-title-small);
    }
    .tc-general-campos {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.25rem 1rem;
    }
    .tc-general-ancho {
      grid-column: 1 / -1;
    }
    @media (max-width: 599px) {
      .tc-general-campos {
        grid-template-columns: minmax(0, 1fr);
      }
    }
  `,
})
export class SeccionGeneral {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly grupos = GRUPOS;
  protected readonly detalle = DETALLE;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.maxLength(200)]],
    nit: [
      '',
      [
        Validators.required,
        formato(
          /^[0-9]{6,12}(-[0-9])?$/,
          'Escribe entre 6 y 12 números, sin puntos; el dígito de verificación va con guion.',
        ),
      ],
    ],
    direccion: ['', [Validators.required, Validators.maxLength(200)]],
    ciudad: ['', [Validators.required, Validators.maxLength(200)]],
    telefono: [
      '',
      [formato(/^\+?[0-9 ]{7,20}$/, 'Escribe entre 7 y 20 números; puede empezar con +.')],
    ],
    email_administracion: ['', [correoConDominio]],
  });

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'GENERAL')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () =>
      new Set(
        this.parametros()
          .filter((p) => p.pendiente)
          .map((p) => p.parametro.replace('general.', '')),
      ),
  );

  constructor() {
    effect(() => {
      for (const p of this.parametros()) {
        const campo = p.parametro.replace('general.', '') as Campo;
        const control = this.formulario.controls[campo];
        control.setValue(p.valor === null ? '' : String(p.valor));
        if (this.soloLectura() || p.pendiente || this.configuracion().solicitudOperacion)
          control.disable();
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
      if (nuevo !== anterior)
        cambios.push({ parametro: p.parametro, valor: nuevo === '' ? null : nuevo });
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
