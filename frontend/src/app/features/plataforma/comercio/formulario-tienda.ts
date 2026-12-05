import { Component, effect, inject, input, output } from '@angular/core';
import {
  type AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  type ValidationErrors,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type {
  CategoriaComercio,
  Tienda,
  TiendaEntrada,
  TipoDocumentoTienda,
} from '../../../core/api/tipos';
import { VALIDACION } from '../../../shared/validacion';
import { NOMBRE_TIPO_DOCUMENTO } from '../../comercio/etiquetas-comercio';

const CELULAR = /^\+?[0-9]{7,15}$/;
const COORDENADA = /^-?\d{1,3}(\.\d{1,6})?$/;

function conContacto(grupo: AbstractControl): ValidationErrors | null {
  const { whatsapp, telefono, sitioWeb } = grupo.value as Record<string, string>;
  return [whatsapp, telefono, sitioWeb].some((v) => v?.trim()) ? null : { contacto: true };
}

function opcional(valor: string): string | null {
  return valor.trim() || null;
}

/** Registro o edición de una tienda cercana, con su ubicación y contacto. */
@Component({
  selector: 'tc-formulario-tienda',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="guardar()" class="flex flex-col">
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Nombre comercial</mat-label>
          <input matInput formControlName="nombreComercial" maxlength="100" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Razón social</mat-label>
          <input matInput formControlName="razonSocial" maxlength="150" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-32">
          <mat-label>Documento</mat-label>
          <mat-select formControlName="tipoDocumento">
            @for (t of tipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Número</mat-label>
          <input matInput formControlName="documento" maxlength="17" />
          <mat-hint>NIT con dígito de verificación: 900123456-7</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Categoría</mat-label>
          <mat-select formControlName="categoriaId">
            @for (c of categorias(); track c.id) {
              <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Dirección</mat-label>
        <input matInput formControlName="direccion" maxlength="200" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-40 flex-1">
          <mat-label>Latitud</mat-label>
          <input matInput formControlName="latitud" inputmode="decimal" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-40 flex-1">
          <mat-label>Longitud</mat-label>
          <input matInput formControlName="longitud" inputmode="decimal" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Descripción</mat-label>
        <textarea matInput formControlName="descripcion" rows="3" maxlength="1000"></textarea>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>Horario (opcional)</mat-label>
        <input matInput formControlName="horario" maxlength="200" />
      </mat-form-field>
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>WhatsApp</mat-label>
          <input matInput formControlName="whatsapp" inputmode="tel" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Teléfono</mat-label>
          <input matInput formControlName="telefono" inputmode="tel" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Sitio web</mat-label>
          <input matInput formControlName="sitioWeb" placeholder="https://" inputmode="url" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      @if (formulario.hasError('contacto') && formulario.touched) {
        <p class="tc-error mt-0 text-sm" role="alert">Escribe al menos una forma de contacto.</p>
      }
      <div class="flex flex-wrap gap-2">
        <button mat-flat-button type="submit" [disabled]="ocupado()">
          {{ tienda() ? 'Guardar cambios' : 'Registrar tienda' }}
        </button>
        <button mat-button type="button" (click)="cancelar.emit()">Cancelar</button>
      </div>
    </form>
  `,
})
export class FormularioTienda {
  readonly categorias = input.required<CategoriaComercio[]>();
  /** Tienda que se edita; sin ella, el formulario registra una nueva. */
  readonly tienda = input<Tienda | null>(null);
  readonly ocupado = input(false);
  readonly enviar = output<TiendaEntrada>();
  readonly cancelar = output<void>();

  protected readonly tipos = Object.entries(NOMBRE_TIPO_DOCUMENTO) as [
    TipoDocumentoTienda,
    string,
  ][];

  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      nombreComercial: [
        '',
        [Validators.required, Validators.minLength(2), Validators.maxLength(100)],
      ],
      razonSocial: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(150)]],
      tipoDocumento: ['NIT' as TipoDocumentoTienda],
      documento: ['', [Validators.required, Validators.pattern(/^[0-9]{5,15}(-[0-9])?$/)]],
      categoriaId: ['', Validators.required],
      direccion: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(200)]],
      latitud: [
        '',
        [
          Validators.required,
          Validators.pattern(COORDENADA),
          Validators.min(-90),
          Validators.max(90),
        ],
      ],
      longitud: [
        '',
        [
          Validators.required,
          Validators.pattern(COORDENADA),
          Validators.min(-180),
          Validators.max(180),
        ],
      ],
      descripcion: [
        '',
        [Validators.required, Validators.minLength(10), Validators.maxLength(1000)],
      ],
      horario: ['', Validators.maxLength(200)],
      whatsapp: ['', Validators.pattern(CELULAR)],
      telefono: ['', Validators.pattern(CELULAR)],
      sitioWeb: ['', Validators.pattern(/^https:\/\/\S{4,300}$/)],
    },
    { validators: conContacto },
  );

  constructor() {
    effect(() => {
      const t = this.tienda();
      if (!t) return;
      this.formulario.reset({
        nombreComercial: t.nombreComercial,
        razonSocial: t.razonSocial,
        tipoDocumento: t.tipoDocumento,
        documento: t.documento,
        categoriaId: t.categoriaId,
        direccion: t.direccion,
        latitud: t.latitud,
        longitud: t.longitud,
        descripcion: t.descripcion,
        horario: t.horario ?? '',
        whatsapp: t.contacto.whatsapp ?? '',
        telefono: t.contacto.telefono ?? '',
        sitioWeb: t.contacto.sitioWeb ?? '',
      });
    });
  }

  protected guardar(): void {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    this.enviar.emit({
      nombreComercial: v.nombreComercial,
      razonSocial: v.razonSocial,
      tipoDocumento: v.tipoDocumento,
      documento: v.documento,
      categoriaId: v.categoriaId,
      direccion: v.direccion,
      latitud: v.latitud,
      longitud: v.longitud,
      descripcion: v.descripcion,
      horario: opcional(v.horario),
      contacto: {
        whatsapp: opcional(v.whatsapp),
        telefono: opcional(v.telefono),
        sitioWeb: opcional(v.sitioWeb),
      },
    });
  }
}
