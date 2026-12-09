import { registerLocaleData } from '@angular/common';
import { provideHttpClient } from '@angular/common/http';
import localeEsCo from '@angular/common/locales/es-CO';
import {
  LOCALE_ID,
  provideBrowserGlobalErrorListeners,
  provideZonelessChangeDetection,
} from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import { provideRouter, withComponentInputBinding, withInMemoryScrolling } from '@angular/router';
import { CONFIGURACION_LANDING, cargarConfiguracion } from './app/configuracion';
import { Raiz } from './app/raiz';
import { RUTAS } from './app/rutas';

async function iniciar(): Promise<void> {
  registerLocaleData(localeEsCo);
  const config = await cargarConfiguracion();
  await bootstrapApplication(Raiz, {
    providers: [
      provideBrowserGlobalErrorListeners(),
      provideZonelessChangeDetection(),
      provideHttpClient(),
      provideRouter(
        RUTAS,
        withComponentInputBinding(),
        withInMemoryScrolling({ anchorScrolling: 'enabled' }),
      ),
      { provide: LOCALE_ID, useValue: 'es-CO' },
      { provide: CONFIGURACION_LANDING, useValue: config },
    ],
  });
}

iniciar().catch((error: unknown) => {
  console.error(error);
  document.body.textContent = 'No se pudo cargar la página. Intenta de nuevo más tarde.';
});
