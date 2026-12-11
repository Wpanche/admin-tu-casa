import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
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
import { MatSnackBar } from '@angular/material/snack-bar';
import { AnunciosApi } from '../../core/api/anuncios-api';
import type { Anuncio, AnuncioDatos, TipoAnuncio, UnidadPropia } from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';
import { NOMBRE_TIPO_ANUNCIO } from './etiquetas-anuncios';
import { CampoPesos } from '../../shared/campo-pesos';

/** La API exige al menos un medio de contacto: teléfono o correo. */
function conContacto(grupo: AbstractControl): ValidationErrors | null {
  const { telefono, correo } = grupo.value as { telefono: string; correo: string };
  return telefono.trim() || correo.trim() ? null : { sinContacto: true };
}

/** Número opcional: el campo vacío se envía como «sin dato». */
function opcional(valor: number | null): number | null {
  return valor === null || Number.isNaN(valor) ? null : valor;
}

/**
 * Datos del anuncio. Al crear se elige la unidad y si es arriendo o venta; al editar solo cambian
 * los datos, y el anuncio vuelve a revisión de la administración.
 */
@Component({
  selector: 'tc-formulario-anuncio',
  imports: [
    CampoPesos,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="guardar()" class="flex flex-col gap-1">
      @if (!anuncio()) {
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="min-w-0 flex-1">
            <mat-label>Unidad</mat-label>
            <mat-select formControlName="unidadId">
              @for (u of unidades(); track u.id) {
                <mat-option [value]="u.id">
                  {{ nombreUnidad[u.tipo] }} {{ u.torreBloque }} {{ u.numero }}
                </mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="min-w-0 flex-1">
            <mat-label>Para</mat-label>
            <mat-select formControlName="tipo">
              @for (t of tipos; track t) {
                <mat-option [value]="t">{{ nombreTipo[t] }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
      }
      <mat-form-field>
        <mat-label>Título</mat-label>
        <input matInput formControlName="titulo" maxlength="120" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>Descripción</mat-label>
        <textarea matInput formControlName="descripcion" rows="4" maxlength="2000"></textarea>
        <mat-hint>Cómo es la unidad: distribución, acabados, vista, qué incluye</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <div class="flex flex-wrap gap-3">
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>{{ esArriendo() ? 'Canon mensual' : 'Precio de venta' }}</mat-label>
          <span matTextPrefix>$&nbsp;</span>
          <input tcPesos matInput formControlName="precio" min="1" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Área (m²)</mat-label>
          <input matInput type="number" formControlName="areaM2" min="1" step="0.01" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <div class="flex flex-wrap gap-3">
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Habitaciones</mat-label>
          <input matInput type="number" formControlName="habitaciones" min="0" max="20" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Baños</mat-label>
          <input matInput type="number" formControlName="banos" min="0" max="20" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Parqueaderos</mat-label>
          <input matInput type="number" formControlName="parqueaderos" min="0" max="10" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Nombre de contacto</mat-label>
        <input matInput formControlName="contactoNombre" maxlength="120" />
        <mat-hint>Sale en la página pública junto con el teléfono o el correo</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <div class="flex flex-wrap gap-3">
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Teléfono</mat-label>
          <input matInput type="tel" formControlName="telefono" maxlength="20" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>Correo</mat-label>
          <input matInput type="email" formControlName="correo" maxlength="254" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      @if (formulario.hasError('sinContacto') && formulario.touched) {
        <p class="tc-error m-0 text-sm" role="alert">Escribe un teléfono o un correo.</p>
      }
      <div class="flex flex-wrap items-center gap-3 pt-2">
        <button mat-flat-button type="submit" [disabled]="ocupado()">
          {{ anuncio() ? 'Guardar y enviar a revisión' : 'Enviar a revisión' }}
        </button>
        <button mat-button type="button" (click)="cancelar.emit()">Cancelar</button>
      </div>
    </form>
  `,
})
export class FormularioAnuncio {
  readonly unidades = input<readonly UnidadPropia[]>([]);
  /** El anuncio que se edita; ``null`` para uno nuevo. */
  readonly anuncio = input<Anuncio | null>(null);
  readonly guardado = output<Anuncio>();
  readonly cancelar = output();

  private readonly api = inject(AnunciosApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly nombreUnidad = NOMBRE_TIPO_UNIDAD;
  protected readonly nombreTipo = NOMBRE_TIPO_ANUNCIO;
  protected readonly tipos: readonly TipoAnuncio[] = ['ARRIENDO', 'VENTA'];
  protected readonly ocupado = signal(false);
  private readonly tipoElegido = signal<TipoAnuncio>('ARRIENDO');
  protected readonly esArriendo = computed(
    () => (this.anuncio()?.tipo ?? this.tipoElegido()) === 'ARRIENDO',
  );

  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      unidadId: ['', Validators.required],
      tipo: ['ARRIENDO' as TipoAnuncio, Validators.required],
      titulo: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(120)]],
      descripcion: [
        '',
        [Validators.required, Validators.minLength(20), Validators.maxLength(2000)],
      ],
      precio: [null as number | null, [Validators.required, Validators.min(1)]],
      areaM2: [null as number | null, [Validators.min(0.01), Validators.max(99999)]],
      habitaciones: [null as number | null, [Validators.min(0), Validators.max(20)]],
      banos: [null as number | null, [Validators.min(0), Validators.max(20)]],
      parqueaderos: [null as number | null, [Validators.min(0), Validators.max(10)]],
      contactoNombre: [
        '',
        [Validators.required, Validators.minLength(3), Validators.maxLength(120)],
      ],
      telefono: ['', [Validators.minLength(7), Validators.maxLength(20)]],
      correo: ['', [Validators.email, Validators.maxLength(254)]],
    },
    { validators: conContacto },
  );

  constructor() {
    this.formulario.controls.tipo.valueChanges.subscribe((t) => this.tipoElegido.set(t));
    effect(() => {
      const a = this.anuncio();
      const unidades = this.unidades();
      if (a) {
        this.formulario.reset({
          unidadId: a.unidadId,
          tipo: a.tipo,
          titulo: a.titulo,
          descripcion: a.descripcion,
          precio: a.precio,
          areaM2: a.areaM2 ?? null,
          habitaciones: a.habitaciones ?? null,
          banos: a.banos ?? null,
          parqueaderos: a.parqueaderos ?? null,
          contactoNombre: a.contactoNombre,
          telefono: a.telefono ?? '',
          correo: a.correo ?? '',
        });
      } else if (unidades.length === 1 && !this.formulario.controls.unidadId.value) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
    });
  }

  private datos(): AnuncioDatos {
    const f = this.formulario.getRawValue();
    return {
      titulo: f.titulo.trim(),
      descripcion: f.descripcion.trim(),
      precio: f.precio ?? 0,
      areaM2: opcional(f.areaM2),
      habitaciones: opcional(f.habitaciones),
      banos: opcional(f.banos),
      parqueaderos: opcional(f.parqueaderos),
      contactoNombre: f.contactoNombre.trim(),
      telefono: f.telefono.trim() || null,
      correo: f.correo.trim() || null,
    };
  }

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    const actual = this.anuncio();
    const f = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const guardado = actual
        ? await this.api.actualizar(actual.id, this.datos())
        : await this.api.crear({ ...this.datos(), unidadId: f.unidadId, tipo: f.tipo });
      this.guardado.emit(guardado);
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
