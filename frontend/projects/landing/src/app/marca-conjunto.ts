import { Component, computed, inject, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { PublicoApi } from './publico-api';
import type { VitrinaPublica } from './tipos';

/** Logo (o un ícono genérico si el conjunto no tiene) y nombre del conjunto en la barra. */
@Component({
  selector: 'tc-marca-conjunto',
  imports: [MatIconModule],
  template: `
    @if (urlLogo(); as url) {
      <span class="tc-marca-logo-marco">
        <img class="tc-marca-logo" [src]="url" alt="" />
      </span>
    } @else {
      <span class="tc-marca-insignia" aria-hidden="true">
        <mat-icon>apartment</mat-icon>
      </span>
    }
    <span class="min-w-0 truncate">{{ vitrina()?.nombre ?? 'Conjunto' }}</span>
  `,
  styles: `
    :host {
      display: contents;
    }
    .tc-marca-logo-marco {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex: none;
      padding: 0.125rem 0.375rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-s);
      background: #ffffff;
    }
    .tc-marca-logo {
      display: block;
      height: 2rem;
      max-width: 5.5rem;
      object-fit: contain;
    }
    .tc-marca-insignia {
      display: grid;
      place-items: center;
      flex: none;
      width: 2.25rem;
      height: 2.25rem;
      border-radius: 10px;
      background: var(--mat-sys-primary);
      color: var(--mat-sys-on-primary);
    }
  `,
})
export class MarcaConjunto {
  private readonly api = inject(PublicoApi);
  readonly vitrina = input<VitrinaPublica | null | undefined>();
  readonly direccion = input.required<string>();

  protected readonly urlLogo = computed(() => {
    const version = this.vitrina()?.logoVersion;
    return version ? this.api.urlLogo(this.direccion(), version) : null;
  });
}
