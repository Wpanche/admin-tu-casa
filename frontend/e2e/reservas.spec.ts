import { expect, test } from '@playwright/test';
import { reserva, ZONA } from './soporte/datos';
import { Escenario, UNIDAD_ID, errorApi, fechaEn, perfil } from './soporte/escenario';

test.describe('Zonas comunes y reservas', () => {
  test('el residente ve la ocupación y el servidor bloquea la reserva si la unidad está en mora', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [
        {
          fecha: fechaEn(1),
          horaInicio: '18:00:00',
          horaFin: '20:00:00',
          estado: 'CONFIRMADA',
          propia: false,
        },
      ])
      .en('GET', '/reservas', () => [])
      .en('POST', '/reservas', () =>
        errorApi(
          409,
          'UNIDAD_EN_MORA',
          'Tu unidad presenta saldo vencido; ponte al día para reservar',
        ),
      );
    await e.iniciar('/zonas-comunes');

    await expect(page.getByText('18:00–20:00')).toBeVisible();
    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel('Asistentes').fill('8');
    const reservar = page.getByRole('button', { name: 'Reservar' });
    // Sin aceptar el reglamento el formulario no se envía y el foco va a la casilla pendiente.
    await reservar.click();
    const reglamento = page.getByLabel('Acepto el reglamento de uso de la zona');
    await expect(reglamento).toBeFocused();
    expect(e.enviadas('POST', '/reservas')).toHaveLength(0);
    await reglamento.check();
    await reservar.click();

    await expect(
      page.getByText('Tu unidad presenta saldo vencido; ponte al día para reservar'),
    ).toBeVisible();
    const [enviada] = e.enviadas('POST', '/reservas');
    expect(enviada.cuerpo).toMatchObject({
      zonaId: ZONA.id,
      unidadId: UNIDAD_ID,
      fecha: fechaEn(2),
      horaInicio: '10:00',
      horaFin: '12:00',
      asistentes: 8,
      aceptoReglamento: true,
    });
  });

  test('el residente reserva y la reserva queda confirmada', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const creadas: ReturnType<typeof reserva>[] = [];
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => creadas)
      .en('POST', '/reservas', () => {
        const nueva = reserva({ fecha: fechaEn(2) });
        creadas.push(nueva);
        return nueva;
      });
    await e.iniciar('/zonas-comunes');
    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel('Acepto el reglamento de uso de la zona').check();
    await page.getByRole('button', { name: 'Reservar' }).click();
    await expect(page.getByText('Reserva confirmada.')).toBeVisible();
    await expect(page.getByRole('cell', { name: 'Confirmada' })).toBeVisible();
  });

  test('la administración rechaza una reserva pendiente con motivo', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let pendiente = reserva({ estado: 'PENDIENTE_PAGO', valor: 150000 });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [pendiente])
      .en('POST', `/reservas/${pendiente.id}/resolucion`, () => {
        pendiente = { ...pendiente, estado: 'RECHAZADA', motivo: 'El salón está en mantenimiento' };
        return pendiente;
      });
    await e.iniciar('/zonas-comunes');
    await page.getByRole('button', { name: 'Rechazar' }).click();
    await page.getByLabel('Motivo (se envía al residente)').fill('El salón está en mantenimiento');
    await page.getByRole('dialog').getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByRole('cell', { name: /Rechazada/ })).toBeVisible();
    expect(e.enviadas('POST', `/reservas/${pendiente.id}/resolucion`)[0].cuerpo).toEqual({
      aprobar: false,
      motivo: 'El salón está en mantenimiento',
    });
  });

  test('el auditor consulta las zonas sin listar reservas ni ver errores', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Auditora', ['AUDITOR']));
    e.en('GET', '/zonas-comunes', () => [ZONA]).en(
      'GET',
      `/zonas-comunes/${ZONA.id}/ocupacion`,
      () => [],
    );
    await e.iniciar('/zonas-comunes');
    await expect(page.getByText(ZONA.nombre).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Mis reservas' })).toHaveCount(0);
    await expect(page.getByRole('alert')).toHaveCount(0);
    expect(e.enviadas('GET', '/reservas')).toHaveLength(0);
  });
});
