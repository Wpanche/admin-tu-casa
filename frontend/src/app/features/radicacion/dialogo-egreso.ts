import { Component, inject } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';
import type {
  CategoriaEgreso,
  EgresoDesdeRadicado,
  MedioPagoEgreso,
  Radicado,
} from '../../core/api/tipos';
import { VALIDACION } from '../../shared/validacion';
import { formatearPesos } from '../cartera/formato-cartera';
import { NOMBRE_MEDIO_PAGO_EGRESO } from '../transparencia/etiquetas-transparencia';
import { NOMBRE_TIPO_DOCUMENTO } from './etiquetas-radicacion';

export interface DatosDialogoEgreso {
  readonly radicado: Radicado;
  readonly categorias: readonly CategoriaEgreso[];
}

/** Convierte un documento radicado en egreso: solo pide lo que el documento no trae. */
@Component({
  selector: 'tc-dialogo-egreso',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Crear egreso</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p class="m-0">
          {{ tipos[r.tipo] }} {{ r.numero }} de {{ r.proveedorNombre }} por
          <strong>{{ pesos(r.valor) }}</strong>. El egreso queda en borrador con este documento como
          soporte.
        </p>
        @if (datos.categorias.length === 0) {
          <p class="tc-aviso m-0">
            Configura primero las categorías de gasto (Configuración → Egresos).
          </p>
        }
        <mat-form-field>
          <mat-label>Categoría</mat-label>
          <mat-select formControlName="categoriaId">
            @for (c of datos.categorias; track c.id) {
              <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Medio de pago</mat-label>
          <mat-select formControlName="medioPago">
            @for (m of medios; track m[0]) {
              <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Descripción</mat-label>
          <textarea matInput formControlName="descripcion" rows="3" maxlength="1000"></textarea>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">Crear egreso</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoEgreso {
  protected readonly datos = inject<DatosDialogoEgreso>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoEgreso, EgresoDesdeRadicado>>(MatDialogRef);
  protected readonly r = this.datos.radicado;
  protected readonly tipos = NOMBRE_TIPO_DOCUMENTO;
  protected readonly pesos = formatearPesos;
  protected readonly medios = Object.entries(NOMBRE_MEDIO_PAGO_EGRESO) as [
    MedioPagoEgreso,
    string,
  ][];
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    categoriaId: ['', Validators.required],
    medioPago: ['TRANSFERENCIA' as MedioPagoEgreso, Validators.required],
    descripcion: [
      `${this.r.concepto} (${NOMBRE_TIPO_DOCUMENTO[this.r.tipo].toLowerCase()} ${this.r.numero})`.slice(
        0,
        1000,
      ),
      [Validators.required, Validators.maxLength(1000)],
    ],
  });

  protected aceptar(): void {
    if (this.formulario.invalid) return;
    const { categoriaId, medioPago, descripcion } = this.formulario.getRawValue();
    this.ref.close({ categoriaId, medioPago, descripcion: descripcion.trim() });
  }
}

export async function abrirDialogoEgreso(
  dialogo: MatDialog,
  datos: DatosDialogoEgreso,
): Promise<EgresoDesdeRadicado | null> {
  const ref = dialogo.open<DialogoEgreso, DatosDialogoEgreso, EgresoDesdeRadicado>(DialogoEgreso, {
    data: datos,
    width: '34rem',
  });
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
