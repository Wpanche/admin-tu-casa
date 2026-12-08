/**
 * Versión del portal: la escribe el despliegue al compilar (`ng build --define`), con el commit y la
 * fecha del build. Va dentro del JavaScript, así que identifica el código que de verdad se está
 * ejecutando, aunque el navegador tenga en caché una versión anterior.
 */
declare const VERSION_PORTAL: string | undefined;

/** En `ng serve` y en las pruebas no hay versión compilada. */
export const SIN_VERSION = 'local';

export const VERSION: string =
  typeof VERSION_PORTAL === 'string' && VERSION_PORTAL.trim() !== '' ? VERSION_PORTAL : SIN_VERSION;
