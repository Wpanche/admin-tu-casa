import { expect, test } from '@playwright/test';
import type { ReservaExterna, ReservaExternaPublica } from '../src/app/core/api/tipos';
import { Escenario, fechaEn, perfil } from './soporte/escenario';

const ID = '00000000-0000-4000-8000-00000000e001';
const PAGO = '00000000-0000-4000-8000-00000000e101';
const ZONA = '00000000-0000-4000-8000-00000000e201';
const TOKEN = 'token-de-la-reserva-externa-e2e-0123456789';
const HORA = 3_600_000;

function reserva(cambios: Partial<ReservaExterna> = {}): ReservaExterna {
  const fecha = fechaEn(3);
  return {
    id: ID,
    recurso: 'ZONA',
    recursoId: ZONA,
    recursoNombre: 'Salón social',
    fecha,
    horaInicio: '10:00:00',
    horaFin: '14:00:00',
    dias: null,
    desde: `${fecha}T10:00:00-05:00`,
    hasta: `${fecha}T14:00:00-05:00`,
    asistentes: 20,
    tipoVehiculo: null,
    placa: null,
    valor: 200_000,
    estado: 'SOLICITADA',
    pagarAntes: null,
    motivo: null,
    creadaEn: new Date().toISOString(),
    nombre: 'Laura Gómez',
    tipoDocumento: 'CC',
    documento: '1020304050',
    correo: 'laura@correo.example.com',
    telefono: '3109876543',
    observaciones: 'Cumpleaños',
    resueltaEn: null,
    pagadaEn: null,
    canceladaPor: null,
    pagos: [],
    ...cambios,
  };
}

function publica(cambios: Partial<ReservaExternaPublica> = {}): ReservaExternaPublica {
  const {
    nombre,
    correo,
    tipoDocumento: _t,
    documento: _d,
    telefono: _tel,
    observaciones: _o,
    resueltaEn: _r,
    pagadaEn: _p,
    canceladaPor: _c,
    ...franja
  } = reserva({ estado: 'APROBADA', pagarAntes: new Date(Date.now() + 24 * HORA).toISOString() });
  return {
    ...franja,
    conjuntoNombre: 'Conjunto Los Pinos',
    nombre: nombre ?? '',
    correo: correo ?? '',
    wompi: true,
    llaveBreb: {
      llave: '3001234567',
      tipo: 'CELULAR',
      banco: 'Banco registrado en la prueba',
      titular: 'Conjunto Los Pinos',
      nitTitular: null,
    },
    puedePagar: true,
    puedeCancelar: true,
    ...cambios,
  };
}

test.describe('Reservas de externos en el portal', () => {
  test('la administración aprueba, rechaza y verifica transferencias', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const otra = reserva({ id: '00000000-0000-4000-8000-00000000e002', nombre: 'Pedro Ruiz' });
    const enRevision = reserva({
      id: '00000000-0000-4000-8000-00000000e003',
      nombre: 'Ana Torres',
      estado: 'PAGO_EN_REVISION',
      pagarAntes: new Date(Date.now() + 24 * HORA).toISOString(),
      pagos: [
        {
          id: PAGO,
          metodo: 'LLAVE_BRE_B',
          monto: 200_000,
          estado: 'EN_REVISION',
          referenciaTransferencia: 'M12345',
          motivoRechazo: null,
          creadoEn: new Date().toISOString(),
        },
      ],
    });
    e.en('GET', '/reservas-externas', () => [reserva(), otra, enRevision])
      .en('GET', '/reservas-externas/hoy', () => [])
      .en('POST', `/reservas-externas/${ID}/aprobacion`, () =>
        reserva({ estado: 'APROBADA', pagarAntes: new Date().toISOString() }),
      )
      .en('POST', `/reservas-externas/${otra.id}/rechazo`, () =>
        reserva({ ...otra, estado: 'RECHAZADA', motivo: 'Ese día hay mantenimiento' }),
      )
      .en('POST', `/reservas-externas/pagos/${PAGO}/revision`, () =>
        reserva({ ...enRevision, estado: 'CONFIRMADA' }),
      );
    await e.iniciar('/inicio');
    await page.getByRole('link', { name: 'Reservas de externos' }).click();

    await expect(page.getByRole('heading', { name: 'Reservas de externos' })).toBeVisible();
    await expect(page.getByText('Hoy no llega nadie con una reserva de externo.')).toBeVisible();
    await expect(page.getByText('3 por revisar.')).toBeVisible();
    const laura = page.getByRole('listitem').filter({ hasText: 'Laura Gómez' });
    await expect(laura).toContainText('C.C. 1020304050');
    await expect(laura).toContainText('$200.000');
    await laura.getByRole('button', { name: 'Aprobar' }).click();
    await expect(page.getByText('la persona recibió el enlace para pagar')).toBeVisible();
    expect(e.enviadas('POST', `/reservas-externas/${ID}/aprobacion`)).toHaveLength(1);

    await page
      .getByRole('listitem')
      .filter({ hasText: 'Pedro Ruiz' })
      .getByRole('button', { name: 'Rechazar' })
      .click();
    await page.getByRole('dialog').getByLabel('Motivo').fill('Ese día hay mantenimiento');
    await page.getByRole('dialog').getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByText('la persona recibió el motivo')).toBeVisible();
    expect(e.enviadas('POST', `/reservas-externas/${otra.id}/rechazo`)[0].cuerpo).toEqual({
      motivo: 'Ese día hay mantenimiento',
    });

    const ana = page.getByRole('listitem').filter({ hasText: 'Ana Torres' });
    await expect(ana).toContainText('referencia M12345');
    await ana.getByRole('button', { name: 'Recibida' }).click();
    await expect(page.getByText('la reserva quedó confirmada')).toBeVisible();
    expect(e.enviadas('POST', `/reservas-externas/pagos/${PAGO}/revision`)[0].cuerpo).toEqual({
      aprobado: true,
      motivo: null,
    });
  });

  test('portería ve solo las reservas confirmadas de hoy', async ({ page }) => {
    const e = new Escenario(page, perfil('Guarda', ['GUARD']));
    e.en('GET', '/reservas-externas/hoy', () => [
      reserva({
        recurso: 'PARQUEADERO',
        recursoNombre: 'Celda V-01',
        fecha: fechaEn(0),
        horaInicio: null,
        horaFin: null,
        dias: 2,
        asistentes: null,
        tipoVehiculo: 'CARRO',
        placa: 'ABC123',
        estado: 'CONFIRMADA',
      }),
    ]);
    await e.iniciar('/reservas-externas');
    const hoy = page.getByRole('region', { name: 'Hoy en el conjunto' });
    await expect(hoy).toContainText('Celda V-01');
    await expect(hoy).toContainText('placa ABC123');
    await expect(hoy).toContainText('Laura Gómez · C.C. 1020304050');
    await expect(page.getByRole('heading', { name: 'Solicitudes y reservas' })).toHaveCount(0);
    expect(e.enviadas('GET', '/reservas-externas')).toHaveLength(0);
  });
});

test.describe('Página de la reserva para el externo', () => {
  test('reporta la transferencia Bre-B y luego no puede cancelar', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    e.en('GET', `/publico/reservas-externas/${TOKEN}`, () => publica()).en(
      'POST',
      `/publico/reservas-externas/${TOKEN}/transferencia`,
      () =>
        publica({
          estado: 'PAGO_EN_REVISION',
          puedePagar: false,
          puedeCancelar: false,
          llaveBreb: null,
          pagos: [
            {
              id: PAGO,
              metodo: 'LLAVE_BRE_B',
              monto: 200_000,
              estado: 'EN_REVISION',
              referenciaTransferencia: 'M12345',
              motivoRechazo: null,
              creadoEn: new Date().toISOString(),
            },
          ],
        }),
    );
    await e.iniciarSinSesion(`/reserva-externa/${TOKEN}`);

    await expect(page.getByRole('heading', { level: 1 })).toContainText('Salón social');
    await expect(page.getByText('Conjunto Los Pinos · reserva de Laura Gómez')).toBeVisible();
    await expect(page.getByText('Esperando el pago')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pagar con Wompi' })).toBeVisible();
    await expect(page.getByText('3001234567')).toBeVisible();

    await page.getByRole('button', { name: 'Ya transferí' }).click();
    expect(e.enviadas('POST', `/publico/reservas-externas/${TOKEN}/transferencia`)).toHaveLength(0);
    await page.getByLabel('Referencia de la transferencia').fill('M12345');
    await page.getByRole('button', { name: 'Ya transferí' }).click();

    await expect(page.getByText('Pago por verificar')).toBeVisible();
    expect(
      e.enviadas('POST', `/publico/reservas-externas/${TOKEN}/transferencia`)[0].cuerpo,
    ).toEqual({ referencia: 'M12345' });
    await expect(page.getByText('Llave Bre-B · $200.000 · Por verificar')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancelar mi reserva' })).toHaveCount(0);
  });

  test('al volver de Wompi consulta el pago y cancela si aún puede', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    const pendiente = publica({
      pagos: [
        {
          id: PAGO,
          metodo: 'WOMPI',
          monto: 200_000,
          estado: 'PENDIENTE',
          referenciaTransferencia: null,
          motivoRechazo: null,
          creadoEn: new Date().toISOString(),
        },
      ],
    });
    e.en('GET', `/publico/reservas-externas/${TOKEN}`, () => pendiente)
      .en('POST', `/publico/reservas-externas/${TOKEN}/verificacion`, () => pendiente)
      .en('POST', `/publico/reservas-externas/${TOKEN}/cancelacion`, () =>
        publica({ estado: 'CANCELADA', puedePagar: false, puedeCancelar: false }),
      );
    await e.iniciarSinSesion(`/reserva-externa/${TOKEN}`);
    await expect(page.getByText('Esperando el pago')).toBeVisible();
    expect(e.enviadas('POST', `/publico/reservas-externas/${TOKEN}/verificacion`)).toHaveLength(1);

    await page.getByRole('button', { name: 'Cancelar mi reserva' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Cancelar la reserva' }).click();
    await expect(page.getByText('Esta reserva se canceló.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Pagar con Wompi' })).toHaveCount(0);
  });

  test('un enlace que no existe lo dice', async ({ page }) => {
    const e = new Escenario(page, perfil('Sin sesión', []));
    await e.iniciarSinSesion(`/reserva-externa/${TOKEN}`);
    await expect(page.getByRole('heading', { name: 'Enlace no válido' })).toBeVisible();
  });
});
