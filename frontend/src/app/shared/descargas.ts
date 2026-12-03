/** Abre una URL de descarga firmada (vence en pocos minutos) en otra pestaña. */
export function abrirDescarga(url: string): void {
  window.open(url, '_blank', 'noopener');
}
