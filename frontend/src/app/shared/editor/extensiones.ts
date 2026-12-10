import type { Extensions } from '@tiptap/core';
import Highlight from '@tiptap/extension-highlight';
import { TableKit } from '@tiptap/extension-table';
import TextAlign from '@tiptap/extension-text-align';
import { Placeholder } from '@tiptap/extensions';
import StarterKit from '@tiptap/starter-kit';

/**
 * Alineaciones del editor y la clase con que se guardan. Debe coincidir con `ALINEACIONES` del
 * backend (`app/domain/texto_enriquecido.py`): allí se descarta cualquier otra clase.
 */
export const CLASE_ALINEACION = {
  center: 'tc-alinear-centro',
  right: 'tc-alinear-derecha',
  justify: 'tc-alinear-justificado',
} as const;

export type Alineacion = 'left' | keyof typeof CLASE_ALINEACION;

const ALINEACION_DE_CLASE = new Map<string, Alineacion>(
  Object.entries(CLASE_ALINEACION).map(([alineacion, clase]) => [clase, alineacion as Alineacion]),
);

/**
 * La alineación de Tiptap se escribe como `style="text-align: …"`. Aquí se escribe como una clase
 * conocida: el servidor no acepta ningún `style` (sería una puerta para inyectar CSS) y Angular
 * los quita al mostrar el HTML.
 */
const AlineacionConClase = TextAlign.extend({
  addGlobalAttributes() {
    return [
      {
        types: this.options.types,
        attributes: {
          textAlign: {
            default: this.options.defaultAlignment,
            parseHTML: (elemento: HTMLElement) => {
              for (const clase of Array.from(elemento.classList)) {
                const alineacion = ALINEACION_DE_CLASE.get(clase);
                if (alineacion) return alineacion;
              }
              return this.options.defaultAlignment;
            },
            renderHTML: (atributos: Record<string, unknown>) => {
              const clase =
                CLASE_ALINEACION[atributos['textAlign'] as keyof typeof CLASE_ALINEACION];
              return clase ? { class: clase } : {};
            },
          },
        },
      },
    ];
  },
});

/**
 * Lo que el editor sabe producir. El esquema de ProseMirror descarta al pegar todo lo demás (estilos,
 * imágenes, scripts); el servidor vuelve a limpiar con su propia lista blanca.
 */
export function extensionesEditor(placeholder: string): Extensions {
  return [
    StarterKit.configure({
      heading: { levels: [2, 3, 4] },
      code: false,
      codeBlock: false,
      link: {
        openOnClick: false,
        autolink: true,
        defaultProtocol: 'https',
        protocols: ['http', 'https', 'mailto'],
        // Solo direcciones web o de correo: nada de `javascript:` ni `data:`.
        isAllowedUri: (url, ctx) => /^(https?:|mailto:)/i.test(url) && ctx.defaultValidate(url),
        HTMLAttributes: { target: '_blank', rel: 'noopener noreferrer nofollow' },
      },
    }),
    Highlight.configure({ multicolor: false }),
    AlineacionConClase.configure({
      types: ['heading', 'paragraph'],
      alignments: ['left', 'center', 'right', 'justify'],
    }),
    TableKit.configure({ table: { resizable: false } }),
    Placeholder.configure({ placeholder }),
  ];
}
