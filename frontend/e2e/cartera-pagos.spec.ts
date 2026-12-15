import { expect, test } from '@playwright/test';
import type { PagoCuota } from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, fechaEn, perfil } from './soporte/escenario';

const PAGO: PagoCuota = {
  id: '00000000-0000-4000-8000-000000000e11',
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  cuentaCobroId: null,
  registradoPorNombre: 'Ana Administradora',
  monto: 320000,
  canal: 'EFECTIVO',
  metodo: 'EFECTIVO',
  referencia: null,
  tieneComprobante: false,
  estado: 'APROBADO',
  movimientoBancarioId: null,
  observacionAdmin: null,
  fechaPago: fechaEn(-3),
  resueltoEn: new Date().toISOString(),
  recibo: '2026-000041',
  saldoAFavor: 0,
  creadoEn: new Date().toISOString(),
  anuladoEn: null,
  anuladoPorNombre: null,
  motivoAnulacion: null,
  devolucionFecha: null,
  tieneSoporteAnulacion: false,
};

const OTRO: PagoCuota = {
  ...PAGO,
  id: '00000000-0000-4000-8000-000000000e12',
  unidadEtiqueta: 'Torre 2 202',
  monto: 150000,
  canal: 'COMPROBANTE',
  metodo: 'TRANSFERENCIA',
  referencia: 'TRX-889',
  recibo: '2026-000042',
};

test.describe('Todos los pagos del conjunto', () => {
  test('la administración ve los pagos aprobados del rango y anula uno', async ({ page }) => {
    const motivo = 'El efectivo se registró dos veces por error';
    let pagos = [PAGO, OTRO];
    const filtros: URLSearchParams[] = [];
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/pagos', (_, parametros) => {
      filtros.push(parametros);
      return pagos;
    }).en('POST', `/cartera/pagos/${PAGO.id}/anulacion`, () => {
      const anulado: PagoCuota = {
        ...PAGO,
        estado: 'ANULADO',
        anuladoEn: new Date().toISOString(),
        anuladoPorNombre: 'Ana Administradora',
        motivoAnulacion: motivo,
      };
      pagos = [anulado, OTRO];
      return anulado;
    });
    await e.iniciar('/admin/cartera?pestana=todos-los-pagos');

    await expect(page.getByRole('region', { name: 'Pagos del conjunto' })).toContainText(
      'Torre 2 202',
    );
    expect(filtros[0].get('estado')).toBe('APROBADO');
    expect(filtros[0].get('desde')).toMatch(/^\d{4}-\d{2}-01$/);
    expect(filtros[0].get('hasta')).toBe(fechaEn(0));
    await expect(page.getByText('2 de 2 pagos')).toBeVisible();
    await expect(page.getByText(/aprobados en la lista: \$\s?470\.000/)).toBeVisible();

    await page.getByRole('button', { name: 'Anular pago' }).first().click();
    const dialogo = page.getByRole('dialog', {
      name: `¿Anular el pago del recibo ${PAGO.recibo}?`,
    });
    // Efectivo: basta el motivo, no se pide devolución.
    await expect(dialogo.getByLabel('Día de la devolución')).toHaveCount(0);
    await dialogo.getByLabel('Motivo de la anulación').fill(motivo);
    await dialogo.getByRole('button', { name: 'Anular pago' }).click();

    await expect(page.getByText(`Recibo ${PAGO.recibo} anulado.`)).toBeVisible();
    expect(e.enviadas('POST', `/cartera/pagos/${PAGO.id}/anulacion`)[0].cuerpo).toEqual({
      motivo,
    });
    await expect(page.getByText(`por Ana Administradora: ${motivo}`)).toBeVisible();
    await expect(page.getByText(/aprobados en la lista: \$\s?150\.000/)).toBeVisible();
  });

  test('el consejo consulta los pagos pero no puede anularlos', async ({ page }) => {
    const e = new Escenario(page, perfil('Carlos Consejero', ['CONSEJO']));
    e.en('GET', '/cartera/pagos', () => [PAGO, OTRO]);
    await e.iniciar('/admin/cartera?pestana=todos-los-pagos');

    await expect(page.getByRole('region', { name: 'Pagos del conjunto' })).toContainText(
      PAGO.recibo ?? '',
    );
    await expect(page.getByRole('button', { name: 'Anular pago' })).toHaveCount(0);
    await expect(
      page.getByRole('button', { name: `Descargar el recibo ${PAGO.recibo}` }),
    ).toBeVisible();
  });
});
