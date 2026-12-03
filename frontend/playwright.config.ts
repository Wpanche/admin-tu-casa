import { defineConfig, devices } from '@playwright/test';

/**
 * Pruebas E2E de los criterios de aceptación. La app corre con `ng serve`; la sesión de Cognito
 * y las respuestas del API se reemplazan dentro de cada prueba (ver `e2e/soporte`), de modo que
 * no se necesita AWS ni base de datos. Las reglas de negocio se prueban en el backend (pytest);
 * aquí se prueba que la interfaz las muestre y envíe lo que el contrato del API espera.
 */
const PUERTO = 4321;

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  forbidOnly: !!process.env['CI'],
  retries: process.env['CI'] ? 1 : 0,
  reporter: process.env['CI'] ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://localhost:${PUERTO}`,
    locale: 'es-CO',
    timezoneId: 'America/Bogota',
    trace: 'off',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npx ng serve --port ${PUERTO}`,
    url: `http://localhost:${PUERTO}`,
    reuseExistingServer: !process.env['CI'],
    timeout: 180_000,
  },
});
