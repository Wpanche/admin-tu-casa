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
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Editor } from '@tiptap/core';
import StarterKit from '@tiptap/starter-kit';
import { pedirTexto } from '../dialogo-texto';
import { mensajeDeValidacion } from '../validacion';
import { desdeTextoPlano, esHtml } from './texto-enriquecido';

let siguienteId = 0;

interface Herramienta {
  readonly nombre: string;
  readonly icono: string;
  readonly atajo?: string;
  readonly activa?: (e: Editor) => boolean;
  readonly ejecutar: (e: Editor) => void;
}

const HERRAMIENTAS: readonly Herramienta[] = [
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
];

/**
 * Editor de texto con formato (negrita, cursiva, listas, enlaces) para PQRS, comunicados,
 * descargos y demás textos largos. Es un control de formulario: entrega HTML (vacío como `''`)
 * y valida el largo de lo que se lee, no del HTML. El servidor vuelve a limpiar el HTML.
 *
 * Va fuera de `mat-form-field`: muestra su propia etiqueta, ayuda, contador y error.
 */
@Component({
  selector: 'tc-editor-texto',
  imports: [MatButtonModule, MatIconModule, MatTooltipModule],
  host: {
    class: 'tc-editor block mb-4',
    '[class.tc-editor-error]': 'conError()',
    '[class.tc-editor-deshabilitado]': 'deshabilitado()',
  },
  template: `
    <span class="tc-editor-etiqueta" [id]="id + '-etiqueta'">{{ etiqueta() }}</span>
    <div class="tc-editor-marco">
      <div class="tc-editor-barra" role="toolbar" aria-label="Herramientas de formato">
        @for (h of herramientas; track h.nombre) {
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
        }
        <button
          mat-icon-button
          type="button"
          aria-label="Enlace"
          [attr.aria-pressed]="enEnlace()"
          matTooltip="Enlace"
          [disabled]="deshabilitado()"
          (mousedown)="$event.preventDefault()"
          (click)="enlazar()"
        >
          <mat-icon aria-hidden="true">link</mat-icon>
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
      <div #area class="tc-editor-area" [style.min-height.rem]="filas() * 1.5"></div>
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
      border-radius: var(--mat-sys-corner-extra-small);
      background: var(--mat-sys-surface);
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
      display: flex;
      flex-wrap: wrap;
      gap: 0.125rem;
      padding: 0.125rem 0.25rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-editor-barra button[aria-pressed='true'] {
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-editor-area ::ng-deep .ProseMirror {
      min-height: inherit;
      padding: 0.75rem 1rem;
      outline: none;
      font: var(--mat-sys-body-large);
      color: var(--mat-sys-on-surface);
      overflow-wrap: anywhere;
    }
    .tc-editor-area {
      display: grid;
    }
    .tc-editor-pie {
      display: flex;
      gap: 0.5rem;
      padding: 0.25rem 1rem 0;
      font: var(--mat-sys-body-small);
      color: var(--mat-sys-on-surface-variant);
    }
  `,
})
export class EditorTexto implements ControlValueAccessor {
  /** Nombre visible del campo; también nombra el área editable para lectores de pantalla. */
  readonly etiqueta = input.required<string>();
  readonly ayuda = input('');
  /** Máximo de caracteres visibles (sin contar el formato). */
  readonly maximo = input<number | null>(null);
  readonly filas = input(4);

  protected readonly id = `tc-editor-${siguienteId++}`;
  protected readonly herramientas = HERRAMIENTAS;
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

  protected readonly enEnlace = computed(() => {
    this.version();
    return this.editor?.isActive('link') ?? false;
  });
  protected readonly puedeDeshacer = computed(() => {
    this.version();
    return this.editor?.can().undo() ?? false;
  });
  protected readonly puedeRehacer = computed(() => {
    this.version();
    return this.editor?.can().redo() ?? false;
  });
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
      extensions: [
        StarterKit.configure({
          heading: { levels: [3, 4] },
          code: false,
          codeBlock: false,
          horizontalRule: false,
          link: {
            openOnClick: false,
            autolink: true,
            defaultProtocol: 'https',
            protocols: ['http', 'https', 'mailto'],
          },
        }),
      ],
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

  protected async enlazar(): Promise<void> {
    const editor = this.editor;
    if (!editor) return;
    const actual = (editor.getAttributes('link')['href'] as string | undefined) ?? '';
    const url = await pedirTexto(this.dialogo, {
      titulo: actual ? 'Editar enlace' : 'Insertar enlace',
      etiqueta: 'Dirección (https://…)',
      descripcion: actual ? 'Deja el campo vacío para quitar el enlace.' : undefined,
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
    const href = /^(https?:|mailto:)/i.test(url) ? url : `https://${url}`;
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

function aHtml(valor: string): string {
  return esHtml(valor) ? valor : desdeTextoPlano(valor);
}

/** HTML del editor; vacío como `''`. Tiptap deja un párrafo vacío al final para seguir escribiendo. */
function valorDe(editor: Editor): string {
  return editor.isEmpty ? '' : editor.getHTML().replace(/(<p><\/p>)+$/, '');
}

function largoVisible(editor: Editor): number {
  return editor.getText({ blockSeparator: '\n' }).trim().length;
}
