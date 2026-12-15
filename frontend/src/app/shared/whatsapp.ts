/**
 * Enlaces y formato de WhatsApp. El API guarda el número en solo dígitos con indicativo
 * («573001234567»), listo para `https://wa.me/<numero>`; aquí no se vuelve a validar.
 */

/** Solo los dígitos del número, sin «+», espacios ni separadores. */
function digitos(numero: string): string {
  return numero.replace(/\D/g, '');
}

/**
 * Enlace que abre un chat de WhatsApp con el número y, si se da, un mensaje ya escrito. Sin
 * número válido devuelve `null` (no se muestra el botón).
 */
export function enlaceWhatsapp(numero: string | null | undefined, texto?: string): string | null {
  const limpio = digitos(numero ?? '');
  if (!limpio) return null;
  const mensaje = texto?.trim();
  return `https://wa.me/${limpio}${mensaje ? `?text=${encodeURIComponent(mensaje)}` : ''}`;
}

/**
 * Número para leer: «573001234567» → «+57 300 123 4567». Los de otros países se muestran con
 * su indicativo y sin agrupar, porque cada país agrupa distinto.
 */
export function whatsappLegible(numero: string | null | undefined): string {
  const limpio = digitos(numero ?? '');
  if (!limpio) return '';
  const colombia = /^57(\d{3})(\d{3})(\d{4})$/.exec(limpio);
  return colombia ? `+57 ${colombia[1]} ${colombia[2]} ${colombia[3]}` : `+${limpio}`;
}
