import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { Celda, Unidad, Vehiculo } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';

export interface DatosDialogoAsignarCelda {
  readonly celda: Celda;
  /** Vehículos del tipo de la celda que aún no tienen otra celda. */
  readonly vehiculos: readonly Vehiculo[];
  readonly viviendas: readonly Unidad[];
}

/**
 * Asigna una celda. El vehículo ya está registrado a una vivienda, así que la vivienda solo se
 * pide cuando la celda se asigna sin vehículo.
 */
@Component({
  selector: 'tc-dialogo-asignar-celda',
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatSelectModule],
  template: `
    <h2 mat-dialog-title>
      Asignar la celda {{ datos.celda.codigo }} ({{ tipos[datos.celda.tipoVehiculo] }})
    </h2>
    <form (ngSubmit)="asignar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <mat-form-field class="mt-1 w-full">
          <mat-label>Vehículo</mat-label>
          <mat-select
            name="vehiculo"
            [ngModel]="vehiculoId()"
            (ngModelChange)="vehiculoId.set($event)"
          >
            <mat-option [value]="null">Sin vehículo</mat-option>
            @for (v of datos.vehiculos; track v.id) {
              <mat-option [value]="v.id"
                >{{ v.placa }} · {{ etiqueta(v.unidadId)
                }}{{ v.estado === 'PENDIENTE' ? ' (pendiente de aprobación)' : '' }}</mat-option
              >
            }
          </mat-select>
          <mat-hint>{{
            datos.vehiculos.length
              ? 'Solo vehículos de este tipo que aún no tienen celda.'
              : 'No hay vehículos de este tipo sin celda.'
          }}</mat-hint>
        </mat-form-field>
        @if (vehiculo(); as v) {
          <p class="m-0 mt-2">
            Vivienda: <strong>{{ etiqueta(v.unidadId) }}</strong>
          </p>
        } @else {
          <mat-form-field class="mt-2 w-full">
            <mat-label>Vivienda</mat-label>
            <mat-select
              name="unidad"
              required
              [ngModel]="unidadId()"
              (ngModelChange)="unidadId.set($event)"
            >
              @for (u of datos.viviendas; track u.id) {
                <mat-option [value]="u.id">{{ u.torreBloque }} {{ u.numero }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        }
        @if (error()) {
          <p class="tc-error m-0" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="!unidadElegida() || ocupado()">
          Asignar
        </button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoAsignarCelda {
  protected readonly datos = inject<DatosDialogoAsignarCelda>(MAT_DIALOG_DATA);
  private readonly api = inject(ParqueaderosApi);
  private readonly ref = inject<MatDialogRef<DialogoAsignarCelda, boolean>>(MatDialogRef);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly vehiculoId = signal<string | null>(null);
  protected readonly unidadId = signal<string | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  private readonly etiquetas = new Map(
    this.datos.viviendas.map((u) => [u.id, `${u.torreBloque} ${u.numero}`]),
  );
  protected readonly vehiculo = computed(
    () => this.datos.vehiculos.find((v) => v.id === this.vehiculoId()) ?? null,
  );
  /** Con vehículo, la vivienda es la del vehículo; sin él, la elegida. */
  protected readonly unidadElegida = computed(() => this.vehiculo()?.unidadId ?? this.unidadId());

  protected etiqueta(unidadId: string): string {
    return this.etiquetas.get(unidadId) ?? '';
  }

  protected async asignar(): Promise<void> {
    const unidadId = this.unidadElegida();
    if (!unidadId) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.api.asignarCelda(this.datos.celda.id, unidadId, this.vehiculoId());
      this.ref.close(true);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
