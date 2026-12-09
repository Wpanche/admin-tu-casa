import { InjectionToken } from '@angular/core';

/**
 * Configuración de la página de venta, leída en tiempo de ejecución de /config.json (la escribe
 * el despliegue con las salidas de los stacks). La API se pide a la misma distribución en
 * /api/v1/publico, así que aquí solo va la dirección del portal para el botón «Ingresar».
 */
export interface ConfiguracionLanding {
  readonly portalUrl: string;
}

export const CONFIGURACION_LANDING = new InjectionToken<ConfiguracionLanding>(
  'CONFIGURACION_LANDING',
);

export function validarConfiguracion(valor: unknown): ConfiguracionLanding {
  const raiz =
    typeof valor === 'object' && valor !== null ? (valor as Record<string, unknown>) : {};
  const portalUrl = typeof raiz['portalUrl'] === 'string' ? raiz['portalUrl'].trim() : '';
  if (!/^https?:\/\/[^/]+/.test(portalUrl)) {
    throw new Error('config.json: "portalUrl" debe ser una URL http(s)');
  }
  return { portalUrl: portalUrl.replace(/\/+$/, '') };
}

export async function cargarConfiguracion(url = '/config.json'): Promise<ConfiguracionLanding> {
  const respuesta = await fetch(url, { cache: 'no-store' });
  if (!respuesta.ok) throw new Error(`No se pudo leer ${url} (HTTP ${respuesta.status})`);
  return validarConfiguracion(await respuesta.json());
}
