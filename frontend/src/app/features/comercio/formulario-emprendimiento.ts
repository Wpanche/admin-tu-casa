import { Component, computed, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import {
  type AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  type ValidationErrors,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type { NuevoEmprendimiento } from '../../core/api/comercio-api';
import type { CategoriaComercio, OrigenEmprendimiento } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { VALIDACION } from '../../shared/validacion';
import { unidadesPropias } from '../visitas/unidades-propias';
import { NOMBRE_ORIGEN } from './etiquetas-comercio';

const MAX_FOTOS = 5;
const TIPOS_FOTO = ['image/png', 'image/jpeg'];
const CELULAR = /^\+?[0-9]{7,15}$/;

/** Al menos una forma de contacto: WhatsApp, teléfono o sitio web. */
function conContacto(grupo: AbstractControl): ValidationErrors | null {
  const { whatsapp, telefono, sitioWeb } = grupo.value as Record<string, string>;
  return [whatsapp, telefono, sitioWeb].some((v) => v?.trim()) ? null : { contacto: true };
}

/**
 * Publicación de un emprendimiento por un residente. La administración lo revisa antes de que
 * se vea; la unidad queda oculta salvo que el emprendedor autorice mostrarla.
 */
@Component({
  selector: 'tc-formulario-emprendimiento',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="publicar()" class="flex flex-col">
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Origen</mat-label>
          <mat-select formControlName="origen">
            @for (o of origenes; track o[0]) {
              <mat-option [value]="o[0]">{{ o[1] }}</mat-option>
            }
          </mat-select>
          <mat-hint>{{
            esDelConjunto()
              ? 'Lo atiendes desde tu unidad.'
              : 'Un negocio del barrio que quieres recomendar.'
          }}</mat-hint>
        </mat-form-field>
        @if (esDelConjunto()) {
          <mat-form-field class="min-w-48 flex-1">
            <mat-label>Unidad</mat-label>
            <mat-select formControlName="unidadId">
              @for (u of unidades(); track u.id) {
                <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
      </div>
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Nombre del emprendimiento</mat-label>
          <input matInput formControlName="nombre" maxlength="100" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Quién lo atiende</mat-label>
          <input matInput formControlName="responsableNombre" maxlength="100" autocomplete="name" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Categoría</mat-label>
        <mat-select formControlName="categoriaId">
          @for (c of categorias(); track c.id) {
            <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
          }
        </mat-select>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>Qué ofreces</mat-label>
        <textarea matInput formControlName="descripcion" rows="3" maxlength="1000"></textarea>
        <mat-hint align="end">{{ formulario.controls.descripcion.value.length }}/1000</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>Horario (opcional)</mat-label>
        <input matInput formControlName="horario" maxlength="200" />
      </mat-form-field>
      <fieldset class="m-0 border-0 p-0">
        <legend class="tc-titulo-seccion">Contacto</legend>
        <div class="flex flex-wrap gap-x-3">
          <mat-form-field class="min-w-48 flex-1">
            <mat-label>WhatsApp</mat-label>
            <input matInput formControlName="whatsapp" inputmode="tel" autocomplete="tel" />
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
      </fieldset>
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <input
          #selector
          type="file"
          class="sr-only"
          accept="image/png,image/jpeg"
          multiple
          (change)="elegirFotos(selector)"
        />
        <button mat-stroked-button type="button" (click)="selector.click()">
          <mat-icon aria-hidden="true">add_photo_alternate</mat-icon> Fotos (opcional)
        </button>
        <span class="tc-secundario">
          @if (fotos().length > 0) {
            {{ fotos().length }} de {{ maxFotos }}: {{ nombresFotos() }}
          } @else {
            Hasta {{ maxFotos }} fotos PNG o JPG.
          }
        </span>
      </div>
      @if (errorFotos()) {
        <p class="tc-error mt-0 text-sm" role="alert">{{ errorFotos() }}</p>
      }
      @if (esDelConjunto()) {
        <mat-checkbox formControlName="mostrarUnidad"
          >Mostrar mi unidad en la publicación (por defecto queda oculta)</mat-checkbox
        >
      }
      <mat-checkbox formControlName="aceptaDatos"
        >Autorizo publicar estos datos de contacto para los residentes del conjunto.</mat-checkbox
      >
      <mat-checkbox formControlName="declaraCumplimiento"
        >Declaro que el emprendimiento cumple la ley y el reglamento de propiedad
        horizontal.</mat-checkbox
      >
      <p class="tc-secundario">La administración revisa la publicación antes de que se vea.</p>
      <div class="flex flex-wrap gap-2">
        <button mat-flat-button type="submit" [disabled]="ocupado()">Enviar a revisión</button>
        <button mat-button type="button" (click)="cancelar.emit()">Cancelar</button>
      </div>
    </form>
  `,
})
export class FormularioEmprendimiento {
  readonly categorias = input.required<CategoriaComercio[]>();
  readonly ocupado = input(false);
  readonly enviar = output<NuevoEmprendimiento>();
  readonly cancelar = output<void>();

  private readonly sesion = inject(SesionService);

  protected readonly maxFotos = MAX_FOTOS;
  /**
   * Unidades donde vive quien publica: solo ahí puede atender un emprendimiento propio. El
   * propietario que no reside puede recomendar uno del vecindario.
   */
  protected readonly unidades = unidadesPropias(true);
  protected readonly origenes = (
    Object.entries(NOMBRE_ORIGEN) as [OrigenEmprendimiento, string][]
  ).filter(([o]) => o !== 'CONJUNTO' || this.unidades().length > 0);

  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      origen: [(this.unidades().length > 0 ? 'CONJUNTO' : 'VECINDARIO') as OrigenEmprendimiento],
      unidadId: [
        { value: this.unidades()[0]?.id ?? '', disabled: this.unidades().length === 0 },
        Validators.required,
      ],
      nombre: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(100)]],
      responsableNombre: [
        this.sesion.perfil()?.usuario?.nombreCompleto ?? '',
        [Validators.required, Validators.minLength(2), Validators.maxLength(100)],
      ],
      categoriaId: ['', Validators.required],
      descripcion: [
        '',
        [Validators.required, Validators.minLength(10), Validators.maxLength(1000)],
      ],
      horario: ['', Validators.maxLength(200)],
      whatsapp: ['', Validators.pattern(CELULAR)],
      telefono: ['', Validators.pattern(CELULAR)],
      sitioWeb: ['', Validators.pattern(/^https:\/\/\S{4,300}$/)],
      mostrarUnidad: [false],
      aceptaDatos: [false, Validators.requiredTrue],
      declaraCumplimiento: [false, Validators.requiredTrue],
    },
    { validators: conContacto },
  );

  private readonly origen = toSignal(this.formulario.controls.origen.valueChanges, {
    initialValue: this.formulario.controls.origen.value,
  });
  protected readonly esDelConjunto = computed(() => this.origen() === 'CONJUNTO');
  protected readonly fotos = signal<File[]>([]);
  protected readonly errorFotos = signal('');
  protected readonly nombresFotos = computed(() =>
    this.fotos()
      .map((f) => f.name)
      .join(', '),
  );

  constructor() {
    // La unidad solo se pide para un emprendimiento del conjunto.
    this.formulario.controls.origen.valueChanges.pipe(takeUntilDestroyed()).subscribe((origen) => {
      const unidad = this.formulario.controls.unidadId;
      if (origen === 'CONJUNTO') unidad.enable();
      else unidad.disable();
    });
  }

  protected elegirFotos(selector: HTMLInputElement): void {
    const elegidas = Array.from(selector.files ?? []);
    selector.value = '';
    this.errorFotos.set('');
    if (elegidas.some((f) => !TIPOS_FOTO.includes(f.type))) {
      this.errorFotos.set('Las fotos deben ser PNG o JPG.');
      return;
    }
    const todas = [...this.fotos(), ...elegidas];
    if (todas.length > MAX_FOTOS)
      this.errorFotos.set(`Se tomaron las primeras ${MAX_FOTOS} fotos.`);
    this.fotos.set(todas.slice(0, MAX_FOTOS));
  }

  protected publicar(): void {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    const delConjunto = v.origen === 'CONJUNTO';
    this.enviar.emit({
      ...v,
      unidadId: delConjunto ? v.unidadId : null,
      mostrarUnidad: delConjunto && v.mostrarUnidad,
      fotos: this.fotos(),
    });
  }
}
