import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import type { Trasteo } from '../../core/api/tipos';
import { aFechaLocal } from '../../shared/fechas';
import { FormularioTrasteo } from './formulario-trasteo';

/** Cuántos días antes de que empiece el arriendo puede ser el trasteo de entrada (igual que en el servidor). */
export const DIAS_TRASTEO_ANTES_DEL_ARRIENDO = 7;

/**
 * Fechas posibles del trasteo de entrada de un arriendo que aún no empieza: desde
 * `DIAS_TRASTEO_ANTES_DEL_ARRIENDO` días antes del inicio (nunca antes de hoy) hasta el fin del
 * arriendo, si lo tiene.
 */
export function rangoTrasteoEntrada(
  hoy: string,
  fechaInicio: string,
  fechaFin: string | null,
): { min: string; max: string | null } {
  const [anio, mes, dia] = fechaInicio.split('-').map(Number);
  const desde = aFechaLocal(new Date(anio, mes - 1, dia - DIAS_TRASTEO_ANTES_DEL_ARRIENDO));
  return { min: desde > hoy ? desde : hoy, max: fechaFin };
}

/** «2026-12-20» → «20/12/2026». */
function fechaCorta(fecha: string): string {
  return fecha.split('-').reverse().join('/');
}

export interface DatosDialogoTrasteoEntrada {
  readonly unidadId: string;
  readonly etiquetaUnidad: string;
  readonly arrendatario: {
    readonly nombreCompleto: string;
    readonly fechaInicio: string;
    readonly fechaFin: string | null;
  };
}

/**
 * «Agendar trasteo de entrada»: la administración o un propietario de la unidad lo piden a nombre
 * del arrendatario cuyo arriendo aún no empieza (él todavía no tiene acceso). Usa el mismo
 * formulario de los residentes, con la unidad y el tipo fijos y el rango de fechas permitido.
 */
@Component({
  selector: 'tc-dialogo-trasteo-entrada',
  imports: [DatePipe, FormularioTrasteo, MatButtonModule, MatDialogModule],
  template: `
    <h2 mat-dialog-title>Agendar trasteo de entrada</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      <p class="m-0">
        {{ datos.etiquetaUnidad }}, a nombre de
        <strong>{{ datos.arrendatario.nombreCompleto }}</strong>, cuyo arriendo empieza el
        {{ datos.arrendatario.fechaInicio | date: 'dd/MM/yyyy' : 'UTC' }}.
      </p>
      <p class="tc-nota m-0" role="note">
        {{ textoRango }}, en los días y horarios de trasteo del conjunto. El arrendatario lo verá en
        su lista cuando empiece su arriendo.
      </p>
      <tc-formulario-trasteo
        [unidades]="unidades"
        tipoFijo="ENTRADA"
        [fechaMin]="rango.min"
        [fechaMax]="rango.max"
        textoEnviar="Agendar"
        (solicitado)="listo($event)"
      >
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
      </tc-formulario-trasteo>
    </mat-dialog-content>
  `,
})
export class DialogoTrasteoEntrada {
  protected readonly datos = inject<DatosDialogoTrasteoEntrada>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoTrasteoEntrada, Trasteo>>(MatDialogRef);

  protected readonly unidades = [{ id: this.datos.unidadId, etiqueta: this.datos.etiquetaUnidad }];
  protected readonly rango = rangoTrasteoEntrada(
    aFechaLocal(new Date()),
    this.datos.arrendatario.fechaInicio,
    this.datos.arrendatario.fechaFin,
  );

  protected readonly textoRango =
    `Puede ser desde el ${fechaCorta(this.rango.min)}` +
    (this.rango.max ? ` y hasta el ${fechaCorta(this.rango.max)}` : '');

  protected listo(trasteo: Trasteo): void {
    this.ref.close(trasteo);
  }
}
