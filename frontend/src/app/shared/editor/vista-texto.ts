import {
  afterRenderEffect,
  booleanAttribute,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { esHtml } from './texto-enriquecido';

let siguienteId = 0;

/**
 * Muestra un texto guardado con el editor, con la tipografía de lectura de `.tc-texto-enriquecido`.
 *
 * Seguridad: el HTML ya viene limpio del servidor (lista blanca, sin estilos ni eventos) y Angular
 * lo vuelve a sanear al enlazarlo con `innerHTML`, sin `bypassSecurityTrust…`. El texto plano
 * heredado se interpola como texto y conserva sus saltos de línea.
 *
 * Con `resumible`, un texto largo se muestra recortado con un botón «Leer más».
 */
@Component({
  selector: 'tc-vista-texto',
  imports: [MatButtonModule, MatIconModule],
  host: { class: 'block' },
  template: `
    <div
      #contenido
      [id]="id"
      class="tc-texto-enriquecido"
      [class.tc-lectura]="lectura()"
      [class.tc-vista-recortada]="recortado()"
    >
      @if (html(); as h) {
        <div [innerHTML]="h"></div>
      } @else {
        <p class="whitespace-pre-line">{{ texto() }}</p>
      }
    </div>
    @if (resumible() && (desborda() || expandido())) {
      <button
        mat-button
        type="button"
        class="tc-vista-alternar"
        [attr.aria-expanded]="expandido()"
        [attr.aria-controls]="id"
        (click)="expandido.set(!expandido())"
      >
        <mat-icon aria-hidden="true">{{ expandido() ? 'expand_less' : 'expand_more' }}</mat-icon>
        {{ expandido() ? 'Ver menos' : 'Leer más' }}
      </button>
    }
  `,
  styles: `
    .tc-vista-recortada {
      max-height: var(--tc-vista-alto, 16rem);
      overflow: hidden;
      mask-image: linear-gradient(to bottom, #000 calc(100% - 4rem), transparent);
    }
    .tc-vista-alternar {
      margin-top: 0.25rem;
      margin-left: -0.75rem;
    }
  `,
})
export class VistaTexto {
  readonly texto = input.required<string>();
  /** Recorta los textos largos con un botón para verlos completos. */
  readonly resumible = input(false, { transform: booleanAttribute });
  /** Limita el ancho a una medida cómoda de lectura. */
  readonly lectura = input(true, { transform: booleanAttribute });

  protected readonly id = `tc-vista-texto-${siguienteId++}`;
  protected readonly expandido = signal(false);
  protected readonly desborda = signal(false);
  protected readonly recortado = computed(() => this.resumible() && !this.expandido());
  private readonly contenido = viewChild.required<ElementRef<HTMLElement>>('contenido');

  /**
   * HTML a mostrar, o `null` si es texto plano. Las tablas van dentro de un contenedor que se
   * desplaza a lo ancho en pantallas angostas (el texto lo vuelve a sanear Angular después).
   */
  protected readonly html = computed(() => {
    const texto = this.texto();
    if (!esHtml(texto)) return null;
    return texto
      .replace(
        /<table>/g,
        '<div class="tc-texto-tabla" role="region" aria-label="Tabla" tabindex="0"><table>',
      )
      .replace(/<\/table>/g, '</table></div>');
  });

  constructor() {
    const observador = new ResizeObserver(() => this.medir());
    inject(DestroyRef).onDestroy(() => observador.disconnect());
    afterRenderEffect(() => {
      this.texto();
      if (!this.resumible()) return;
      observador.disconnect();
      observador.observe(this.contenido().nativeElement);
      this.medir();
    });
  }

  private medir(): void {
    const el = this.contenido().nativeElement;
    if (this.expandido()) return;
    this.desborda.set(el.scrollHeight > el.clientHeight + 1);
  }
}
