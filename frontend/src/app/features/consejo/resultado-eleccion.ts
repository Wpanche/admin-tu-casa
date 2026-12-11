import { DatePipe } from '@angular/common';
import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import type { EleccionConsejo, PersonaCambioConsejo } from '../../core/api/tipos';

/**
 * Resultado de la elección del consejo hecha en la asamblea con tuCasa: quiénes quedaron
 * elegidos y, si hubo empate en el último puesto, entre quiénes desempató la asamblea.
 */
@Component({
  selector: 'tc-resultado-eleccion',
  imports: [DatePipe, MatIconModule],
  template: `
    @let e = eleccion();
    <div class="tc-nota" role="note">
      <mat-icon aria-hidden="true">how_to_vote</mat-icon>
      <span>
        Elección en la asamblea «{{ e.asambleaTitulo }}» del {{ e.fecha | date: 'dd/MM/yyyy' }} ({{
          e.puestos
        }}
        {{ e.puestos === 1 ? 'puesto' : 'puestos' }}).
        @if (e.sinQuorum) {
          Se cerró sin quórum: no eligió a nadie.
        } @else {
          Elegidos: {{ nombres(e.elegidos) || 'nadie' }}.
          @if (e.empatados.length > 0) {
            Empataron en el último puesto {{ nombres(e.empatados) }}: la asamblea desempató en el
            salón.
          }
        }
      </span>
    </div>
  `,
})
export class ResultadoEleccion {
  readonly eleccion = input.required<EleccionConsejo>();

  protected nombres(personas: readonly PersonaCambioConsejo[]): string {
    return personas
      .map((p) => (p.unidad ? `${p.nombreCompleto} (${p.unidad})` : p.nombreCompleto))
      .join(', ');
  }
}
