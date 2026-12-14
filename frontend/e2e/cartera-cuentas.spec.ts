import { expect, test } from '@playwright/test';
import type { CuentaCobro, PagoCuota } from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, errorApi, fechaEn, perfil } from './soporte/escenario';

function periodo(desplazamiento: number): string {
  const hoy = new Date();
  const mes = new Date(hoy.getFullYear(), hoy.getMonth() + desplazamiento, 1);
  return `${mes.getFullYear()}-${String(mes.getMonth() + 1).padStart(2, '0')}`;
}

const CUENTA: CuentaCobro = {
  id: '00000000-0000-4000-8000-000000000d01',
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  periodo: periodo(0),
  numero: '2026-000012',
  fechaEmision: fechaEn(-5),
  fechaVencimiento: fechaEn(10),
  valorCapital: 320000,
  valorInteresMora: 0,
  capitalPagado: 0,
  interesPagado: 0,
  saldoPendiente: 320000,
  valorTotal: 320000,
  estado: 'PENDIENTE',
};

const PAGO: PagoCuota = {
  id: '00000000-0000-4000-8000-000000000d11',
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  cuentaCobroId: CUENTA.id,
  registradoPorNombre: 'Ana Administradora',
  monto: 320000,
  canal: 'EFECTIVO',
  metodo: 'EFECTIVO',
  referencia: null,
  tieneComprobante: false,
  estado: 'APROBADO',
  movimientoBancarioId: null,
  observacionAdmin: null,
  fechaPago: fechaEn(0),
  resueltoEn: new Date().toISOString(),
  recibo: '2026-000007',
  saldoAFavor: 0,
  creadoEn: new Date().toISOString(),
};

test.describe('Cuentas de cobro del administrador', () => {
  test('factura solo el mes actual o el anterior, después de confirmar cuántas unidades', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/cuentas', () => [])
      .en('GET', '/cartera/facturacion/vista-previa', (_, q) => ({
        periodo: q.get('periodo'),
        unidadesPorFacturar: 24,
        existentes: 0,
      }))
      .en('POST', '/cartera/facturacion', () => ({
        periodo: periodo(0),
        creadas: 24,
        existentes: 0,
        totalFacturado: 7680000,
        sumaCoeficientes: '100.0000',
      }));
    await e.iniciar('/admin/cartera?pestana=cuentas');

    const mes = page.getByLabel('Mes a facturar');
    await expect(mes).toHaveAttribute('min', periodo(-1));
    await expect(mes).toHaveAttribute('max', periodo(0));
    await page.getByRole('button', { name: `Facturar ${periodo(0)}` }).click();
    const confirmacion = page.getByRole('dialog', { name: `¿Facturar ${periodo(0)}?` });
    await expect(confirmacion).toContainText('para 24 unidades');
    await expect(confirmacion).toContainText('se enviará por correo');
    // Cancelar no factura.
    await confirmacion.getByRole('button', { name: 'Cancelar' }).click();
    expect(e.enviadas('POST', '/cartera/facturacion')).toHaveLength(0);

    await page.getByRole('button', { name: `Facturar ${periodo(0)}` }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Facturar' }).click();
    await expect(page.getByText('24 cuentas nuevas')).toBeVisible();
    expect(e.enviadas('POST', '/cartera/facturacion')[0].cuerpo).toEqual({
      periodo: periodo(0),
      forzar: false,
    });
  });

  test('un efectivo que parece repetido se registra solo si se confirma', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/cuentas', () => [CUENTA]).en('POST', '/cartera/pagos/efectivo', () =>
      e.enviadas('POST', '/cartera/pagos/efectivo').length === 1
        ? errorApi(
            409,
            'PAGO_POSIBLEMENTE_DUPLICADO',
            'Ya hay un pago aprobado de Torre 1 101 por $320.000 del mismo día.',
          )
        : PAGO,
    );
    await e.iniciar('/admin/cartera?pestana=cuentas');

    await page.getByRole('button', { name: 'Pago en efectivo de Torre 1 101' }).click();
    const valor = page.getByRole('dialog').getByLabel('Valor recibido en pesos');
    await valor.fill('320000');
    await page.getByRole('dialog').getByRole('button', { name: 'Registrar' }).click();
    const confirmacion = page.getByRole('dialog', { name: '¿Es un pago diferente?' });
    await expect(confirmacion).toContainText('del mismo día');
    await confirmacion.getByRole('button', { name: 'Sí, registrarlo' }).click();
    await expect(page.getByText('Pago registrado. Recibo 2026-000007')).toBeVisible();
    const envios = e.enviadas('POST', '/cartera/pagos/efectivo');
    expect(
      envios.map((l) => (l.cuerpo as { confirmarDuplicado: boolean }).confirmarDuplicado),
    ).toEqual([false, true]);
  });
});
