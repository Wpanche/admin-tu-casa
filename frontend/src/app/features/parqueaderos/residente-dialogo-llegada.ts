import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { formatearMinutos, leerMinutosLlegada, MAX_MINUTOS_LLEGADA, MIN_MINUTOS_LLEGADA } from './residente-formato';
import { VALIDACION } from '../../shared/validacion';

export interface DatosDialogoLlegada {
  readonly codigoCelda: string;
  /** Minutos que la celda queda reservada desde el aviso (reglamento del conjunto). */
  readonly minutosVigencia: number;
  readonly ocupadaPorVisitante: boolean;
}

/** Respuesta del diálogo: minutos estimados de llegada (`null` = sin estimado). */
export interface RespuestaLlegada {
  readonly minutos: number | null;
}

/** «Voy llegando»: aviso a portería con la hora estimada (opcional) de llegada. */
@Component({
  selector: 'tc-residente-dialogo-llegada',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>Voy llegando a la celda {{ datos.codigoCelda }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <p class="m-0">
          Tu celda queda reservada para ti durante {{ vigencia }} desde el aviso: portería no la asignará a
          visitantes mientras el aviso esté activo.
        </p>
        @if (datos.ocupadaPorVisitante) {
          <p class="tc-alerta m-0">
            Ahora hay un visitante en tu celda. Portería recibe una alerta para reubicarlo antes de que llegues.
          </p>
        }
        <mat-form-field class="w-full">
          <mat-label>¿En cuántos minutos llegas? (opcional)</mat-label>
          <input
            matInput
            type="number"
            inputmode="numeric"
            formControlName="minutos"
            [min]="minimo"
            [max]="maximo"
            step="1"
          />
          <mat-hint>Entre {{ minimo }} y {{ maximo }} minutos. Déjalo vacío si ya estás por entrar.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error m-0" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">Avisar a portería</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class ResidenteDialogoLlegada {
  protected readonly datos = inject<DatosDialogoLlegada>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<ResidenteDialogoLlegada, RespuestaLlegada>>(MatDialogRef);
  protected readonly minimo = MIN_MINUTOS_LLEGADA;
  protected readonly maximo = MAX_MINUTOS_LLEGADA;
  protected readonly vigencia = formatearMinutos(this.datos.minutosVigencia);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    // `input type=number` entrega número o null; se normaliza a texto para validarlo igual.
    minutos: [null as number | null],
  });

  protected aceptar(): void {
    const valor = this.formulario.getRawValue().minutos;
    const lectura = leerMinutosLlegada(valor === null ? '' : String(valor));
    if ('error' in lectura) {
      this.error.set(lectura.error);
      return;
    }
    this.ref.close({ minutos: lectura.minutos });
  }
}

/** Abre el diálogo; `null` si el residente cancela. */
export async function pedirAvisoLlegada(dialogo: MatDialog, datos: DatosDialogoLlegada): Promise<RespuestaLlegada | null> {
  const ref = dialogo.open<ResidenteDialogoLlegada, DatosDialogoLlegada, RespuestaLlegada>(ResidenteDialogoLlegada, {
    data: datos,
    width: '32rem',
  });
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
