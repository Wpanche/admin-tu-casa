import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import type { PersonaCambioConsejo } from '../../core/api/tipos';

/** Quienes entran y salen en un cambio de consejo: dos listas, una persona por renglón. */
@Component({
  selector: 'tc-personas-cambio',
  imports: [MatIconModule],
  template: `
    <div class="tc-personas">
      @for (grupo of grupos(); track grupo.titulo) {
        <section [attr.aria-labelledby]="id() + '-' + grupo.clave">
          <h3 [id]="id() + '-' + grupo.clave">
            <mat-icon aria-hidden="true">{{ grupo.icono }}</mat-icon>
            {{ grupo.titulo }} ({{ grupo.personas.length }})
          </h3>
          @if (grupo.personas.length === 0) {
            <p class="tc-secundario m-0">{{ grupo.vacio }}</p>
          } @else {
            <ul>
              @for (p of grupo.personas; track p.id) {
                <li>
                  <span class="font-medium">{{ p.nombreCompleto }}</span>
                  @if (p.unidad) {
                    <span class="tc-secundario">{{ p.unidad }}</span>
                  }
                </li>
              }
            </ul>
          }
        </section>
      }
    </div>
  `,
  styles: `
    .tc-personas {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
      align-items: start;
      gap: 1rem;
    }
    section {
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
    }
    h3 {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      margin: 0 0 0.5rem;
      font: var(--mat-sys-title-small);
      .mat-icon {
        color: var(--mat-sys-primary);
      }
    }
    ul {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    li {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 0 1rem;
      padding-block: 0.375rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    li:last-child {
      border-bottom: 0;
    }
  `,
})
export class PersonasCambio {
  readonly entrantes = input.required<readonly PersonaCambioConsejo[]>();
  readonly salientes = input.required<readonly PersonaCambioConsejo[]>();
  /** Prefijo de los ids de los títulos (único en la página). */
  readonly id = input.required<string>();

  protected grupos() {
    return [
      {
        clave: 'entran',
        titulo: 'Entran',
        icono: 'person_add',
        vacio: 'Nadie entra',
        personas: this.entrantes(),
      },
      {
        clave: 'salen',
        titulo: 'Salen',
        icono: 'person_remove',
        vacio: 'Nadie sale',
        personas: this.salientes(),
      },
    ];
  }
}
