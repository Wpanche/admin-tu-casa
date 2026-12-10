import { Component, computed, input } from '@angular/core';
import { esHtml } from './texto-enriquecido';

/**
 * Muestra un texto guardado con el editor. El HTML ya viene limpio del servidor y Angular lo vuelve
 * a sanear al enlazarlo con `innerHTML`; el texto plano heredado conserva sus saltos de línea.
 */
@Component({
  selector: 'tc-vista-texto',
  host: { class: 'tc-texto-enriquecido block' },
  template: `
    @if (html()) {
      <div [innerHTML]="texto()"></div>
    } @else {
      <p class="whitespace-pre-line">{{ texto() }}</p>
    }
  `,
})
export class VistaTexto {
  readonly texto = input.required<string>();
  protected readonly html = computed(() => esHtml(this.texto()));
}
