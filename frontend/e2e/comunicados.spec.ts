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

  test('muestra títulos, resaltado, alineación y tablas con la tipografía de lectura', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', '/comunicados', () => [
      comunicado({
        categoria: 'ASAMBLEA',
        fijado: true,
        contenido:
          '<h2 class="tc-alinear-centro">Orden del día</h2>' +
          '<p>Traer el <mark>poder firmado</mark>.</p><hr>' +
          '<table><tbody><tr><th><p>Hora</p></th><th><p>Tema</p></th></tr>' +
          '<tr><td><p>8:00</p></td><td><p>Quórum</p></td></tr></tbody></table>' +
          '<p><a href="https://ejemplo.com" target="_blank" rel="noopener noreferrer nofollow">' +
          'Reglamento</a></p>',
      }),
    ]);
    await e.iniciar('/comunicados');
    const tarjeta = page.locator('mat-card').first();
    await expect(tarjeta.locator('.tc-publicacion-categoria')).toContainText('Asamblea');
    await expect(tarjeta.locator('.tc-publicacion-fijado')).toContainText('Fijado');
    const titulo = tarjeta.getByRole('heading', { name: 'Orden del día' });
    await expect(titulo).toHaveCSS('text-align', 'center');
    await expect(tarjeta.locator('mark')).toHaveText('poder firmado');
    const tabla = tarjeta.getByRole('region', { name: 'Tabla' });
    await expect(tabla.getByRole('columnheader', { name: 'Tema' })).toBeVisible();
    await expect(tabla.getByRole('cell', { name: 'Quórum' })).toBeVisible();
    const enlace = tarjeta.getByRole('link', { name: /Reglamento/ });
    await expect(enlace).toHaveAttribute('target', '_blank');
    await expect(enlace).toHaveAttribute('rel', 'noopener noreferrer nofollow');
  });

  test('neutraliza el HTML peligroso aunque llegue del servidor', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let alertas = 0;
    page.on('dialog', (d) => {
      alertas++;
      void d.dismiss();
    });
    e.en('GET', '/comunicados', () => [
      comunicado({
        contenido:
          '<p style="position:fixed;inset:0;background:red" onclick="alert(1)">Hola</p>' +
          '<p><img src="x" onerror="alert(2)"><a href="javascript:alert(3)">Clic</a></p>' +
          '<p><svg onload="alert(4)"></svg><iframe src="javascript:alert(5)"></iframe></p>' +
          '<script>alert(6)</script>',
      }),
    ]);
    await e.iniciar('/comunicados');
    const tarjeta = page.locator('mat-card').first();
    await expect(tarjeta.getByText('Hola')).toBeVisible();
    await tarjeta.getByRole('link', { name: /Clic/ }).click();
    await tarjeta.getByText('Hola').click();
    const html = await tarjeta.locator('tc-vista-texto').innerHTML();
    for (const prohibido of [
      'style=',
      'onclick',
      'onerror',
      'onload',
      '<script',
      '<iframe',
      '<svg',
    ]) {
      expect(html).not.toContain(prohibido);
    }
    expect(html).not.toMatch(/href="javascript:/);
    expect(alertas).toBe(0);
  });

  test('recorta los comunicados largos con «Leer más»', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const parrafos = Array.from({ length: 20 }, (_, i) => `<p>Párrafo número ${i + 1}.</p>`);
    e.en('GET', '/comunicados', () => [comunicado({ contenido: parrafos.join('') })]);
    await e.iniciar('/comunicados');
    const leerMas = page.getByRole('button', { name: 'Leer más' });
    await expect(leerMas).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByText('Párrafo número 20.')).not.toBeInViewport();
    await leerMas.click();
    const verMenos = page.getByRole('button', { name: 'Ver menos' });
    await expect(verMenos).toHaveAttribute('aria-expanded', 'true');
    await page.getByText('Párrafo número 20.').scrollIntoViewIfNeeded();
    await expect(page.getByText('Párrafo número 20.')).toBeInViewport();
  });

  test('el editor arma títulos, alineación, resaltado y tablas', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/comunicados', () => []).en('POST', '/comunicados', () => comunicado());
    await e.iniciar('/comunicados');
    await page.getByLabel('Título').fill('Asamblea');
    const contenido = page.getByRole('textbox', { name: 'Contenido' });
    const barra = page.getByRole('toolbar', { name: 'Herramientas de formato' });
    await contenido.click();
    await barra.getByRole('button', { name: 'Estilo: Párrafo' }).click();
    await page.getByRole('menuitemradio', { name: 'Título', exact: true }).click();
    await expect(page.getByRole('menu')).toHaveCount(0);
    await page.keyboard.type('Orden del día');
    await barra.getByRole('button', { name: 'Alineación' }).click();
    await page.getByRole('menuitemradio', { name: 'Centrar' }).click();
    await expect(page.getByRole('menu')).toHaveCount(0);
    await page.keyboard.press('Enter');
    await barra.getByRole('button', { name: 'Resaltar' }).click();
    await page.keyboard.type('Puntual');
    await barra.getByRole('button', { name: 'Resaltar' }).click();
    await page.keyboard.press('Enter');
    await barra.getByRole('button', { name: 'Tabla' }).click();
    await page.getByRole('menuitem', { name: /Insertar tabla/ }).click();
    await expect(page.getByRole('menu')).toHaveCount(0);
    await barra.getByRole('button', { name: 'Tabla' }).click();
    await page.getByRole('menuitem', { name: 'Eliminar columna' }).click();
    await expect(page.getByRole('menu')).toHaveCount(0);
    await page.keyboard.type('Hora');
    await page.getByRole('button', { name: 'Publicar' }).click();
    await expect(page.getByText('Comunicado publicado.')).toBeVisible();
    const html = String(
      (e.enviadas('POST', '/comunicados')[0].cuerpo as Record<string, unknown>)['contenido'],
    );
    expect(html).toContain('<h2 class="tc-alinear-centro">Orden del día</h2>');
    expect(html).toContain('<mark>Puntual</mark>');
    expect(html).toContain('<table><tbody><tr><th><p>Hora</p></th><th><p></p></th></tr>');
    expect(html).not.toContain('style=');
  });
});
