import { bootstrapApplication } from '@angular/platform-browser';
import { App } from './app/app';
import { crearConfiguracionApp } from './app/app.config';
import { configurarCognito } from './app/core/auth/cliente-cognito';
import { cargarConfiguracion } from './app/core/config/configuracion';

async function iniciar(): Promise<void> {
  const config = await cargarConfiguracion();
  configurarCognito(config);
  await bootstrapApplication(App, crearConfiguracionApp(config));
}

iniciar().catch((error: unknown) => {
  console.error(error);
  document.body.textContent = 'No se pudo iniciar tuCasa. Intenta de nuevo más tarde.';
});
