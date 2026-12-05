import { DatePipe } from '@angular/common';
import { Component, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import type { EstadoReporte, ReportePublicacion } from '../../core/api/tipos';
import { Vacio } from '../../shared/vacio';
import { NOMBRE_ESTADO_REPORTE } from './etiquetas-comercio';

/** Decisión sobre un reporte: atenderlo (la queja procede) o descartarlo. */
export interface DecisionReporte {
  readonly reporte: ReportePublicacion;
  readonly estado: Exclude<EstadoReporte, 'ABIERTO'>;
}

/**
 * Reportes de la comunidad sobre tiendas o emprendimientos. No muestra quién reportó: solo el
 * motivo, la publicación y el conjunto. La pantalla pide la respuesta y la envía.
 */
@Component({
  selector: 'tc-lista-reportes',
  imports: [DatePipe, MatButtonModule, Vacio],
  template: `
    @if (reportes().length === 0) {
      <tc-vacio icono="flag">No hay reportes abiertos.</tc-vacio>
    } @else {
      <ul class="m-0 flex max-w-3xl list-none flex-col gap-2 p-0">
        @for (r of reportes(); track r.id) {
          <li class="tc-tarjeta flex flex-col gap-1">
            <span class="flex flex-wrap items-baseline gap-x-3">
              <span class="flex-1 font-medium">{{ r.publicacionNombre }}</span>
              <span class="tc-pastilla" [class.tc-espera]="r.estado === 'ABIERTO'">{{
                estados[r.estado]
              }}</span>
            </span>
            <span class="tc-secundario"
              >{{ r.conjuntoNombre }} · {{ r.creadoEn | date: "d 'de' MMMM, h:mm a" }}</span
            >
            <span>{{ r.motivo }}</span>
            @if (r.respuesta) {
              <span class="tc-secundario">Respuesta: {{ r.respuesta }}</span>
            }
            @if (r.estado === 'ABIERTO') {
              <span class="flex flex-wrap gap-2">
                <button
                  mat-stroked-button
                  type="button"
                  [disabled]="ocupado()"
                  (click)="decidir.emit({ reporte: r, estado: 'ATENDIDO' })"
                >
                  Atender
                </button>
                <button
                  mat-button
                  type="button"
                  [disabled]="ocupado()"
                  (click)="decidir.emit({ reporte: r, estado: 'DESCARTADO' })"
                >
                  Descartar
                </button>
              </span>
            }
          </li>
        }
      </ul>
    }
  `,
})
export class ListaReportes {
  readonly reportes = input.required<ReportePublicacion[]>();
  readonly ocupado = input(false);
  readonly decidir = output<DecisionReporte>();

  protected readonly estados = NOMBRE_ESTADO_REPORTE;
}
