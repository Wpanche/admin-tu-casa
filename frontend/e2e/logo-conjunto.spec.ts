import { expect, test } from '@playwright/test';
import { API, Escenario, perfil } from './soporte/escenario';
import { configuracionConvivencia } from './soporte/datos';

// PNG de 1×1 píxel.
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
);

test('la administración sube el logo y aparece en la barra del portal', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  let logo: Buffer | null = null;
  e.en('GET', '/configuracion', () => configuracionConvivencia())
    .en('PUT', '/conjunto/logo', () => {
      logo = PNG;
      return null;
    })
    .en('DELETE', '/conjunto/logo', () => {
      logo = null;
      return null;
    });
  await e.iniciar('/admin/configuracion?seccion=general');
  // La imagen es binaria: se sirve fuera del doble JSON del API.
  await page.route(`${API}/conjunto/logo`, (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    return logo
      ? route.fulfill({ status: 200, contentType: 'image/png', body: logo })
      : route.fulfill({ status: 404, json: { codigo: 'SIN_LOGO', mensaje: 'Sin logo' } });
  });

  const barra = page.locator('mat-toolbar');
  await expect(barra.getByRole('img', { name: /^Logo de/ })).toHaveCount(0);
  const seccion = page.getByRole('group', { name: 'Logo' });
  await expect(seccion).toContainText('JPG o PNG de hasta 2 MB');

  // Un archivo que no es imagen se rechaza antes de enviarlo.
  await seccion.locator('input[type="file"]').setInputFiles({
    name: 'logo.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4'),
  });
  await expect(seccion.getByRole('alert')).toHaveText('El logo debe ser una imagen JPG o PNG.');
  expect(e.enviadas('PUT', '/conjunto/logo')).toHaveLength(0);

  await seccion.locator('input[type="file"]').setInputFiles({
    name: 'logo.png',
    mimeType: 'image/png',
    buffer: PNG,
  });
  await expect(page.getByText('Logo actualizado.')).toBeVisible();
  expect(e.enviadas('PUT', '/conjunto/logo')).toHaveLength(1);
  await expect(seccion.getByRole('img', { name: 'Logo actual del conjunto' })).toBeVisible();
  await expect(barra.getByRole('img', { name: /^Logo de/ })).toBeVisible();

  await seccion.getByRole('button', { name: 'Quitar logo' }).click();
  await expect(page.getByText('Logo quitado.')).toBeVisible();
  await expect(barra.getByRole('img', { name: /^Logo de/ })).toHaveCount(0);
  await expect(seccion.getByRole('button', { name: 'Subir logo' })).toBeVisible();
});
