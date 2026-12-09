import {
  Component,
  computed,
  effect,
  ElementRef,
  input,
  model,
  signal,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';

let siguienteId = 0;

/** Nombre corto de cada tipo aceptado, para decir en palabras qué archivo se espera. */
const NOMBRES: Record<string, string> = {
  'application/pdf': 'PDF',
  '.pdf': 'PDF',
  'image/jpeg': 'JPG',
  '.jpg': 'JPG',
  '.jpeg': 'JPG',
  'image/png': 'PNG',
  '.png': 'PNG',
  'image/*': 'imagen',
  '.csv': 'CSV',
  'text/csv': 'CSV',
  '.xlsx': 'Excel',
  '.txt': 'TXT',
  '.xml': 'XML',
  'application/xml': 'XML',
  'text/xml': 'XML',
  '.zip': 'ZIP',
  'application/zip': 'ZIP',
};

function tipos(accept: string): string[] {
  return accept
    .split(',')
    .map((t) => t.trim().toLowerCase())
    .filter(Boolean);
}

/** «PDF, JPG o PNG» a partir del atributo `accept`; vacío si no se restringe. */
export function describirFormatos(accept: string): string {
  const nombres = [
    ...new Set(tipos(accept).map((t) => NOMBRES[t] ?? t.replace(/^\./, '').toUpperCase())),
  ];
  if (nombres.length <= 1) return nombres.join('');
  return `${nombres.slice(0, -1).join(', ')} o ${nombres.at(-1)}`;
}

/** Si el archivo cumple el `accept` (por extensión o por tipo, como hace el navegador). */
export function aceptaArchivo(archivo: Pick<File, 'name' | 'type'>, accept: string): boolean {
  const lista = tipos(accept);
  if (lista.length === 0) return true;
  const nombre = archivo.name.toLowerCase();
  const tipo = archivo.type.toLowerCase();
  return lista.some((t) => {
    if (t.startsWith('.')) return nombre.endsWith(t);
    if (t.endsWith('/*')) return tipo.startsWith(t.slice(0, -1));
    return tipo === t;
  });
}

/** Tamaño legible: «850 KB», «2,4 MB». */
export function tamanoLegible(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1_000_000) return `${Math.round(bytes / 1000)} KB`;
  return `${(bytes / 1_000_000).toLocaleString('es-CO', { maximumFractionDigits: 1 })} MB`;
}

/**
 * Campo para adjuntar un archivo. Se ve como un campo (no como el botón nativo del navegador):
 * un ícono del tipo de archivo, la etiqueta, los formatos aceptados y, ya elegido, el nombre y el
 * tamaño con la opción de quitarlo. Acepta arrastrar y soltar. El `input` nativo sigue debajo,
 * con la etiqueta como nombre accesible, así que el teclado y los lectores de pantalla lo usan
 * igual que un selector normal.
 *
 * `<tc-campo-archivo etiqueta="Acta (PDF)" accept="application/pdf" [(archivo)]="acta" />`
 */
@Component({
  selector: 'tc-campo-archivo',
  imports: [MatButtonModule, MatIconModule],
  host: {
    class: 'tc-campo-archivo',
    '[class.tc-campo-archivo-lleno]': 'archivo() !== null',
    '[class.tc-campo-archivo-encima]': 'encima()',
    '[class.tc-campo-archivo-inactivo]': 'deshabilitado()',
    '(dragover)': 'alArrastrar($event)',
    '(dragleave)': 'encima.set(false)',
    '(drop)': 'alSoltar($event)',
  },
  template: `
    <input
      #entrada
      type="file"
      class="sr-only"
      [id]="id"
      [accept]="accept()"
      [attr.capture]="capture() || null"
      [required]="obligatorio()"
      [disabled]="deshabilitado()"
      [attr.aria-label]="etiqueta()"
      [attr.aria-describedby]="id + '-ayuda'"
      [attr.aria-invalid]="error() ? true : null"
      (change)="alElegir($event)"
    />
    <label class="tc-campo-archivo-zona" [for]="id">
      <span class="tc-campo-archivo-icono" aria-hidden="true">
        <mat-icon>{{ archivo() ? 'task' : icono() }}</mat-icon>
      </span>
      <span class="tc-campo-archivo-textos">
        <span class="tc-campo-archivo-etiqueta"
          >{{ etiqueta() }}
          @if (obligatorio()) {
            <span aria-hidden="true"> *</span>
          }
        </span>
        <span class="tc-campo-archivo-detalle" [id]="id + '-ayuda'">
          @if (archivo(); as a) {
            <span class="tc-campo-archivo-nombre">{{ a.name }}</span> · {{ tamano(a.size) }}
          } @else {
            {{
              capture() ? 'Toma una foto o elige una imagen' : 'Arrastra el archivo aquí o elígelo'
            }}
            @if (formatos()) {
              · {{ formatos() }}
            }
          }
          @if (ayuda()) {
            <span class="block">{{ ayuda() }}</span>
          }
        </span>
      </span>
      <span class="tc-campo-archivo-accion" aria-hidden="true">{{
        archivo() ? 'Cambiar' : capture() ? 'Tomar foto' : 'Elegir archivo'
      }}</span>
    </label>
    @if (archivo() && !deshabilitado()) {
      <button
        mat-icon-button
        type="button"
        class="tc-campo-archivo-quitar"
        [attr.aria-label]="'Quitar ' + archivo()?.name"
        (click)="quitar()"
      >
        <mat-icon>close</mat-icon>
      </button>
    }
    @if (error()) {
      <p class="tc-campo-archivo-error" role="alert">{{ error() }}</p>
    }
  `,
  styles: `
    :host {
      position: relative;
      display: grid;
      grid-template-columns: 1fr auto;
      align-items: center;
      max-width: 40rem;
      border: 1px dashed var(--mat-sys-outline);
      border-radius: var(--tc-radio-m, 12px);
      background: var(--mat-sys-surface-container-lowest);
      color: var(--mat-sys-on-surface);
      transition:
        border-color 150ms ease,
        background-color 150ms ease;
    }
    :host:hover:not(.tc-campo-archivo-inactivo),
    :host.tc-campo-archivo-encima {
      border-color: var(--mat-sys-primary);
      background: color-mix(
        in oklab,
        var(--mat-sys-primary) 6%,
        var(--mat-sys-surface-container-lowest)
      );
    }
    :host.tc-campo-archivo-lleno {
      border-style: solid;
      border-color: var(--mat-sys-outline-variant);
    }
    :host:has(input:focus-visible) {
      outline: 3px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    :host.tc-campo-archivo-inactivo {
      opacity: 0.6;
    }
    .tc-campo-archivo-zona {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      min-width: 0;
      padding: 0.75rem 1rem;
      cursor: pointer;
    }
    :host.tc-campo-archivo-inactivo .tc-campo-archivo-zona {
      cursor: not-allowed;
    }
    .tc-campo-archivo-icono {
      display: inline-flex;
      flex-shrink: 0;
      align-items: center;
      justify-content: center;
      width: 2.5rem;
      height: 2.5rem;
      border-radius: 50%;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    :host.tc-campo-archivo-lleno .tc-campo-archivo-icono {
      background: var(--mat-sys-primary-container);
      color: var(--mat-sys-on-primary-container);
    }
    .tc-campo-archivo-textos {
      display: flex;
      flex: 1;
      flex-direction: column;
      min-width: 0;
    }
    .tc-campo-archivo-etiqueta {
      font: var(--mat-sys-title-small);
    }
    .tc-campo-archivo-detalle {
      font: var(--mat-sys-body-small);
      color: var(--mat-sys-on-surface-variant);
      overflow-wrap: anywhere;
    }
    .tc-campo-archivo-nombre {
      color: var(--mat-sys-on-surface);
      font-weight: 500;
    }
    .tc-campo-archivo-accion {
      flex-shrink: 0;
      padding: 0.375rem 0.875rem;
      border: 1px solid var(--mat-sys-outline);
      border-radius: 999px;
      font: var(--mat-sys-label-large);
      color: var(--mat-sys-primary);
    }
    .tc-campo-archivo-quitar {
      margin-inline-end: 0.25rem;
    }
    .tc-campo-archivo-error {
      grid-column: 1 / -1;
      margin: 0;
      padding: 0 1rem 0.75rem;
      font: var(--mat-sys-body-small);
      color: var(--mat-sys-error);
    }
    @media (max-width: 599px) {
      .tc-campo-archivo-accion {
        display: none;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      :host {
        transition: none;
      }
    }
  `,
})
export class CampoArchivo {
  /** Qué se adjunta; es también el nombre accesible del selector. */
  readonly etiqueta = input.required<string>();
  /** Tipos aceptados, como el atributo `accept` de HTML. */
  readonly accept = input('');
  /** `environment` abre la cámara trasera en el celular (portería). */
  readonly capture = input<'' | 'environment' | 'user'>('');
  readonly obligatorio = input(false);
  readonly deshabilitado = input(false);
  /** Texto de ayuda adicional bajo los formatos. */
  readonly ayuda = input('');
  /** Archivo elegido; `null` lo vacía (por ejemplo, tras enviar el formulario). */
  readonly archivo = model<File | null>(null);

  protected readonly id = `tc-campo-archivo-${siguienteId++}`;
  protected readonly encima = signal(false);
  protected readonly error = signal('');
  protected readonly formatos = computed(() => {
    const texto = describirFormatos(this.accept());
    return texto ? `Formato: ${texto}` : '';
  });
  protected readonly icono = computed(() => {
    if (this.capture()) return 'photo_camera';
    const lista = tipos(this.accept());
    if (
      lista.length > 0 &&
      lista.every((t) => t.startsWith('image/') || /\.(jpe?g|png)$/.test(t))
    ) {
      return 'add_photo_alternate';
    }
    if (lista.some((t) => t.includes('csv') || t === '.xlsx')) return 'table_view';
    return 'upload_file';
  });

  private readonly entrada = viewChild.required<ElementRef<HTMLInputElement>>('entrada');

  constructor() {
    // Si quien usa el campo lo vacía, el selector nativo también, para poder elegir el mismo
    // archivo otra vez.
    effect(() => {
      if (this.archivo() === null) this.entrada().nativeElement.value = '';
    });
  }

  protected tamano(bytes: number): string {
    return tamanoLegible(bytes);
  }

  protected alElegir(evento: Event): void {
    this.tomar((evento.target as HTMLInputElement).files?.[0] ?? null);
  }

  protected alArrastrar(evento: DragEvent): void {
    if (this.deshabilitado()) return;
    evento.preventDefault();
    this.encima.set(true);
  }

  protected alSoltar(evento: DragEvent): void {
    evento.preventDefault();
    this.encima.set(false);
    if (this.deshabilitado()) return;
    const archivo = evento.dataTransfer?.files?.[0];
    if (archivo) this.tomar(archivo);
  }

  /** Vacía el campo. */
  quitar(): void {
    this.entrada().nativeElement.value = '';
    this.error.set('');
    this.archivo.set(null);
    this.entrada().nativeElement.focus();
  }

  private tomar(archivo: File | null): void {
    if (archivo && !aceptaArchivo(archivo, this.accept())) {
      this.entrada().nativeElement.value = '';
      this.error.set(`Ese archivo no sirve aquí. ${this.formatos()}.`);
      return;
    }
    this.error.set('');
    this.archivo.set(archivo);
  }
}
