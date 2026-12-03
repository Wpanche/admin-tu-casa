import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { Ocupacion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { normalizarPlaca } from './estado-celda';

export interface DatosVehiculoResidente {
  readonly placa: string | null;
}

export interface ResultadoVehiculoResidente {
  readonly movimiento: 'ENTRADA' | 'SALIDA';
  readonly ocupacion: Ocupacion;
}

/** Entrada o salida de un vehículo de residente por su placa. */
@Component({
  selector: 'tc-dialogo-vehiculo-residente',
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatIconModule, MatInputModule],
  template: `
    <h2 mat-dialog-title>Vehículo de residente</h2>
    <mat-dialog-content class="flex flex-col gap-2">
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Placa</mat-label>
        <input
          matInput
          class="font-mono !text-2xl"
          autocomplete="off"
          autocapitalize="characters"
          maxlength="10"
          cdkFocusInitial
          [ngModel]="placa()"
          (ngModelChange)="placa.set($event)"
        />
        <mat-hint>El vehículo debe estar registrado en la unidad.</mat-hint>
      </mat-form-field>
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
      <button mat-stroked-button type="button" [disabled]="!placaValida() || ocupado()" (click)="registrar('SALIDA')">
        <mat-icon>logout</mat-icon> Salida
      </button>
      <button mat-flat-button type="button" [disabled]="!placaValida() || ocupado()" (click)="registrar('ENTRADA')">
        <mat-icon>login</mat-icon> Entrada
      </button>
    </mat-dialog-actions>
  `,
})
export class DialogoVehiculoResidente {
  private readonly datos = inject<DatosVehiculoResidente | null>(MAT_DIALOG_DATA, { optional: true });
  private readonly ref = inject<MatDialogRef<DialogoVehiculoResidente, ResultadoVehiculoResidente>>(MatDialogRef);
  private readonly api = inject(ParqueaderosApi);
  protected readonly placa = signal(this.datos?.placa ?? '');
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected placaValida(): boolean {
    return normalizarPlaca(this.placa()).length >= 3;
  }

  protected async registrar(movimiento: 'ENTRADA' | 'SALIDA'): Promise<void> {
    const placa = normalizarPlaca(this.placa());
    this.ocupado.set(true);
    this.error.set('');
    try {
      const ocupacion =
        movimiento === 'ENTRADA'
          ? await this.api.entradaResidente({ placa })
          : await this.api.salidaResidente({ placa });
      this.ref.close({ movimiento, ocupacion });
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
