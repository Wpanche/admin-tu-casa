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
    await page
      .getByLabel(/Adjunto/)
      .setInputFiles({
        name: 'aviso.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('%PDF-1.4'),
      });
    await page.getByRole('button', { name: 'Publicar' }).click();
    await expect(page.getByText('Comunicado publicado.')).toBeVisible();
    expect(e.enviadas('POST', '/comunicados')[0].cuerpo).toMatchObject({
      titulo: 'Fumigación',
      contenido: 'Sábado 8 a. m. en zonas comunes.',
      categoria: 'GENERAL',
      fijado: 'true',
      adjunto: 'aviso.pdf',
    });
    await expect(page.locator('mat-card-title').first()).toContainText('Fumigación');
  });
});
