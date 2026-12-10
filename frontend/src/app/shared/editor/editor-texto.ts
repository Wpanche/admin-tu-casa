import { NgTemplateOutlet } from '@angular/common';
import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  ElementRef,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';
import {
  type ControlValueAccessor,
  NgControl,
  type ValidationErrors,
  type ValidatorFn,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatDividerModule } from '@angular/material/divider';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Editor } from '@tiptap/core';
import { pedirTexto } from '../dialogo-texto';
import { mensajeDeValidacion } from '../validacion';
import { type Alineacion, extensionesEditor } from './extensiones';
import { desdeTextoPlano, esHtml } from './texto-enriquecido';

let siguienteId = 0;

interface Herramienta {
  readonly nombre: string;
  readonly icono: string;
  readonly atajo?: string;
  readonly activa?: (e: Editor) => boolean;
  readonly ejecutar: (e: Editor) => void;
}

const FORMATO: readonly Herramienta[] = [
  {
    nombre: 'Negrita',
    icono: 'format_bold',
    atajo: 'Ctrl+B',
    activa: (e) => e.isActive('bold'),
    ejecutar: (e) => e.chain().focus().toggleBold().run(),
  },
  {
    nombre: 'Cursiva',
    icono: 'format_italic',
    atajo: 'Ctrl+I',
    activa: (e) => e.isActive('italic'),
    ejecutar: (e) => e.chain().focus().toggleItalic().run(),
  },
  {
    nombre: 'Subrayado',
    icono: 'format_underlined',
    atajo: 'Ctrl+U',
    activa: (e) => e.isActive('underline'),
    ejecutar: (e) => e.chain().focus().toggleUnderline().run(),
  },
  {
    nombre: 'Tachado',
    icono: 'strikethrough_s',
    atajo: 'Ctrl+Mayús+S',
    activa: (e) => e.isActive('strike'),
    ejecutar: (e) => e.chain().focus().toggleStrike().run(),
  },
  {
    nombre: 'Resaltar',
    icono: 'ink_highlighter',
    atajo: 'Ctrl+Mayús+H',
    activa: (e) => e.isActive('highlight'),
    ejecutar: (e) => e.chain().focus().toggleHighlight().run(),
  },
];

const BLOQUES: readonly Herramienta[] = [
  {
    nombre: 'Lista con viñetas',
    icono: 'format_list_bulleted',
    activa: (e) => e.isActive('bulletList'),
    ejecutar: (e) => e.chain().focus().toggleBulletList().run(),
  },
  {
    nombre: 'Lista numerada',
    icono: 'format_list_numbered',
    activa: (e) => e.isActive('orderedList'),
    ejecutar: (e) => e.chain().focus().toggleOrderedList().run(),
  },
  {
    nombre: 'Cita',
    icono: 'format_quote',
    activa: (e) => e.isActive('blockquote'),
    ejecutar: (e) => e.chain().focus().toggleBlockquote().run(),
  },
  {
    nombre: 'Línea separadora',
    icono: 'horizontal_rule',
    ejecutar: (e) => e.chain().focus().setHorizontalRule().run(),
  },
];

interface Estilo {
  readonly nombre: string;
  readonly nivel: 0 | 2 | 3 | 4;
}

const ESTILOS: readonly Estilo[] = [
  { nombre: 'Párrafo', nivel: 0 },
  { nombre: 'Título', nivel: 2 },
  { nombre: 'Subtítulo', nivel: 3 },
  { nombre: 'Título menor', nivel: 4 },
];

const ALINEACIONES: readonly { valor: Alineacion; nombre: string; icono: string }[] = [
  { valor: 'left', nombre: 'Alinear a la izquierda', icono: 'format_align_left' },
  { valor: 'center', nombre: 'Centrar', icono: 'format_align_center' },
  { valor: 'right', nombre: 'Alinear a la derecha', icono: 'format_align_right' },
  { valor: 'justify', nombre: 'Justificar', icono: 'format_align_justify' },
];

/**
 * Editor de texto con formato para PQRS, comunicados, descargos y demás textos largos: estilos de
 * título, negrita, cursiva, subrayado, tachado, resaltado, alineación, listas, citas, separadores,
 * enlaces y tablas. Es un control de formulario: entrega HTML (vacío como `''`) y valida el largo
 * de lo que se lee, no del HTML. El servidor vuelve a limpiar el HTML con su lista blanca.
 *
 * Va fuera de `mat-form-field`: muestra su propia etiqueta, ayuda, contador y error.
 */
@Component({
  selector: 'tc-editor-texto',
  imports: [
    NgTemplateOutlet,
    MatButtonModule,
    MatDividerModule,
    MatIconModule,
    MatMenuModule,
    MatTooltipModule,
  ],
  host: {
    class: 'tc-editor block mb-4',
    '[class.tc-editor-error]': 'conError()',
    '[class.tc-editor-deshabilitado]': 'deshabilitado()',
  },
  template: `
    <span class="tc-editor-etiqueta" [id]="id + '-etiqueta'">{{ etiqueta() }}</span>
    <div class="tc-editor-marco">
      <div class="tc-editor-barra" role="toolbar" aria-label="Herramientas de formato">
        <button
          mat-button
          type="button"
          class="tc-editor-estilo"
          [matMenuTriggerFor]="menuEstilo"
          [matMenuTriggerRestoreFocus]="false"
          (menuClosed)="volverAlTexto()"
          [disabled]="deshabilitado()"
          [attr.aria-label]="'Estilo: ' + estiloActual().nombre"
          (mousedown)="$event.preventDefault()"
        >
          {{ estiloActual().nombre }}
          <mat-icon iconPositionEnd aria-hidden="true">arrow_drop_down</mat-icon>
        </button>
        <mat-menu #menuEstilo="matMenu">
          @for (e of estilos; track e.nivel) {
            <button
              mat-menu-item
              type="button"
              role="menuitemradio"
              [attr.aria-checked]="estiloActual().nivel === e.nivel"
              [class]="'tc-editor-opcion-h' + e.nivel"
              (click)="aplicarEstilo(e)"
            >
              {{ e.nombre }}
            </button>
          }
        </mat-menu>
        <span class="tc-editor-separador" aria-hidden="true"></span>

        @for (h of formato; track h.nombre) {
          <ng-container *ngTemplateOutlet="boton; context: { $implicit: h }" />
        }
        <span class="tc-editor-separador" aria-hidden="true"></span>

        <button
          mat-icon-button
          type="button"
          [matMenuTriggerFor]="menuAlinear"
          [matMenuTriggerRestoreFocus]="false"
          (menuClosed)="volverAlTexto()"
          [disabled]="deshabilitado()"
          aria-label="Alineación"
          matTooltip="Alineación"
          (mousedown)="$event.preventDefault()"
        >
          <mat-icon aria-hidden="true">{{ alineacionActual().icono }}</mat-icon>
        </button>
        <mat-menu #menuAlinear="matMenu">
          @for (a of alineaciones; track a.valor) {
            <button
              mat-menu-item
              type="button"
              role="menuitemradio"
              [attr.aria-checked]="alineacionActual().valor === a.valor"
              (click)="alinear(a.valor)"
            >
              <mat-icon aria-hidden="true">{{ a.icono }}</mat-icon>
              {{ a.nombre }}
            </button>
          }
        </mat-menu>
        @for (h of bloques; track h.nombre) {
          <ng-container *ngTemplateOutlet="boton; context: { $implicit: h }" />
        }
        <span class="tc-editor-separador" aria-hidden="true"></span>

        <button
          mat-icon-button
          type="button"
          aria-label="Enlace"
          [attr.aria-pressed]="enEnlace()"
          matTooltip="Enlace (Ctrl+K)"
          [disabled]="deshabilitado()"
          (mousedown)="$event.preventDefault()"
          (click)="enlazar()"
        >
          <mat-icon aria-hidden="true">link</mat-icon>
        </button>
        <button
          mat-icon-button
          type="button"
          [matMenuTriggerFor]="menuTabla"
          [matMenuTriggerRestoreFocus]="false"
          (menuClosed)="volverAlTexto()"
          [disabled]="deshabilitado()"
          aria-label="Tabla"
          [attr.aria-pressed]="enTabla()"
          matTooltip="Tabla"
          (mousedown)="$event.preventDefault()"
        >
          <mat-icon aria-hidden="true">table</mat-icon>
        </button>
        <mat-menu #menuTabla="matMenu">
          @if (!enTabla()) {
            <button mat-menu-item type="button" (click)="tabla('insertar')">
              <mat-icon aria-hidden="true">add</mat-icon> Insertar tabla de 3 × 3
            </button>
          } @else {
            <button mat-menu-item type="button" (click)="tabla('filaArriba')">
              <mat-icon aria-hidden="true">vertical_align_top</mat-icon> Agregar fila arriba
            </button>
            <button mat-menu-item type="button" (click)="tabla('filaAbajo')">
              <mat-icon aria-hidden="true">vertical_align_bottom</mat-icon> Agregar fila abajo
            </button>
            <button mat-menu-item type="button" (click)="tabla('columnaIzquierda')">
              <mat-icon aria-hidden="true">first_page</mat-icon> Agregar columna a la izquierda
            </button>
            <button mat-menu-item type="button" (click)="tabla('columnaDerecha')">
              <mat-icon aria-hidden="true">last_page</mat-icon> Agregar columna a la derecha
            </button>
            <mat-divider />
            <button mat-menu-item type="button" (click)="tabla('encabezado')">
              <mat-icon aria-hidden="true">table_rows</mat-icon> Primera fila como encabezado
            </button>
            <mat-divider />
            <button mat-menu-item type="button" (click)="tabla('quitarFila')">
              <mat-icon aria-hidden="true">remove</mat-icon> Eliminar fila
            </button>
            <button mat-menu-item type="button" (click)="tabla('quitarColumna')">
              <mat-icon aria-hidden="true">remove</mat-icon> Eliminar columna
            </button>
            <button mat-menu-item type="button" (click)="tabla('quitarTabla')">
              <mat-icon aria-hidden="true">delete</mat-icon> Eliminar tabla
            </button>
          }
        </mat-menu>
        <button
          mat-icon-button
          type="button"
          aria-label="Quitar formato"
          matTooltip="Quitar formato"
          [disabled]="deshabilitado()"
          (mousedown)="$event.preventDefault()"
          (click)="quitarFormato()"
        >
          <mat-icon aria-hidden="true">format_clear</mat-icon>
        </button>

        <span class="flex-1"></span>
        <button
          mat-icon-button
          type="button"
          aria-label="Deshacer"
          matTooltip="Deshacer (Ctrl+Z)"
          [disabled]="deshabilitado() || !puedeDeshacer()"
          (mousedown)="$event.preventDefault()"
          (click)="editor?.chain()?.focus()?.undo()?.run()"
        >
          <mat-icon aria-hidden="true">undo</mat-icon>
        </button>
        <button
          mat-icon-button
          type="button"
          aria-label="Rehacer"
          matTooltip="Rehacer (Ctrl+Y)"
          [disabled]="deshabilitado() || !puedeRehacer()"
          (mousedown)="$event.preventDefault()"
          (click)="editor?.chain()?.focus()?.redo()?.run()"
        >
          <mat-icon aria-hidden="true">redo</mat-icon>
        </button>
      </div>
      <div
        #area
        class="tc-editor-area tc-texto-enriquecido"
        [style.min-height.rem]="filas() * 1.5"
      ></div>
    </div>
    <div class="tc-editor-pie">
      @if (conError()) {
        <span class="tc-editor-mensaje-error" [id]="id + '-error'">{{ mensajeError() }}</span>
      } @else if (ayuda()) {
        <span [id]="id + '-ayuda'">{{ ayuda() }}</span>
      }
      <span class="flex-1"></span>
      @if (maximo(); as max) {
        <span aria-hidden="true">{{ largo() }} / {{ max }}</span>
      }
    </div>

    <ng-template #boton let-h>
      <button
        mat-icon-button
        type="button"
        [attr.aria-label]="h.nombre"
        [attr.aria-pressed]="h.activa ? activa(h) : null"
        [matTooltip]="h.atajo ? h.nombre + ' (' + h.atajo + ')' : h.nombre"
        [disabled]="deshabilitado()"
        (mousedown)="$event.preventDefault()"
        (click)="aplicar(h)"
      >
        <mat-icon aria-hidden="true">{{ h.icono }}</mat-icon>
      </button>
    </ng-template>
  `,
  styles: `
    .tc-editor-etiqueta {
      display: block;
      margin-bottom: 0.25rem;
      font: var(--mat-sys-body-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-editor-marco {
      border: 1px solid var(--mat-sys-outline);
      border-radius: var(--mat-sys-corner-small);
      background: var(--mat-sys-surface);
      overflow: clip;
    }
    .tc-editor-marco:focus-within {
      border-color: var(--mat-sys-primary);
      box-shadow: inset 0 0 0 1px var(--mat-sys-primary);
    }
    :host(.tc-editor-error) .tc-editor-marco {
      border-color: var(--mat-sys-error);
    }
    :host(.tc-editor-error) .tc-editor-etiqueta,
    .tc-editor-mensaje-error {
      color: var(--mat-sys-error);
    }
    :host(.tc-editor-deshabilitado) .tc-editor-marco {
      opacity: 0.6;
    }
    .tc-editor-barra {
      position: sticky;
      top: 0;
      z-index: 1;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.125rem;
      padding: 0.25rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
      background: var(--mat-sys-surface-container-low);
      --mat-icon-button-state-layer-size: 2.25rem;
    }
    .tc-editor-barra .mat-mdc-icon-button {
      padding: 0.375rem;
    }
    .tc-editor-barra button[aria-pressed='true'] {
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-editor-estilo {
      min-width: 8rem;
      justify-content: space-between;
    }
    .tc-editor-separador {
      width: 1px;
      align-self: stretch;
      margin: 0.375rem 0.25rem;
      background: var(--mat-sys-outline-variant);
    }
    .tc-editor-area {
      display: grid;
      max-height: min(32rem, 60vh);
      overflow-y: auto;
    }
    .tc-editor-area ::ng-deep .ProseMirror {
      min-height: inherit;
      padding: 1rem 1.25rem;
      outline: none;
    }
    .tc-editor-area ::ng-deep .ProseMirror p.is-editor-empty:first-child::before {
      content: attr(data-placeholder);
      float: left;
      height: 0;
      pointer-events: none;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-editor-area ::ng-deep .selectedCell {
      background: color-mix(in srgb, var(--mat-sys-primary) 14%, transparent);
    }
    .tc-editor-pie {
      display: flex;
      gap: 0.5rem;
      padding: 0.25rem 1rem 0;
      font: var(--mat-sys-body-small);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-editor-opcion-h2 {
      font: var(--mat-sys-title-large);
    }
    .tc-editor-opcion-h3 {
      font: var(--mat-sys-title-medium);
    }
    .tc-editor-opcion-h4 {
      font: var(--mat-sys-title-small);
    }
  `,
})
export class EditorTexto implements ControlValueAccessor {
  /** Nombre visible del campo; también nombra el área editable para lectores de pantalla. */
  readonly etiqueta = input.required<string>();
  readonly ayuda = input('');
  /** Texto de ejemplo dentro del área vacía. */
  readonly placeholder = input('');
  /** Máximo de caracteres visibles (sin contar el formato). */
  readonly maximo = input<number | null>(null);
  readonly filas = input(4);

  protected readonly id = `tc-editor-${siguienteId++}`;
  protected readonly formato = FORMATO;
  protected readonly bloques = BLOQUES;
  protected readonly estilos = ESTILOS;
  protected readonly alineaciones = ALINEACIONES;
  private readonly area = viewChild.required<ElementRef<HTMLElement>>('area');
  private readonly dialogo = inject(MatDialog);
  private readonly control = inject(NgControl, { self: true, optional: true });

  editor: Editor | null = null;
  private valor = '';
  private alCambiar: (valor: string) => void = () => undefined;
  private alTocar: () => void = () => undefined;

  /** Cambia con cada transacción del editor: los estados de la barra dependen de él. */
  private readonly version = signal(0);
  protected readonly deshabilitado = signal(false);
  protected readonly largo = signal(0);
  private readonly estadoControl = signal(0);

  private estado<T>(leer: (e: Editor) => T, porOmision: T) {
    return computed(() => {
      this.version();
      return this.editor ? leer(this.editor) : porOmision;
    });
  }

  protected readonly enEnlace = this.estado((e) => e.isActive('link'), false);
  protected readonly enTabla = this.estado((e) => e.isActive('table'), false);
  protected readonly puedeDeshacer = this.estado((e) => e.can().undo(), false);
  protected readonly puedeRehacer = this.estado((e) => e.can().redo(), false);
  protected readonly estiloActual = this.estado(
    (e) => ESTILOS.find((s) => s.nivel && e.isActive('heading', { level: s.nivel })) ?? ESTILOS[0],
    ESTILOS[0],
  );
  protected readonly alineacionActual = this.estado(
    (e) =>
      ALINEACIONES.find((a) => a.valor !== 'left' && e.isActive({ textAlign: a.valor })) ??
      ALINEACIONES[0],
    ALINEACIONES[0],
  );
  protected readonly conError = computed(() => {
    this.estadoControl();
    this.version();
    const c = this.control;
    return !!c && !!c.invalid && (!!c.touched || !!c.dirty);
  });
  protected readonly mensajeError = computed(() => {
    this.estadoControl();
    this.version();
    return mensajeDeValidacion(this.control?.errors ?? null);
  });

  constructor() {
    if (this.control) this.control.valueAccessor = this;
    afterNextRender(() => this.crear());
    inject(DestroyRef).onDestroy(() => {
      this.control?.control?.removeValidators(this.validarLargo);
      this.editor?.destroy();
    });
  }

  private crear(): void {
    this.editor = new Editor({
      element: this.area().nativeElement,
      extensions: extensionesEditor(this.placeholder()),
      content: aHtml(this.valor),
      editable: !this.deshabilitado(),
      editorProps: {
        attributes: {
          role: 'textbox',
          'aria-multiline': 'true',
          'aria-labelledby': `${this.id}-etiqueta`,
          'aria-describedby': `${this.id}-error ${this.id}-ayuda`,
          tabindex: '0',
        },
        // Ctrl+K abre el diálogo de enlace, como en los procesadores de texto.
        handleKeyDown: (_vista, evento) => {
          if (!(evento.ctrlKey || evento.metaKey) || evento.key.toLowerCase() !== 'k') return false;
          evento.preventDefault();
          void this.enlazar();
          return true;
        },
      },
      onUpdate: ({ editor }) => {
        this.valor = valorDe(editor);
        this.largo.set(largoVisible(editor));
        this.alCambiar(this.valor);
      },
      onTransaction: () => this.version.update((v) => v + 1),
      onBlur: () => {
        this.alTocar();
        this.estadoControl.update((v) => v + 1);
      },
    });
    this.largo.set(largoVisible(this.editor));
    const control = this.control?.control;
    if (control) {
      control.addValidators(this.validarLargo);
      control.updateValueAndValidity({ emitEvent: false });
    }
    this.control?.statusChanges?.subscribe(() => this.estadoControl.update((v) => v + 1));
  }

  protected activa(h: Herramienta): boolean {
    this.version();
    return !!this.editor && !!h.activa?.(this.editor);
  }

  protected aplicar(h: Herramienta): void {
    if (this.editor) h.ejecutar(this.editor);
  }

  /** Al cerrar un menú de la barra, se sigue escribiendo donde estaba el cursor. */
  protected volverAlTexto(): void {
    this.editor?.commands.focus();
  }

  protected aplicarEstilo(estilo: Estilo): void {
    const cadena = this.editor?.chain().focus();
    if (!cadena) return;
    if (estilo.nivel) cadena.setHeading({ level: estilo.nivel }).run();
    else cadena.setParagraph().run();
  }

  protected alinear(alineacion: Alineacion): void {
    const cadena = this.editor?.chain().focus();
    if (!cadena) return;
    if (alineacion === 'left') cadena.unsetTextAlign().run();
    else cadena.setTextAlign(alineacion).run();
  }

  protected tabla(
    accion:
      | 'insertar'
      | 'filaArriba'
      | 'filaAbajo'
      | 'columnaIzquierda'
      | 'columnaDerecha'
      | 'encabezado'
      | 'quitarFila'
      | 'quitarColumna'
      | 'quitarTabla',
  ): void {
    const c = this.editor?.chain().focus();
    if (!c) return;
    const acciones = {
      insertar: () => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true }),
      filaArriba: () => c.addRowBefore(),
      filaAbajo: () => c.addRowAfter(),
      columnaIzquierda: () => c.addColumnBefore(),
      columnaDerecha: () => c.addColumnAfter(),
      encabezado: () => c.toggleHeaderRow(),
      quitarFila: () => c.deleteRow(),
      quitarColumna: () => c.deleteColumn(),
      quitarTabla: () => c.deleteTable(),
    } as const;
    acciones[accion]().run();
  }

  protected quitarFormato(): void {
    this.editor?.chain().focus().unsetAllMarks().clearNodes().unsetTextAlign().run();
  }

  protected async enlazar(): Promise<void> {
    const editor = this.editor;
    if (!editor) return;
    const actual = (editor.getAttributes('link')['href'] as string | undefined) ?? '';
    const url = await pedirTexto(this.dialogo, {
      titulo: actual ? 'Editar enlace' : 'Insertar enlace',
      etiqueta: 'Dirección del enlace',
      descripcion: actual
        ? 'Deja el campo vacío para quitar el enlace.'
        : 'Una página web o un correo. El enlace se abre en otra pestaña.',
      accion: 'Aplicar',
      obligatorio: false,
    });
    if (url === null) {
      editor.commands.focus();
      return;
    }
    const cadena = editor.chain().focus().extendMarkRange('link');
    if (!url) {
      cadena.unsetLink().run();
      return;
    }
    const href = normalizarEnlace(url);
    if (!href) {
      editor.commands.focus();
      return;
    }
    if (editor.state.selection.empty && !actual) {
      cadena
        .insertContent({ type: 'text', text: url, marks: [{ type: 'link', attrs: { href } }] })
        .run();
    } else {
      cadena.setLink({ href }).run();
    }
  }

  writeValue(valor: string | null): void {
    this.valor = valor ?? '';
    if (this.editor && valorDe(this.editor) !== this.valor) {
      this.editor.commands.setContent(aHtml(this.valor), { emitUpdate: false });
      this.largo.set(largoVisible(this.editor));
    }
  }

  registerOnChange(fn: (valor: string) => void): void {
    this.alCambiar = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.alTocar = fn;
  }

  setDisabledState(deshabilitado: boolean): void {
    this.deshabilitado.set(deshabilitado);
    this.editor?.setEditable(!deshabilitado);
  }

  /** El largo que importa es el que se lee, no el del HTML (que incluye las etiquetas). */
  private readonly validarLargo: ValidatorFn = (): ValidationErrors | null => {
    const max = this.maximo();
    if (!max || !this.editor) return null;
    const largo = largoVisible(this.editor);
    return largo > max ? { maxlength: { requiredLength: max, actualLength: largo } } : null;
  };

  /** Lleva el foco al área editable (lo usa el formulario al enviar con errores). */
  focus(): void {
    this.editor?.commands.focus();
  }
}

/**
 * Dirección de un enlace escrito a mano: web o correo. Sin esquema se asume https; cualquier otro
 * esquema (`javascript:`, `data:`…) se rechaza.
 */
export function normalizarEnlace(texto: string): string | null {
  const url = texto.trim();
  if (/^(https?:\/\/|mailto:)/i.test(url)) return url;
  if (/^[a-z][a-z0-9+.-]*:/i.test(url) && !/^[^:]+:\d/.test(url)) return null;
  if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(url)) return `mailto:${url}`;
  return `https://${url}`;
}

function aHtml(valor: string): string {
  return esHtml(valor) ? valor : desdeTextoPlano(valor);
}

/** HTML del editor; vacío como `''`. Tiptap deja un párrafo vacío al final para seguir escribiendo. */
function valorDe(editor: Editor): string {
  if (editor.isEmpty) return '';
  return (
    editor
      .getHTML()
      .replace(/(<p><\/p>)+$/, '')
      // Anchos de columna que la tabla calcula para editar; no se guardan (el servidor no acepta estilos).
      .replace(/<colgroup>.*?<\/colgroup>/g, '')
      .replace(/<table style="[^"]*">/g, '<table>')
  );
}

function largoVisible(editor: Editor): number {
  return editor.getText({ blockSeparator: '\n' }).trim().length;
}
