/**
 * Utilidades del texto con formato: el mismo criterio del backend (`app/domain/texto_enriquecido`).
 * El HTML guardado siempre empieza por una etiqueta de bloque; lo demás es texto plano heredado
 * de antes del editor y se muestra respetando sus saltos de línea.
 */

const BLOQUES = /^\s*<(p|ul|ol|blockquote|h2|h3|h4|table|hr)[\s>/]/i;

export function esHtml(texto: string | null | undefined): boolean {
  return !!texto && BLOQUES.test(texto);
}

/** Texto plano heredado a párrafos HTML: separa por líneas en blanco y conserva los saltos. */
export function desdeTextoPlano(texto: string): string {
  return texto
    .split(/\n\s*\n/)
    .map((p) => p.trim())
    .filter((p) => p.length > 0)
    .map((p) => `<p>${escapar(p).replace(/\n/g, '<br>')}</p>`)
    .join('');
}

function escapar(texto: string): string {
  return texto
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
