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
      <img class="tc-marca-logo" [src]="url" alt="" />
    } @else {
      <mat-icon aria-hidden="true">apartment</mat-icon>
    }
    {{ vitrina()?.nombre ?? 'Conjunto' }}
  `,
  styles: `
    :host {
      display: contents;
    }
    .tc-marca-logo {
      flex: none;
      height: 2.25rem;
      max-width: 6rem;
      object-fit: contain;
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
