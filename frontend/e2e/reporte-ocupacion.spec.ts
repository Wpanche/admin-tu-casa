import { expect, test } from '@playwright/test';
import { Escenario, perfil } from './soporte/escenario';

const REPORTE = {
  desde: '2026-11-05',
  hasta: '2026-12-04',
  usoPorHora: [
    { hora: 8, residentes: 12, visitantes: 3 },
    { hora: 18, residentes: 20, visitantes: 9 },
  ],
  celdasMasUsadas: [],
  excesos: [],
};

function escenario(page: import('@playwright/test').Page): Escenario {
  return new Escenario(page, perfil('Admin', ['ADMIN'])).en(
    'GET',
    '/parqueaderos/reportes/ocupacion',
    () => REPORTE,
  );
}

test('el gráfico de uso por hora describe el pico y se recorre con el teclado', async ({
  page,
}) => {
  await escenario(page).iniciar('/admin/parqueaderos');
  await page.getByRole('tab', { name: 'Reporte de ocupación' }).click();

  const grafico = page.getByRole('img', { name: /Uso por hora/ });
  await expect(grafico).toHaveAccessibleName(/Residentes: pico a las 18:00 con 20/);
  await expect(grafico).toHaveAccessibleName(/Visitantes: pico a las 18:00 con 9/);

  await grafico.focus();
  await page.keyboard.press('End');
  await expect(page.getByRole('status').filter({ hasText: '23:00' })).toHaveText(
    '23:00: 0 residentes y 0 visitantes.',
  );
  for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowLeft');
  await expect(page.getByRole('status').filter({ hasText: '18:00' })).toHaveText(
    '18:00: 20 residentes y 9 visitantes.',
  );
});

test('el tema elegido se aplica a todo el portal y se recuerda', async ({ page }) => {
  await escenario(page).iniciar('/admin/parqueaderos');
  const html = page.locator('html');
  await expect(html).not.toHaveAttribute('data-tema');

  await page.getByRole('button', { name: /^Tema:/ }).click();
  await page.getByRole('menuitemradio', { name: 'Oscuro' }).click();
  await expect(html).toHaveAttribute('data-tema', 'oscuro');
  await expect(page.getByRole('button', { name: 'Tema: Oscuro' })).toBeVisible();

  await page.reload();
  await expect(html).toHaveAttribute('data-tema', 'oscuro');

  await page.getByRole('button', { name: 'Tema: Oscuro' }).click();
  await expect(page.getByRole('menuitemradio', { name: 'Oscuro' })).toHaveAttribute(
    'aria-checked',
    'true',
  );
  await page.getByRole('menuitemradio', { name: 'Según el sistema' }).click();
  await expect(html).not.toHaveAttribute('data-tema');
});
