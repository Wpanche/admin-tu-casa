import { registerLocaleData } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import localeEsCo from '@angular/common/locales/es-CO';
import {
  type ApplicationConfig,
  inject,
  isDevMode,
  LOCALE_ID,
  provideAppInitializer,
  provideBrowserGlobalErrorListeners,
  provideZonelessChangeDetection,
} from '@angular/core';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { provideServiceWorker } from '@angular/service-worker';
import {
  MAT_FORM_FIELD_DEFAULT_OPTIONS,
  type MatFormFieldDefaultOptions,
} from '@angular/material/form-field';
import { routes } from './app.routes';
import { ClienteCognito } from './core/auth/cliente-cognito';
import { CLIENTE_IDENTIDAD } from './core/auth/identidad';
import { CONFIGURACION, type ConfiguracionApp } from './core/config/configuracion';
import {
  conjuntoInterceptor,
  erroresInterceptor,
  tokenInterceptor,
} from './core/interceptors/interceptores';
import { NotificacionesPushService } from './core/push/notificaciones-push.service';
import { TemaService } from './core/tema/tema.service';
import { ActualizacionService } from './core/version/actualizacion.service';
import { proveerSelectoresFecha } from './shared/selectores-fecha';

/** Raíz de composición: aquí se eligen las implementaciones concretas. */
export function crearConfiguracionApp(config: ConfiguracionApp): ApplicationConfig {
  // Fechas, números y pipes en español de Colombia.
  registerLocaleData(localeEsCo);
  return {
    providers: [
      provideBrowserGlobalErrorListeners(),
      provideZonelessChangeDetection(),
      provideRouter(routes, withComponentInputBinding()),
      provideHttpClient(
        withInterceptors([tokenInterceptor, conjuntoInterceptor, erroresInterceptor]),
      ),
      { provide: LOCALE_ID, useValue: 'es-CO' },
      proveerSelectoresFecha(),
      // Los mensajes bajo los campos crecen en vez de cortarse («Este campo es…»).
      {
        provide: MAT_FORM_FIELD_DEFAULT_OPTIONS,
        useValue: { subscriptSizing: 'dynamic' } satisfies MatFormFieldDefaultOptions,
      },
      { provide: CONFIGURACION, useValue: config },
      { provide: CLIENTE_IDENTIDAD, useClass: ClienteCognito },
      // PWA: caché de la app y notificaciones push (solo en compilaciones de producción).
      provideServiceWorker('ngsw-worker.js', {
        enabled: !isDevMode(),
        registrationStrategy: 'registerWhenStable:30000',
      }),
      // Se crea al inicio para no perder el evento de instalación del navegador.
      provideAppInitializer(() => {
        inject(TemaService);
        inject(NotificacionesPushService);
        inject(ActualizacionService);
      }),
    ],
  };
}
