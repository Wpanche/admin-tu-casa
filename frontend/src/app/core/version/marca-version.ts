import { ChangeDetectionStrategy, Component } from '@angular/core';
import { VERSION } from './version';

/** Marca de agua con la versión del portal, fija en la parte inferior de todas las pantallas. */
@Component({
  selector: 'tc-marca-version',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<p class="tc-marca-version" title="Versión del portal">tuCasa {{ version }}</p>`,
  styles: `
    .tc-marca-version {
      position: fixed;
      inset-inline-end: 0.5rem;
      inset-block-end: 0.25rem;
      z-index: 1;
      margin: 0;
      padding: 0.125rem 0.375rem;
      border-radius: var(--tc-radio-s);
      font: var(--mat-sys-label-small);
      font-variant-numeric: tabular-nums;
      color: var(--mat-sys-on-surface-variant);
      background: color-mix(in srgb, var(--mat-sys-surface) 70%, transparent);
      opacity: 0.75;
      pointer-events: none;
      user-select: none;
    }
    @media print {
      .tc-marca-version {
        display: none;
      }
    }
  `,
})
export class MarcaVersion {
  protected readonly version = VERSION;
}
