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

  test('portería ve las reservas del día sin valor ni nombre de quien reservó', async ({ page }) => {
    const e = new Escenario(page, perfil('Pedro Guarda', ['GUARD']));
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/porteria/reservas', () => [
        {
          id: '00000000-0000-4000-8000-000000000502',
          zonaNombre: ZONA.nombre,
          unidadEtiqueta: 'Torre 1 101',
          fecha: fechaEn(0),
          horaInicio: '10:00:00',
          horaFin: '12:00:00',
          asistentes: 10,
          estado: 'CONFIRMADA',
        },
      ]);
    await e.iniciar('/zonas-comunes');
    const hoy = page.getByRole('region', { name: 'Reservas de hoy' });
    await expect(hoy.getByText('· Torre 1 101 · 10 asistentes')).toBeVisible();
    await expect(hoy.getByText('Ana Residente')).toHaveCount(0);
  });

  test('el propietario que no vive en la unidad consulta sus reservas pero no reserva', async ({
    page,
  }) => {
    const base = perfil('Olga Propietaria', ['RESIDENT']);
    const e = new Escenario(page, {
      ...base,
      membresias: base.membresias.map((m) => ({ ...m, resideEnUnidad: false })),
    });
    const cancelada = reserva({
      estado: 'CANCELADA',
      valor: 150000,
      pagadaEn: new Date().toISOString(),
      reembolsadaEn: `${fechaEn(0)}T15:00:00-05:00`,
      reembolsoValor: 150000,
    });
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [cancelada]);
    await e.iniciar('/zonas-comunes');
    await expect(page.getByRole('heading', { name: 'Mis reservas' })).toBeVisible();
    await expect(page.getByText(/Reembolso de \$\s?150\.000/)).toBeVisible();
    await expect(page.getByRole('heading', { name: /^Reservar/ })).toHaveCount(0);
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

  test('la unidad con restricción por sanción la ve y el servidor rechaza la zona no esencial', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const procesoId = '00000000-0000-4000-8000-000000000801';
    const [anio, mes, dia] = fechaEn(29).split('-');
    e.en('GET', '/zonas-comunes', () => [ZONA])
      .en('GET', `/zonas-comunes/${ZONA.id}/ocupacion`, () => [])
      .en('GET', '/reservas', () => [])
      .en('GET', '/convivencia/restricciones', () => [
        {
          procesoId,
          radicado: 'CONV-2026-0001',
          unidadId: UNIDAD_ID,
          unidadEtiqueta: 'Torre 1 101',
          desde: fechaEn(0),
          hasta: fechaEn(29),
        },
      ])
      .en('POST', '/reservas', () =>
        errorApi(
          409,
          'UNIDAD_RESTRINGIDA',
          `La unidad no puede reservar zonas comunes no esenciales hasta el ${dia}/${mes}/${anio} por la sanción CONV-2026-0001`,
        ),
      );
    await e.iniciar('/zonas-comunes');

    const aviso = page.getByRole('region', { name: 'Restricción por sanción' });
    await expect(aviso).toContainText(`al ${dia}/${mes}/${anio}`);
    await expect(aviso.getByRole('link', { name: 'CONV-2026-0001' })).toHaveAttribute(
      'href',
      `/convivencia/${procesoId}`,
    );
    await expect(aviso).toContainText('Las zonas esenciales se siguen reservando con normalidad.');

    await page.getByLabel('Fecha').fill(fechaEn(2));
    await page.getByLabel('Desde').fill('10:00');
    await page.getByLabel('Hasta').fill('12:00');
    await page.getByLabel('Acepto el reglamento de uso de la zona').check();
    await page.getByRole('button', { name: 'Reservar' }).click();
    await expect(
      page.getByText(/no puede reservar zonas comunes no esenciales hasta el .* por la sanción/),
    ).toBeVisible();
  });
});
