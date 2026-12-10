import { expect, test } from '@playwright/test';
import { detallePqrs, pqrs } from './soporte/datos';
import { Escenario, UNIDAD_ID, perfil } from './soporte/escenario';

test.describe('PQRS', () => {
  test('el residente radica con evidencia y ve el radicado consecutivo', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const radicada = pqrs({ tieneEvidencia: true });
    e.en('GET', '/pqrs', () => [])
      .en('POST', '/pqrs', () => radicada)
      .en('GET', `/pqrs/${radicada.id}`, () => detallePqrs(radicada));
    await e.iniciar('/pqrs');
    await page.getByRole('radio', { name: 'Queja' }).click();
    await page.getByRole('textbox', { name: 'Asunto' }).fill('Ruido en la noche');
    await page.getByLabel('Descripción').fill('Música alta después de las 10 p. m.');
    await page
      .getByLabel(/Evidencia/)
      .setInputFiles({ name: 'foto.png', mimeType: 'image/png', buffer: Buffer.from('png') });
    await page.getByRole('button', { name: 'Radicar' }).click();

    await expect(page.getByText(`PQRS radicada con el número ${radicada.radicado}.`)).toBeVisible();
    await expect(page.getByRole('heading', { name: new RegExp(radicada.radicado) })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Evidencia' })).toBeVisible();
    expect(e.enviadas('POST', '/pqrs')[0].cuerpo).toMatchObject({
      unidadId: UNIDAD_ID,
      tipo: 'QUEJA',
      asunto: 'Ruido en la noche',
      evidencia: 'foto.png',
    });
  });

  test('la administración da la respuesta oficial y luego cierra la PQRS', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let actual = detallePqrs(pqrs());
    e.en('GET', `/pqrs/${actual.pqrs.id}`, () => actual)
      .en('POST', `/pqrs/${actual.pqrs.id}/mensajes`, () => {
        actual = detallePqrs({ ...actual.pqrs, estado: 'RESUELTO' }, [
          {
            id: '00000000-0000-4000-8000-000000000711',
            autorNombre: 'Admin',
            mensaje: 'Se habló con la unidad vecina.',
            tieneAdjunto: false,
            deAdministracion: true,
            esRespuestaOficial: true,
            creadoEn: new Date().toISOString(),
          },
        ]);
        return actual;
      })
      .en('POST', `/pqrs/${actual.pqrs.id}/cerrar`, () => {
        actual = detallePqrs({ ...actual.pqrs, estado: 'CERRADO' }, actual.mensajes);
        return actual;
      });
    await e.iniciar(`/pqrs/${actual.pqrs.id}`);
    await page.getByLabel('Respuesta', { exact: true }).fill('Se habló con la unidad vecina.');
    await page.getByLabel(/Respuesta oficial/).check();
    await page.getByRole('button', { name: 'Enviar' }).click();
    await expect(page.getByText('Respuesta oficial', { exact: true })).toBeVisible();
    await expect(page.getByText('Resuelta', { exact: true })).toBeVisible();
    expect(e.enviadas('POST', `/pqrs/${actual.pqrs.id}/mensajes`)[0].cuerpo).toMatchObject({
      mensaje: '<p>Se habló con la unidad vecina.</p>', // el editor entrega HTML
      respuestaOficial: 'true',
    });
    await page.getByRole('button', { name: 'Cerrar PQRS' }).click();
    await expect(page.getByText('Cerrada', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Enviar' })).toHaveCount(0);
  });

  test('el residente cierra su PQRS resuelta', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let actual = detallePqrs(pqrs({ estado: 'RESUELTO' }));
    e.en('GET', `/pqrs/${actual.pqrs.id}`, () => actual).en(
      'POST',
      `/pqrs/${actual.pqrs.id}/cerrar`,
      () => {
        actual = detallePqrs({ ...actual.pqrs, estado: 'CERRADO' });
        return actual;
      },
    );
    await e.iniciar(`/pqrs/${actual.pqrs.id}`);
    await page.getByRole('button', { name: 'Cerrar PQRS' }).click();
    await expect(page.getByRole('button', { name: 'Cerrar PQRS' })).toHaveCount(0);
    expect(e.enviadas('POST', `/pqrs/${actual.pqrs.id}/cerrar`)).toHaveLength(1);
  });
});
