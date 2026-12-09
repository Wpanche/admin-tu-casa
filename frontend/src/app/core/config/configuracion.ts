import { InjectionToken } from '@angular/core';

/** Configuración del ambiente, leída en tiempo de ejecución de /config.json. */
export interface ConfiguracionApp {
  readonly apiUrl: string;
  readonly cognito: {
    readonly region: string;
    readonly userPoolId: string;
    readonly clientId: string;
  };
  /**
   * Si es verdadero, la versión nueva del portal se aplica sola en cuanto el navegador la descarga
   * (ambientes de desarrollo). Si no, se le ofrece al usuario con un aviso.
   */
  readonly actualizacionAutomatica: boolean;
  /**
   * URL de la página pública de tuCasa (dominio principal), donde cada conjunto publica su
   * página en «/c/<dirección>». Nula si esa página aún no está desplegada.
   */
  readonly paginaPublicaUrl: string | null;
}

export const CONFIGURACION = new InjectionToken<ConfiguracionApp>('CONFIGURACION');

export class ConfiguracionInvalida extends Error {}

function texto(valor: unknown, campo: string): string {
  if (typeof valor !== 'string' || valor.trim() === '') {
    throw new ConfiguracionInvalida(`config.json: falta "${campo}"`);
  }
  return valor.trim();
}

function objeto(valor: unknown, campo: string): Record<string, unknown> {
  if (typeof valor !== 'object' || valor === null) {
    throw new ConfiguracionInvalida(`config.json: falta "${campo}"`);
  }
  return valor as Record<string, unknown>;
}

function urlOpcional(valor: unknown): string | null {
  if (typeof valor !== 'string' || !/^https?:\/\/\S+$/.test(valor.trim())) return null;
  return valor.trim().replace(/\/+$/, '');
}

export function validarConfiguracion(valor: unknown): ConfiguracionApp {
  const raiz = objeto(valor, 'raíz');
  const cognito = objeto(raiz['cognito'], 'cognito');
  const apiUrl = texto(raiz['apiUrl'], 'apiUrl').replace(/\/+$/, '');
  if (!/^https?:\/\//.test(apiUrl)) {
    throw new ConfiguracionInvalida('config.json: "apiUrl" debe ser una URL http(s)');
  }
  return {
    apiUrl,
    cognito: {
      region: texto(cognito['region'], 'cognito.region'),
      userPoolId: texto(cognito['userPoolId'], 'cognito.userPoolId'),
      clientId: texto(cognito['clientId'], 'cognito.clientId'),
    },
    actualizacionAutomatica: raiz['actualizacionAutomatica'] === true,
    paginaPublicaUrl: urlOpcional(raiz['paginaPublicaUrl']),
  };
}

export async function cargarConfiguracion(url = '/config.json'): Promise<ConfiguracionApp> {
  const respuesta = await fetch(url, { cache: 'no-store' });
  if (!respuesta.ok) {
    throw new ConfiguracionInvalida(`No se pudo leer ${url} (HTTP ${respuesta.status})`);
  }
  return validarConfiguracion(await respuesta.json());
}
