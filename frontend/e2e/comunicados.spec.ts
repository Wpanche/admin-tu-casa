import { expect, test } from '@playwright/test';
import { comunicado } from './soporte/datos';
import { Escenario, perfil } from './soporte/escenario';

test.describe('Muro de comunicados', () => {
  test('muestra primero los fijados y no interpreta HTML del contenido', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', '/comunicados', () => [
      comunicado({
        id: '00000000-0000-4000-8000-000000000611',
        titulo: 'Asamblea ordinaria',
        fijado: true,
        categoria: 'ASAMBLEA',
      }),
      comunicado({ contenido: '<b>Importante</b>\nSegunda línea', adjuntoNombre: 'horario.pdf' }),
    ]);
    await e.iniciar('/comunicados');
    const titulos = page.locator('mat-card-title');
    await expect(titulos.first()).toContainText('Asamblea ordinaria');
    await expect(page.getByText('<b>Importante</b>', { exact: false })).toBeVisible();
    await expect(page.locator('mat-card b')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /horario\.pdf/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Publicar' })).toHaveCount(0);
  });

  test('la administración publica un comunicado fijado con adjunto', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const muro: ReturnType<typeof comunicado>[] = [];
    e.en('GET', '/comunicados', () => muro).en('POST', '/comunicados', () => {
      const nuevo = comunicado({ titulo: 'Fumigación', fijado: true, adjuntoNombre: 'aviso.pdf' });
      muro.push(nuevo);
      return nuevo;
    });
    await e.iniciar('/comunicados');
    await page.getByLabel('Título').fill('Fumigación');
    await page.getByLabel('Contenido').fill('Sábado 8 a. m. en zonas comunes.');
    await page.getByLabel('Fijar arriba del muro').check();
    await page.getByLabel(/Adjunto/).setInputFiles({
      name: 'aviso.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4'),
    });
    await page.getByRole('button', { name: 'Publicar' }).click();
    await expect(page.getByText('Comunicado publicado.')).toBeVisible();
    expect(e.enviadas('POST', '/comunicados')[0].cuerpo).toMatchObject({
      titulo: 'Fumigación',
      contenido: '<p>Sábado 8 a. m. en zonas comunes.</p>',
      categoria: 'GENERAL',
      fijado: 'true',
      adjunto: 'aviso.pdf',
    });
    await expect(page.locator('mat-card-title').first()).toContainText('Fumigación');
  });

  test('muestra con formato el contenido escrito en el editor', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', '/comunicados', () => [
      comunicado({
        contenido:
          '<p>Corte de <strong>agua</strong></p><ul><li>Torre 1</li><li>Torre 2</li></ul>' +
          '<p><a href="https://ejemplo.com">Detalles</a></p><script>alert(1)</script>',
      }),
    ]);
    await e.iniciar('/comunicados');
    const tarjeta = page.locator('mat-card').first();
    await expect(tarjeta.locator('strong')).toHaveText('agua');
    await expect(tarjeta.getByRole('listitem')).toHaveCount(2);
    await expect(tarjeta.getByRole('link', { name: 'Detalles' })).toHaveAttribute(
      'href',
      'https://ejemplo.com',
    );
    await expect(tarjeta.locator('script')).toHaveCount(0);
  });

  test('el editor aplica negrita y listas desde la barra de formato', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/comunicados', () => []).en('POST', '/comunicados', () => comunicado());
    await e.iniciar('/comunicados');
    await page.getByLabel('Título').fill('Mantenimiento');
    const contenido = page.getByRole('textbox', { name: 'Contenido' });
    const barra = page.getByRole('toolbar', { name: 'Herramientas de formato' });
    await contenido.click();
    await barra.getByRole('button', { name: 'Negrita' }).click();
    await expect(barra.getByRole('button', { name: 'Negrita' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await page.keyboard.type('Importante');
    await barra.getByRole('button', { name: 'Negrita' }).click();
    await page.keyboard.press('Enter');
    await barra.getByRole('button', { name: 'Lista con viñetas' }).click();
    await page.keyboard.type('Ascensores');
    await expect(page.locator('.tc-editor-pie')).toHaveText('23 / 10000');
    await page.getByRole('button', { name: 'Publicar' }).click();
    await expect(page.getByText('Comunicado publicado.')).toBeVisible();
    expect(e.enviadas('POST', '/comunicados')[0].cuerpo).toMatchObject({
      contenido: '<p><strong>Importante</strong></p><ul><li><p>Ascensores</p></li></ul>',
    });
  });

  test('el editor no deja publicar un contenido vacío', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/comunicados', () => []);
    await e.iniciar('/comunicados');
    await page.getByLabel('Título').fill('Mantenimiento');
    await page.getByRole('button', { name: 'Publicar' }).click();
    await expect(page.getByRole('textbox', { name: 'Contenido' })).toBeFocused();
    await expect(page.getByText('Este campo es obligatorio.')).toBeVisible();
    expect(e.enviadas('POST', '/comunicados')).toHaveLength(0);
  });
});
