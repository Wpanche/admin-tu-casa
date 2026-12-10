import { expect, test } from '@playwright/test';
import { expediente } from './soporte/datos';
import { Escenario, errorApi, fechaEn, perfil } from './soporte/escenario';

test.describe('Convivencia', () => {
  test('el consejero vota la sanción y no puede votar dos veces', async ({ page }) => {
    const usuario = perfil('Carlos Consejero', ['CONSEJO']);
    const e = new Escenario(page, usuario);
    let actual = expediente({}, [], true);
    const ruta = `/convivencia/procesos/${actual.proceso.id}`;
    e.en('GET', ruta, () => actual).en('POST', `${ruta}/votos`, () => {
      actual = expediente({}, [
        {
          consejeroId: usuario.usuario.id,
          consejeroNombre: 'Carlos Consejero',
          sancionar: true,
          comentario: null,
          votadoEn: new Date().toISOString(),
        },
      ]);
      return actual;
    });
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(page.getByText('0 de 3 consejeros han votado; decide la mayoría.')).toBeVisible();
    await page.getByRole('button', { name: 'Sancionar' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Votar' }).click();
    await expect(page.getByText('1 de 3 consejeros han votado; decide la mayoría.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sancionar' })).toHaveCount(0);
    expect(e.enviadas('POST', `${ruta}/votos`)[0].cuerpo).toEqual({
      sancionar: true,
      comentario: null,
    });
  });

  test('un consejero que no fue convocado a la ronda no ve los botones de voto', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Nueva Consejera', ['CONSEJO']));
    const actual = expediente({}, [], false);
    e.en('GET', `/convivencia/procesos/${actual.proceso.id}`, () => actual);
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(page.getByText('0 de 3 consejeros han votado; decide la mayoría.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sancionar' })).toHaveCount(0);
  });

  test('la unidad presenta descargos dentro del plazo', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let actual = expediente({
      estado: 'CITADO_A_DESCARGOS',
      ronda: null,
      plazoDescargos: fechaEn(5),
    });
    const ruta = `/convivencia/procesos/${actual.proceso.id}`;
    e.en('GET', ruta, () => actual).en('POST', `${ruta}/descargos`, () => {
      actual = expediente({ estado: 'EN_DECISION' });
      return actual;
    });
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await page.getByRole('button', { name: 'Presentar descargos' }).click();
    await page.getByLabel('Texto').fill('No estaba en casa esa noche.');
    await page.getByRole('button', { name: 'Enviar' }).click();
    await expect(page.getByText('En decisión')).toBeVisible();
    expect(e.enviadas('POST', `${ruta}/descargos`)[0].cuerpo).toMatchObject({
      texto: '<p>No estaba en casa esa noche.</p>',
    });
  });

  test('la multa en firme muestra que pasa a la cuenta de cobro', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const actual = expediente({
      estado: 'EN_FIRME',
      ronda: null,
      valorMulta: 600000,
      cobrada: true,
    });
    e.en('GET', `/convivencia/procesos/${actual.proceso.id}`, () => actual);
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(page.getByText('incluida en la cuenta de cobro')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Interponer recurso' })).toHaveCount(0);
  });

  test('la sanción con restricción muestra los días y, en firme, el periodo exacto', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let actual = expediente({
      estado: 'SANCIONADO',
      ronda: null,
      valorMulta: 0,
      plazoRecurso: fechaEn(3),
      diasRestriccion: 30,
    });
    e.en('GET', `/convivencia/procesos/${actual.proceso.id}`, () => actual);
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(
      page.getByText(/Sin reservas de zonas no esenciales durante 30 días desde que la sanción/),
    ).toBeVisible();

    actual = expediente({
      estado: 'EN_FIRME',
      ronda: null,
      valorMulta: 0,
      diasRestriccion: 30,
      restriccionDesde: fechaEn(0),
      restriccionHasta: fechaEn(29),
    });
    await page.reload();
    const [anio, mes, dia] = fechaEn(29).split('-');
    await expect(
      page.getByText(
        new RegExp(`Sin reservas de zonas no esenciales del .* al ${dia}/${mes}/${anio}`),
      ),
    ).toBeVisible();
  });

  test('un proceso archivado no muestra la restricción de la conducta', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const actual = expediente({ estado: 'ARCHIVADO', ronda: null, diasRestriccion: 30 });
    e.en('GET', `/convivencia/procesos/${actual.proceso.id}`, () => actual);
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(page.getByText('Archivado')).toBeVisible();
    await expect(page.getByText(/zonas no esenciales/)).toHaveCount(0);
  });

  test('sin consejo habilitado el proceso queda pendiente de instancia y se remite a la asamblea', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let actual = expediente({ estado: 'PENDIENTE_INSTANCIA', consejerosRequeridos: 0 }, []);
    const ruta = `/convivencia/procesos/${actual.proceso.id}`;
    e.en('GET', ruta, () => actual)
      .en('POST', `${ruta}/reapertura`, () =>
        errorApi(409, 'SIN_CONSEJO', 'No hay consejeros habilitados para decidir el proceso'),
      )
      .en('POST', `${ruta}/remision-asamblea`, () => {
        actual = expediente({ estado: 'SANCIONADO', ronda: null, valorMulta: 100000 });
        return actual;
      });
    await e.iniciar(`/convivencia/${actual.proceso.id}`);
    await expect(page.getByText('Pendiente de instancia')).toBeVisible();
    await expect(page.getByRole('status')).toContainText('no corre ningún plazo');
    await expect(page.getByRole('button', { name: 'Archivar' })).toBeVisible();

    await page.getByRole('button', { name: 'Reabrir votación' }).click();
    const dialogo = page.getByRole('dialog');
    await dialogo.getByLabel(/Motivo/).fill('Se eligió un consejero nuevo');
    await dialogo.getByRole('button', { name: 'Reabrir' }).click();
    await expect(
      page.getByText('No hay consejeros habilitados para decidir el proceso'),
    ).toBeVisible();
    // El aviso de error puede tapar los botones de abajo: se cierra, como haría la persona.
    await page.getByRole('button', { name: 'Cerrar' }).click();

    await page.getByRole('button', { name: 'Remitir a la asamblea' }).click();
    const remision = page.getByRole('form', { name: 'Remisión a la asamblea' });
    await remision.getByLabel('Fecha de la asamblea').fill(fechaEn(-1));
    await remision.getByLabel('Motivo de la remisión').fill('Todo el consejo está impedido');
    await remision.getByLabel('Multa (opcional)').fill('100000');
    await remision.getByLabel('Texto de la decisión').fill('La asamblea impone la multa.');
    await remision.getByLabel('Acta de la asamblea').setInputFiles({
      name: 'acta.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 acta'),
    });
    await remision.getByRole('button', { name: 'Registrar decisión' }).click();
    await expect(page.getByText('Sancionado')).toBeVisible();
    expect(e.enviadas('POST', `${ruta}/remision-asamblea`)[0].cuerpo).toEqual({
      sancionar: 'true',
      fechaAsamblea: fechaEn(-1),
      motivo: 'Todo el consejo está impedido',
      texto: '<p>La asamblea impone la multa.</p>',
      valorMulta: '100000',
      acta: 'acta.pdf',
    });
  });
});
