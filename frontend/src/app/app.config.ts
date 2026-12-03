import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  type ApplicationConfig,
  provideBrowserGlobalErrorListeners,
  provideZonelessChangeDetection,
} from '@angular/core';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { routes } from './app.routes';
import { ClienteCognito } from './core/auth/cliente-cognito';
import { CLIENTE_IDENTIDAD } from './core/auth/identidad';
import { CONFIGURACION, type ConfiguracionApp } from './core/config/configuracion';
import {
  conjuntoInterceptor,
  erroresInterceptor,
  tokenInterceptor,
} from './core/interceptors/interceptores';

/** Raíz de composición: aquí se eligen las implementaciones concretas. */
export function crearConfiguracionApp(config: ConfiguracionApp): ApplicationConfig {
  return {
    providers: [
      provideBrowserGlobalErrorListeners(),
      provideZonelessChangeDetection(),
      provideRouter(routes, withComponentInputBinding()),
      provideHttpClient(withInterceptors([tokenInterceptor, conjuntoInterceptor, erroresInterceptor])),
      { provide: CONFIGURACION, useValue: config },
      { provide: CLIENTE_IDENTIDAD, useClass: ClienteCognito },
    ],
  };
}
