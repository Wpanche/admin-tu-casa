import { expect, test } from '@playwright/test';
import type { MovimientoBancario, PagoLlaveParqueadero } from '../src/app/core/api/tipos';
import { Escenario, fechaEn, perfil } from './soporte/escenario';

const PAGO_ID = '00000000-0000-4000-8000-000000000a01';
const COBRO_ID = '00000000-0000-4000-8000-000000000a02';
const MOVIMIENTO_ID = '00000000-0000-4000-8000-000000000a03';

function movimiento(): MovimientoBancario {
  return {
    id: MOVIMIENTO_ID,
    fecha: fechaEn(0),
    valor: 6000,
    descripcion: 'TRANSFERENCIA BRE-B M123456',
    referencia: null,
    banco: 'Bancolombia',
    formato: 'BANCOLOMBIA',
    referenciaUnidad: null,
    conciliado: false,
    pagoId: null,
    pagoParqueaderoId: null,
    naturaleza: 'CREDITO',
  };
}

function pendiente(): PagoLlaveParqueadero {
  const ahora = new Date().toISOString();
  return {
    linea: {
      cobro: {
        id: COBRO_ID,
        consecutivo: '2026-000042',
        ocupacionId: '00000000-0000-4000-8000-000000000a04',
        parqueaderoCodigo: 'V-02',
        unidadVisitadaId: '00000000-0000-4000-8000-000000000101',
        unidadEtiqueta: 'Torre 1 - 101',
        placa: 'DDD444',
        tipoVehiculo: 'CARRO',
        entrada: ahora,
        salida: ahora,
        minutosTotales: 130,
        minutosGratis: 30,
        minutosCobrados: 100,
        valorCalculado: 6000,
        valorFinal: 6000,
        estado: 'PAGADO',
        motivoExoneracion: null,
        resueltoEn: ahora,
        tokenComprobante: '00000000-0000-4000-8000-000000000a05',
        enSalida: false,
      },
      pago: {
        id: PAGO_ID,
        cobroId: COBRO_ID,
        metodo: 'LLAVE_BRE_B',
        monto: 6000,
        referencia: 'PQ-E2E-1',
        wompiTransaccionId: null,
        referenciaTransferencia: 'M123456',
        estado: 'POR_CONCILIAR',
        creadoEn: ahora,
        actualizadoEn: ahora,
        movimientoBancarioId: null,
        conciliadoEn: null,
      },
      guardaNombre: 'Gabriel Guarda',
    },
    sugeridos: [movimiento()],
  };
}

test('el administrador concilia un pago de parqueadero por llave Bre-B', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
  let pendientes = [pendiente()];
  e.en('GET', '/cartera/conciliacion-parqueadero', () => pendientes).en(
    'POST',
    `/cartera/conciliacion-parqueadero/${PAGO_ID}`,
    () => {
      const pago = pendientes[0].linea.pago;
      pendientes = [];
      return { ...pago, estado: 'APROBADO', movimientoBancarioId: MOVIMIENTO_ID };
    },
  );
  await e.iniciar('/admin/cartera');
  await page.getByRole('tab', { name: 'Llave Bre-B parqueadero' }).click();
  await expect(page.getByText('Referencia: M123456')).toBeVisible();
  await expect(page.getByText('registró Gabriel Guarda')).toBeVisible();
  // Con un único movimiento que coincide queda elegido: la conciliación es en un clic.
  await page.getByRole('button', { name: 'Conciliar' }).click();
  await expect(page.getByText('Pago de parqueadero conciliado')).toBeVisible();
  await expect(
    page.getByText('No hay pagos de parqueadero por llave Bre-B pendientes de conciliar.'),
  ).toBeVisible();
  expect(e.enviadas('POST', `/cartera/conciliacion-parqueadero/${PAGO_ID}`)[0].cuerpo).toEqual({
    movimientoId: MOVIMIENTO_ID,
  });
});

test('el administrador rechaza un pago por llave que no llegó y el cobro se reabre', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
  let pendientes = [{ ...pendiente(), sugeridos: [] }];
  e.en('GET', '/cartera/conciliacion-parqueadero', () => pendientes).en(
    'POST',
    `/cartera/conciliacion-parqueadero/${PAGO_ID}/rechazo`,
    () => {
      const pago = pendientes[0].linea.pago;
      pendientes = [];
      return { ...pago, estado: 'RECHAZADO' };
    },
  );
  await e.iniciar('/admin/cartera');
  await page.getByRole('tab', { name: 'Llave Bre-B parqueadero' }).click();
  // Sin movimientos que coincidan no se concilia, pero sí se puede rechazar.
  await expect(page.getByText('Referencia: M123456')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Conciliar' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Rechazar' }).click();
  await page.getByLabel('Motivo del rechazo').fill('No aparece en el extracto');
  await page.getByRole('dialog').getByRole('button', { name: 'Rechazar' }).click();
  await expect(
    page.getByText('Pago rechazado. El cobro 2026-000042 quedó pendiente.'),
  ).toBeVisible();
  expect(
    e.enviadas('POST', `/cartera/conciliacion-parqueadero/${PAGO_ID}/rechazo`)[0].cuerpo,
  ).toEqual({ motivo: 'No aparece en el extracto' });
});
