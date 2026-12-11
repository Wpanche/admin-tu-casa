import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormControl, FormGroup, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type {
  CambioPropuesto,
  Configuracion,
  SeccionConfiguracion,
  Solicitud,
} from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { CampoPesos } from '../../shared/campo-pesos';

/** Cómo se edita un parámetro simple de una sección. */
export type CampoEscalar =
  | {
      readonly campo: string;
      readonly tipo: 'entero';
      readonly min: number;
      readonly max: number;
      /** Vacío se envía como ``null`` (p. ej. "sin umbral"). */
      readonly anulable?: boolean;
      /** Valor en pesos: se escribe con separador de miles. */
      readonly pesos?: boolean;
    }
  | { readonly campo: string; readonly tipo: 'booleano' }
  | { readonly campo: string; readonly tipo: 'texto'; readonly patron?: RegExp }
  | { readonly campo: string; readonly tipo: 'porcentaje' }
  | {
      readonly campo: string;
      readonly tipo: 'opcion';
      readonly opciones: readonly (readonly [string, string])[];
      readonly anulable?: boolean;
    };

type Control = FormControl<string | boolean>;

function aControl(campo: CampoEscalar): Control {
  if (campo.tipo === 'booleano')
    return new FormControl<string | boolean>(false, { nonNullable: true });
  const validadores = [];
  if (campo.tipo === 'entero') {
    validadores.push(Validators.min(campo.min), Validators.max(campo.max));
    if (!campo.anulable) validadores.push(Validators.required);
  }
  if (campo.tipo === 'texto' && campo.patron) validadores.push(Validators.pattern(campo.patron));
  if (campo.tipo === 'porcentaje') {
    validadores.push(
      Validators.min(0),
      Validators.max(100),
      Validators.pattern(/^\d+(\.\d{1,2})?$/),
    );
  }
  if (campo.tipo === 'opcion' && !campo.anulable) validadores.push(Validators.required);
  return new FormControl<string | boolean>('', { nonNullable: true, validators: validadores });
}

/** Valor del formulario tal como lo espera la API (``null`` cuando se deja vacío). */
function aValor(campo: CampoEscalar, valor: string | boolean): unknown {
  if (campo.tipo === 'booleano') return valor === true;
  const texto = String(valor).trim();
  if (texto === '') return null;
  if (campo.tipo === 'entero') return Number(texto);
  return texto;
}

function aTexto(valor: unknown): string {
  return valor === null || valor === undefined ? '' : String(valor);
}

/**
 * Parámetros simples de una sección (números, sí/no, códigos, opciones). La sección que lo
 * usa define los campos; las etiquetas y los valores vienen de la configuración vigente.
 */
@Component({
  selector: 'tc-seccion-escalares',
  imports: [
    CampoPesos,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario()" (ngSubmit)="proponer()" class="flex max-w-4xl flex-col gap-2">
      <div class="grid grid-cols-1 items-center gap-x-3 sm:grid-cols-2">
        @for (c of campos(); track c.campo) {
          @switch (c.tipo) {
            @case ('booleano') {
              <mat-checkbox class="mb-4" [formControlName]="c.campo">{{
                etiqueta(c.campo)
              }}</mat-checkbox>
            }
            @case ('opcion') {
              <mat-form-field>
                <mat-label>{{ etiqueta(c.campo) }}</mat-label>
                <mat-select [formControlName]="c.campo">
                  @if (c.anulable) {
                    <mat-option value="">Ninguno</mat-option>
                  }
                  @for (o of c.opciones; track o[0]) {
                    <mat-option [value]="o[0]">{{ o[1] }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            @case ('entero') {
              <mat-form-field>
                <mat-label>{{ etiqueta(c.campo) }}</mat-label>
                @if (c.pesos) {
                  <span matTextPrefix>$&nbsp;</span>
                }
                @if (c.pesos) {
                  <input matInput tcPesos [formControlName]="c.campo" [min]="c.min" [max]="c.max" />
                } @else {
                  <input
                    matInput
                    type="number"
                    [formControlName]="c.campo"
                    [min]="c.min"
                    [max]="c.max"
                  />
                }
                @if (c.anulable) {
                  <mat-hint>Vacío: sin valor.</mat-hint>
                }
              </mat-form-field>
            }
            @default {
              <mat-form-field>
                <mat-label>{{ etiqueta(c.campo) }}</mat-label>
                <input matInput [formControlName]="c.campo" />
              </mat-form-field>
            }
          }
        }
      </div>
      @if (pendiente()) {
        <p class="m-0 text-sm">
          Hay solicitudes pendientes para algunos de estos datos; no se pueden editar todavía.
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div>
          <button mat-flat-button type="submit" [disabled]="formulario().invalid || ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
        </div>
      }
    </form>
  `,
})
export class SeccionEscalares {
  readonly configuracion = input.required<Configuracion>();
  readonly seccion = input.required<SeccionConfiguracion>();
  /** Prefijo de los parámetros, p. ej. ``egresos.``. */
  readonly prefijo = input.required<string>();
  readonly campos = input.required<readonly CampoEscalar[]>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = computed(
    () => new FormGroup(Object.fromEntries(this.campos().map((c) => [c.campo, aControl(c)]))),
  );
  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () =>
      this.configuracion().secciones.find((s) => s.seccion === this.seccion())?.parametros ?? [],
  );
  protected readonly pendiente = computed(() =>
    this.campos().some((c) =>
      this.parametros().some((p) => p.pendiente && p.parametro === `${this.prefijo()}${c.campo}`),
    ),
  );

  constructor() {
    effect(() => {
      const formulario = this.formulario();
      const valores = new Map(this.parametros().map((p) => [p.parametro, p]));
      for (const c of this.campos()) {
        const parametro = valores.get(`${this.prefijo()}${c.campo}`);
        const control = formulario.controls[c.campo];
        control.setValue(
          c.tipo === 'booleano' ? parametro?.valor === true : aTexto(parametro?.valor),
        );
        const bloqueado =
          this.soloLectura() ||
          parametro?.pendiente === true ||
          this.configuracion().solicitudOperacion !== null;
        if (bloqueado) control.disable();
        else control.enable();
      }
    });
  }

  protected etiqueta(campo: string): string {
    return (
      this.parametros().find((p) => p.parametro === `${this.prefijo()}${campo}`)?.etiqueta ?? campo
    );
  }

  private cambios(): CambioPropuesto[] {
    const anteriores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    const cambios: CambioPropuesto[] = [];
    for (const c of this.campos()) {
      const control = this.formulario().controls[c.campo];
      if (control.disabled) continue;
      const parametro = `${this.prefijo()}${c.campo}`;
      const nuevo = aValor(c, control.value);
      const anterior = anteriores.get(parametro) ?? null;
      const distinto =
        c.tipo === 'booleano' || c.tipo === 'entero'
          ? nuevo !== anterior
          : aTexto(nuevo) !== aTexto(anterior);
      if (distinto) cambios.push({ parametro, valor: nuevo });
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    const cambios = this.cambios();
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
