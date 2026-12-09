import { registerLocaleData } from '@angular/common';
import { provideHttpClient } from '@angular/common/http';
import localeEsCo from '@angular/common/locales/es-CO';
import {
  LOCALE_ID,
  provideBrowserGlobalErrorListeners,
  provideZonelessChangeDetection,
} from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';
import { CONFIGURACION_LANDING, cargarConfiguracion } from './app/configuracion';
import { Landing } from './app/landing';

async function iniciar(): Promise<void> {
  registerLocaleData(localeEsCo);
  const config = await cargarConfiguracion();
  await bootstrapApplication(Landing, {
    providers: [
      provideBrowserGlobalErrorListeners(),
      provideZonelessChangeDetection(),
      provideHttpClient(),
      { provide: LOCALE_ID, useValue: 'es-CO' },
      { provide: CONFIGURACION_LANDING, useValue: config },
    ],
  });
}

iniciar().catch((error: unknown) => {
  console.error(error);
  document.body.textContent = 'No se pudo cargar la página. Intenta de nuevo más tarde.';
});
