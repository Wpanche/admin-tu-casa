import { expect, test } from '@playwright/test';
import type { PresenciaComercial } from '../src/app/core/api/tipos';
import { Escenario, errorApi, perfil } from './soporte/escenario';

/** WhatsApp, agenda de demostraciones y cifras públicas de la página de venta (súper administrador). */

const SUPER_ADMIN = { ...perfil('Plataforma', []), superAdmin: true };

test('el súper administrador configura el contacto comercial de la página de venta', async ({
  page,
}) => {
  const e = new Escenario(page, SUPER_ADMIN);
  e.en('GET', '/plataforma/presencia-comercial', (): PresenciaComercial => ({
    whatsapp: null,
    urlDemo: null,
    mostrarCifrasPublicas: false,
  })).en('PUT', '/plataforma/presencia-comercial', (r) => ({
    ...(r.postDataJSON() as PresenciaComercial),
    // La API guarda el WhatsApp en solo dígitos con indicativo.
    whatsapp: '573001234567',
  }));
  await e.iniciar('/');
  await page.getByRole('link', { name: 'Página de venta' }).click();
  await expect(page.getByRole('heading', { name: 'Página de venta' })).toBeVisible();

  const demo = page.getByLabel('Enlace para agendar una demostración');
  await demo.fill('http://agenda.example.com');
  await page.getByLabel('WhatsApp comercial').fill('300 123 4567');
  await page.getByRole('button', { name: 'Guardar' }).click();
  await expect(demo).toHaveAttribute('aria-invalid', 'true');
  await expect(page.getByText('Escribe el enlace completo, empezando por https://')).toBeVisible();
  expect(e.enviadas('PUT', '/plataforma/presencia-comercial')).toHaveLength(0);

  await demo.fill(' https://agenda.example.com/tucasa ');
  await page
    .getByRole('switch', { name: 'Mostrar cuántos conjuntos y viviendas usan tuCasa' })
    .click();
  await page.getByRole('button', { name: 'Guardar' }).click();
  await expect(page.getByText('Página de venta actualizada.')).toBeVisible();
  expect(e.enviadas('PUT', '/plataforma/presencia-comercial')[0].cuerpo).toEqual({
    whatsapp: '300 123 4567',
    urlDemo: 'https://agenda.example.com/tucasa',
    mostrarCifrasPublicas: true,
  });
  await expect(page.getByLabel('WhatsApp comercial')).toHaveValue('+57 300 123 4567');
});

test('el error del WhatsApp que da la API se muestra en el campo', async ({ page }) => {
  const e = new Escenario(page, SUPER_ADMIN);
  e.en('GET', '/plataforma/presencia-comercial', () => ({
    whatsapp: '573001234567',
    urlDemo: 'https://agenda.example.com/tucasa',
    mostrarCifrasPublicas: true,
  })).en('PUT', '/plataforma/presencia-comercial', () =>
    errorApi(422, 'WHATSAPP_INVALIDO', 'Después del + va el indicativo del país: +57 300 123 4567'),
  );
  await e.iniciar('/plataforma/pagina-venta');
  const campo = page.getByLabel('WhatsApp comercial');
  await expect(campo).toHaveValue('+57 300 123 4567');
  await expect(page.getByLabel('Enlace para agendar una demostración')).toHaveValue(
    'https://agenda.example.com/tucasa',
  );
  await campo.fill('+300 123 4567');
  await page.getByRole('button', { name: 'Guardar' }).click();
  await expect(campo).toHaveAttribute('aria-invalid', 'true');
  await expect(
    page.locator('mat-error').filter({ hasText: 'Después del + va el indicativo del país' }),
  ).toBeVisible();
  await expect(campo).toHaveValue('+300 123 4567');
});

test('quien no es súper administrador no entra', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  await e.iniciar('/plataforma/pagina-venta');
  await expect(page.getByRole('heading', { name: 'Página de venta' })).toHaveCount(0);
  expect(e.enviadas('GET', '/plataforma/presencia-comercial')).toHaveLength(0);
});
