import { Component, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Ocupante, TipoResidente } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_RESIDENTE } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosDialogoOcupante {
  readonly unidadId: string;
  readonly tipos: readonly TipoResidente[];
  /** Hogares a los que la administración puede sumar un familiar. */
  readonly hogares: readonly Ocupante[];
  readonly esAdmin: boolean;
}

/** Invita a un ocupante: propietario, arrendatario (con periodo) o familiar de un hogar. */
@Component({
  selector: 'tc-dialogo-ocupante',
  imports: [
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Invitar ocupante</h2>
    <form [formGroup]="formulario" (ngSubmit)="invitar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <mat-form-field>
          <mat-label>Tipo</mat-label>
          <mat-select formControlName="tipo" (selectionChange)="tipo.set($event.value)">
            @for (t of datos.tipos; track t) {
              <mat-option [value]="t">{{ nombres[t] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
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
        @if (tipo() === 'PROPIETARIO') {
          <mat-checkbox formControlName="resideEnUnidad">Reside en la unidad</mat-checkbox>
        }
        @if (tipo() === 'ARRENDATARIO') {
          <mat-form-field>
            <mat-label>Inicio del arriendo</mat-label>
            <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaInicio" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Fin del arriendo</mat-label>
            <input matInput [matDatepicker]="selectorFecha2" formControlName="fechaFin" required />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
            <mat-datepicker #selectorFecha2 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        @if (tipo() === 'FAMILIAR' && datos.esAdmin) {
          <mat-form-field>
            <mat-label>Hogar</mat-label>
            <mat-select formControlName="hogarDeId">
              @for (h of datos.hogares; track h.membresiaId) {
                <mat-option [value]="h.membresiaId">{{ h.nombreCompleto }} ({{ nombres[h.tipoResidente!] }})</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        <p class="text-sm">Recibirá un correo con una contraseña temporal válida por 7 días.</p>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="!valido() || ocupado()">Invitar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoOcupante {
  protected readonly datos = inject<DatosDialogoOcupante>(MAT_DIALOG_DATA);
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoOcupante, Ocupante>>(MatDialogRef);

  protected readonly nombres = NOMBRE_TIPO_RESIDENTE;
  protected readonly tipo = signal<TipoResidente>(this.datos.tipos[0] ?? 'FAMILIAR');
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: [this.tipo() as TipoResidente, [Validators.required]],
    nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
    email: ['', [Validators.required, Validators.email]],
    resideEnUnidad: [true],
    fechaInicio: [''],
    fechaFin: [''],
    hogarDeId: [''],
  });
  private readonly cambios = signal(0);
  protected readonly valido = computed(() => {
    this.cambios();
    const v = this.formulario.getRawValue();
    if (this.formulario.controls.nombreCompleto.invalid || this.formulario.controls.email.invalid) return false;
    if (this.tipo() === 'ARRENDATARIO' && !v.fechaFin) return false;
    return !(this.tipo() === 'FAMILIAR' && this.datos.esAdmin && !v.hogarDeId);
  });

  constructor() {
    this.formulario.valueChanges.subscribe(() => this.cambios.update((n) => n + 1));
  }

  protected async invitar(): Promise<void> {
    if (!this.valido()) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.invitarOcupante(this.datos.unidadId, {
          tipo: this.tipo(),
          nombreCompleto: v.nombreCompleto.trim(),
          email: v.email.trim().toLowerCase(),
          resideEnUnidad: this.tipo() === 'PROPIETARIO' ? v.resideEnUnidad : true,
          fechaInicio: this.tipo() === 'ARRENDATARIO' && v.fechaInicio ? v.fechaInicio : null,
          fechaFin: this.tipo() === 'ARRENDATARIO' ? v.fechaFin : null,
          hogarDeId: this.tipo() === 'FAMILIAR' && v.hogarDeId ? v.hogarDeId : null,
        }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
