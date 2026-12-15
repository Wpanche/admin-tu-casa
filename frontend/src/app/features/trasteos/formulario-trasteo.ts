import { Component, effect, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTimepickerModule } from '@angular/material/timepicker';
import { MatTooltipModule } from '@angular/material/tooltip';
import type { TipoTrasteo, Trasteo } from '../../core/api/tipos';
import { TrasteosApi } from '../../core/api/trasteos-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_TRASTEO } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { VALIDACION } from '../../shared/validacion';
import type { UnidadPropia } from '../visitas/unidades-propias';

const DOCUMENTO = /^[A-Za-z0-9.\- ]{3,30}$/;

/**
 * Formulario para pedir un trasteo: unidad, tipo, fecha y franja, vehículo y personal. Lo usan
 * los residentes en «Trasteos» y, en la ficha de la unidad, la administración o el propietario
 * para agendar la entrada a nombre del arrendatario cuyo arriendo aún no empieza.
 */
@Component({
  selector: 'tc-formulario-trasteo',
  imports: [
    MatTimepickerModule,
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    MatTooltipModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="solicitar()" class="flex flex-col gap-1">
      <div class="flex flex-wrap gap-3">
        @if (unidades().length > 1) {
          <mat-form-field class="flex-1">
            <mat-label>Unidad</mat-label>
            <mat-select formControlName="unidadId">
              @for (u of unidades(); track u.id) {
                <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        @if (!tipoFijo()) {
          <mat-button-toggle-group
            formControlName="tipo"
            aria-label="Tipo de trasteo"
            class="self-center"
          >
            @for (t of listaTipos; track t) {
              <mat-button-toggle [value]="t">{{ tipos[t] }}</mat-button-toggle>
            }
          </mat-button-toggle-group>
        }
      </div>
      <div class="flex flex-wrap gap-3">
        <mat-form-field class="flex-1">
          <mat-label>Fecha</mat-label>
          <input
            matInput
            [matDatepicker]="selectorFecha"
            formControlName="fecha"
            [min]="fechaMin() ?? hoy"
            [max]="fechaMax()"
          />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha" />
          <mat-datepicker #selectorFecha />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Desde</mat-label>
          <input matInput [matTimepicker]="selectorHora1" formControlName="horaInicio" />
          <mat-timepicker-toggle matIconSuffix [for]="selectorHora1" aria-label="Elegir la hora" />
          <mat-timepicker #selectorHora1 interval="30m" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Hasta</mat-label>
          <input matInput [matTimepicker]="selectorHora2" formControlName="horaFin" />
          <mat-timepicker-toggle matIconSuffix [for]="selectorHora2" aria-label="Elegir la hora" />
          <mat-timepicker #selectorHora2 interval="30m" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <div class="flex flex-wrap gap-3">
        <mat-form-field class="flex-1">
          <mat-label>Placa del vehículo</mat-label>
          <input matInput formControlName="placaVehiculo" autocomplete="off" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Empresa de mudanzas (opcional)</mat-label>
          <input matInput formControlName="empresa" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <h3 class="m-0 text-base">Personal</h3>
      <div formArrayName="personal" class="flex flex-col">
        @for (p of personal.controls; track p; let i = $index) {
          <div [formGroupName]="i" class="flex flex-wrap items-center gap-3">
            <mat-form-field class="flex-1">
              <mat-label>Nombre</mat-label>
              <input matInput formControlName="nombre" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Documento</mat-label>
              <input matInput formControlName="documento" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button
              mat-icon-button
              type="button"
              (click)="quitarPersona(i)"
              [disabled]="personal.length === 1"
              aria-label="Quitar persona"
              matTooltip="Quitar persona"
            >
              <mat-icon>remove_circle_outline</mat-icon>
            </button>
          </div>
        }
      </div>
      <div class="flex flex-wrap gap-2">
        <button mat-button type="button" (click)="agregarPersona()">
          <mat-icon>add</mat-icon> Agregar persona
        </button>
        <span class="flex-1"></span>
        <ng-content />
        <button mat-flat-button type="submit" [disabled]="ocupado()">{{ textoEnviar() }}</button>
      </div>
    </form>
  `,
})
export class FormularioTrasteo {
  private readonly api = inject(TrasteosApi);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  /** Unidades entre las que se elige; con una sola no se muestra el selector. */
  readonly unidades = input.required<readonly UnidadPropia[]>();
  /** Si se da, el tipo no se elige (p. ej. la entrada del arrendatario que llega). */
  readonly tipoFijo = input<TipoTrasteo | null>(null);
  /** Primer día que se ofrece en el calendario; por defecto, hoy. */
  readonly fechaMin = input<string | null>(null);
  /** Último día que se ofrece en el calendario; por defecto, sin tope. */
  readonly fechaMax = input<string | null>(null);
  readonly textoEnviar = input('Solicitar');
  /** El trasteo quedó registrado. */
  readonly solicitado = output<Trasteo>();

  protected readonly tipos = NOMBRE_TIPO_TRASTEO;
  protected readonly listaTipos = Object.keys(NOMBRE_TIPO_TRASTEO) as TipoTrasteo[];
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly ocupado = signal(false);

  protected readonly formulario = this.fb.group({
    unidadId: ['', Validators.required],
    tipo: ['ENTRADA' as TipoTrasteo, Validators.required],
    fecha: ['', Validators.required],
    horaInicio: ['', Validators.required],
    horaFin: ['', Validators.required],
    placaVehiculo: ['', [Validators.required, Validators.maxLength(10)]],
    empresa: [''],
    personal: this.fb.array([this.nuevaPersona()]),
  });

  protected get personal() {
    return this.formulario.controls.personal;
  }

  constructor() {
    effect(() => {
      const unidades = this.unidades();
      const actual = this.formulario.controls.unidadId.value;
      if (unidades.length > 0 && !unidades.some((u) => u.id === actual)) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
    });
    effect(() => {
      const tipo = this.tipoFijo();
      if (tipo) this.formulario.controls.tipo.setValue(tipo);
    });
  }

  private nuevaPersona() {
    return this.fb.group({
      nombre: ['', [Validators.required, Validators.maxLength(200)]],
      documento: ['', [Validators.required, Validators.pattern(DOCUMENTO)]],
    });
  }

  protected agregarPersona(): void {
    this.personal.push(this.nuevaPersona());
  }

  protected quitarPersona(indice: number): void {
    this.personal.removeAt(indice);
  }

  protected async solicitar(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const trasteo = await this.api.solicitar({
        unidadId: v.unidadId,
        tipo: v.tipo,
        fecha: v.fecha,
        horaInicio: v.horaInicio,
        horaFin: v.horaFin,
        placaVehiculo: v.placaVehiculo.replace(/[\s-]/g, '').toUpperCase(),
        empresa: v.empresa.trim() || null,
        personal: v.personal.map((p) => ({
          nombre: p.nombre.trim(),
          documento: p.documento.replace(/[.\-\s]/g, '').toUpperCase(),
        })),
      });
      this.personal.clear();
      this.personal.push(this.nuevaPersona());
      this.formulario.reset({ unidadId: v.unidadId, tipo: v.tipo });
      this.solicitado.emit(trasteo);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
