/**
 * Abre en otra pestaña una URL de descarga firmada (vence en pocos minutos) que se pide al
 * servidor.
 *
 * Safari (sobre todo en la app instalada en iOS) bloquea `window.open` si no ocurre en el mismo
 * gesto del usuario, y pedir la URL al servidor rompe ese gesto. Por eso la pestaña se abre
 * vacía de inmediato, en el clic, y recibe la URL cuando llega. Si el navegador no dejó abrirla,
 * la descarga se abre en la pestaña actual; si la petición falla, la pestaña vacía se cierra y
 * el error sigue su curso para que la pantalla lo muestre.
 */
export async function abrirDescarga(obtenerUrl: () => Promise<string>): Promise<void> {
  const ventana = window.open('', '_blank');
  if (ventana) {
    // Equivale a `noopener`: la pestaña de la descarga no puede controlar esta.
    ventana.opener = null;
  }
  let url: string;
  try {
    url = await obtenerUrl();
  } catch (error) {
    ventana?.close();
    throw error;
  }
  if (ventana && !ventana.closed) {
    ventana.location.href = url;
  } else {
    window.location.assign(url);
  }
}

/** Descarga un archivo generado en memoria con el nombre indicado. */
export function guardarArchivo(contenido: Blob, nombre: string): void {
  const url = URL.createObjectURL(contenido);
  const enlace = document.createElement('a');
  enlace.href = url;
  enlace.download = nombre;
  enlace.rel = 'noopener';
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
