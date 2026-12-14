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
      gap: 1rem;
      margin-block: 1rem;
      padding: 1.25rem 1.5rem;
      max-width: 42rem;
      border: 1px dashed color-mix(in oklab, var(--mat-sys-primary) 28%, var(--mat-sys-outline-variant));
      border-radius: var(--tc-radio-l);
      background: color-mix(
        in oklab,
        var(--mat-sys-primary) 3%,
        var(--mat-sys-surface-container-lowest)
      );
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-vacio-icono {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      width: 2.75rem;
      height: 2.75rem;
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-primary-container);
      color: var(--mat-sys-on-primary-container);
    }
  `,
})
export class Vacio {
  readonly icono = input('inbox');
}
