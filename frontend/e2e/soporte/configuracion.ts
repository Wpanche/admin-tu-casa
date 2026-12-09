import type { Page } from '@playwright/test';

/**
 * Abre una sección de la configuración como lo haría una persona: con el menú lateral en
 * pantallas anchas o con la lista «Sección» en las angostas.
 */
export async function abrirSeccion(page: Page, nombre: string): Promise<void> {
  const menu = page.getByRole('navigation', { name: 'Secciones de la configuración' });
  const selector = page.getByRole('combobox', { name: 'Sección' });
  await menu.or(selector).first().waitFor();
  if (await menu.isVisible()) {
    await menu.getByRole('link', { name: nombre, exact: true }).click();
  } else {
    await selector.click();
    await page.getByRole('option', { name: nombre, exact: true }).click();
    // Que la lista termine de cerrarse, para que el siguiente clic la vuelva a abrir.
    await page.getByRole('listbox').waitFor({ state: 'detached' });
  }
  await page.getByRole('heading', { level: 2, name: nombre, exact: true }).waitFor();
}
