import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/**
 * Estado vacío: un ícono y el mensaje proyectado, que dice qué falta y, si aplica, qué hacer.
 * `<tc-vacio icono="inbox">No hay pagos por revisar.</tc-vacio>`
 */
@Component({
  selector: 'tc-vacio',
  imports: [MatIconModule],
  host: { class: 'tc-vacio' },
  template: `
    <span class="tc-vacio-icono" aria-hidden="true"><mat-icon>{{ icono() }}</mat-icon></span>
    <p class="m-0"><ng-content /></p>
  `,
  styles: `
    :host {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      margin-block: 0.75rem;
      padding: 1rem;
      max-width: 40rem;
      border: 1px dashed var(--mat-sys-outline-variant);
      border-radius: 12px;
      background: var(--mat-sys-surface-container-lowest);
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-vacio-icono {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      width: 2.5rem;
      height: 2.5rem;
      border-radius: 50%;
      background: var(--mat-sys-surface-container-high);
    }
  `,
})
export class Vacio {
  readonly icono = input('inbox');
}
