import { Component, computed, inject, input, output } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type {
  ConvocatoriaAsamblea,
  ModalidadAsamblea,
  SistemaVotacion,
  TipoAsamblea,
} from '../../core/api/tipos';
import { desdeFechaHoraLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import {
  NOMBRE_MODALIDAD,
  NOMBRE_SISTEMA,
  NOMBRE_TIPO_ASAMBLEA,
  puntosDelOrden,
} from './etiquetas-asambleas';

// Antelación mínima de la convocatoria a una asamblea ordinaria (Ley 675, art. 39).
const DIAS_ORDINARIA = 15;

/**
 * Convocatoria de una asamblea. El servidor valida la antelación, el lugar y el enlace; aquí
 * solo se muestran los campos que aplican a la modalidad elegida.
 */
@Component({
  selector: 'tc-formulario-convocatoria',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="convocar()" class="flex flex-col">
      @if (previaId()) {
        <p class="tc-aviso mt-0">
          Segunda convocatoria: la reunión decide con cualquier número plural de propietarios, sin
          importar el coeficiente que representen (Ley 675, art. 41). El tipo, el orden del día, el
          sistema de votación y el límite de poderes son los de la primera convocatoria.
        </p>
      }
      <div class="flex flex-wrap gap-x-3">
        @if (!previaId()) {
          <mat-form-field class="min-w-48 flex-1">
            <mat-label>Tipo de asamblea</mat-label>
            <mat-select formControlName="tipo">
              @for (t of tipos; track t[0]) {
                <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
              }
            </mat-select>
            @if (esOrdinaria()) {
              <mat-hint>Se convoca con {{ diasOrdinaria }} días calendario de antelación.</mat-hint>
            }
          </mat-form-field>
        }
        <mat-form-field class="min-w-48 flex-1">
          <mat-label>Modalidad</mat-label>
          <mat-select formControlName="modalidad">
            @for (m of modalidades; track m[0]) {
              <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Título</mat-label>
        <input matInput formControlName="titulo" maxlength="200" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <div class="flex flex-wrap gap-x-3">
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Fecha y hora</mat-label>
          <input matInput type="datetime-local" formControlName="fechaHora" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (!previaId()) {
          <mat-form-field class="min-w-56 flex-1">
            <mat-label>Sistema de votación del reglamento</mat-label>
            <mat-select formControlName="sistemaVotacion">
              @for (s of sistemas; track s[0]) {
                <mat-option [value]="s[0]">{{ s[1] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <mat-form-field class="w-44">
            <mat-label>Poderes por persona</mat-label>
            <input matInput type="number" min="1" max="100" formControlName="maxPoderes" />
            <mat-hint>Vacío: sin límite</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
      </div>
      @if (modalidad() !== 'VIRTUAL') {
        <mat-form-field>
          <mat-label>Lugar</mat-label>
          <input matInput formControlName="lugar" maxlength="300" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      }
      @if (modalidad() !== 'PRESENCIAL') {
        <mat-form-field>
          <mat-label>Enlace de la videollamada</mat-label>
          <input matInput type="url" formControlName="enlaceReunion" maxlength="500" />
          <mat-hint>De la herramienta que use el conjunto (Meet, Teams, Zoom…)</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      }
      @if (!previaId()) {
        <mat-form-field>
          <mat-label>Orden del día</mat-label>
          <textarea matInput formControlName="ordenDelDia" rows="5"></textarea>
          <mat-hint>Un punto por línea</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      }
      <div class="mt-2 flex flex-wrap justify-end gap-2">
        <button mat-button type="button" (click)="cancelar.emit()">Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Convocar</button>
      </div>
    </form>
  `,
})
export class FormularioConvocatoria {
  readonly ocupado = input(false);
  /** Asamblea sin quórum de la que esta es la segunda convocatoria. */
  readonly previaId = input<string | null>(null);
  readonly enviar = output<ConvocatoriaAsamblea>();
  readonly cancelar = output<void>();

  protected readonly diasOrdinaria = DIAS_ORDINARIA;
  protected readonly tipos = Object.entries(NOMBRE_TIPO_ASAMBLEA) as [TipoAsamblea, string][];
  protected readonly modalidades = Object.entries(NOMBRE_MODALIDAD) as [
    ModalidadAsamblea,
    string,
  ][];
  protected readonly sistemas = Object.entries(NOMBRE_SISTEMA) as [SistemaVotacion, string][];

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['ORDINARIA' as TipoAsamblea],
    modalidad: ['MIXTA' as ModalidadAsamblea],
    titulo: ['', [Validators.required, Validators.maxLength(200)]],
    fechaHora: ['', Validators.required],
    sistemaVotacion: ['COEFICIENTE' as SistemaVotacion],
    maxPoderes: [null as number | null, [Validators.min(1), Validators.max(100)]],
    lugar: ['', Validators.maxLength(300)],
    enlaceReunion: ['', [Validators.maxLength(500), Validators.pattern(/^https:\/\/\S+$/)]],
    // Obligatorio solo en la primera convocatoria (la segunda copia el de la primera).
    ordenDelDia: [''],
  });

  private readonly valores = toSignal(this.formulario.valueChanges, {
    initialValue: this.formulario.getRawValue(),
  });
  protected readonly modalidad = computed(() => this.valores().modalidad);
  protected readonly esOrdinaria = computed(() => this.valores().tipo === 'ORDINARIA');

  protected convocar(): void {
    const v = this.formulario.getRawValue();
    const lugar = v.modalidad === 'VIRTUAL' ? null : v.lugar.trim() || null;
    const enlace = v.modalidad === 'PRESENCIAL' ? null : v.enlaceReunion.trim() || null;
    if (v.modalidad !== 'VIRTUAL' && !lugar) {
      this.formulario.controls.lugar.setErrors({ required: true });
    }
    if (v.modalidad !== 'PRESENCIAL' && !enlace) {
      this.formulario.controls.enlaceReunion.setErrors({ required: true });
    }
    const previa = this.previaId();
    const puntos = puntosDelOrden(v.ordenDelDia);
    if (!previa && puntos.length === 0) {
      this.formulario.controls.ordenDelDia.setErrors({ required: true });
    }
    this.formulario.markAllAsTouched();
    if (this.formulario.invalid) return;
    // La segunda convocatoria no envía lo que copia de la primera.
    this.enviar.emit({
      tipo: previa ? null : v.tipo,
      modalidad: v.modalidad,
      titulo: v.titulo.trim(),
      ordenDelDia: previa ? null : puntos,
      fechaHora: desdeFechaHoraLocal(v.fechaHora),
      lugar,
      enlaceReunion: enlace,
      sistemaVotacion: previa ? null : v.sistemaVotacion,
      maxPoderes: previa ? null : v.maxPoderes || null,
      asambleaPreviaId: previa,
    });
  }
}
