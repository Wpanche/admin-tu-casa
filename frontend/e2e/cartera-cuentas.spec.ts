import { expect, test } from '@playwright/test';
import type { CuentaCobro, DetalleCuenta, PagoCuota } from '../src/app/core/api/tipos';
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
  anuladaEn: null,
  anuladaPorNombre: null,
  motivoAnulacion: null,
  refacturaDeId: null,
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
  anuladoEn: null,
  anuladoPorNombre: null,
  motivoAnulacion: null,
  devolucionFecha: null,
  tieneSoporteAnulacion: false,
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

  test('anula una cuenta con su motivo y vuelve a facturar la unidad', async ({ page }) => {
    const motivo = 'Se facturó con el coeficiente equivocado';
    const pagada: CuentaCobro = {
      ...CUENTA,
      capitalPagado: 320000,
      saldoPendiente: 0,
      estado: 'PAGADA',
    };
    const anulada: CuentaCobro = {
      ...pagada,
      capitalPagado: 0,
      estado: 'ANULADA',
      anuladaEn: new Date().toISOString(),
      anuladaPorNombre: 'Ana Administradora',
      motivoAnulacion: motivo,
    };
    const nueva: CuentaCobro = {
      ...CUENTA,
      id: '00000000-0000-4000-8000-000000000d02',
      numero: '2026-000013',
      refacturaDeId: CUENTA.id,
    };
    let cuentas: CuentaCobro[] = [pagada];
    const detalle = (cuenta: CuentaCobro): DetalleCuenta => ({
      cuenta,
      items: [
        {
          id: '00000000-0000-4000-8000-000000000d21',
          descripcion: 'Cuota de administración',
          valor: 320000,
          esParqueadero: false,
          esMulta: false,
        },
      ],
      intereses: [],
      aplicaciones: [
        {
          pagoId: PAGO.id,
          cuentaCobroId: CUENTA.id,
          periodo: CUENTA.periodo,
          montoInteres: 0,
          montoCapital: 320000,
          fecha: fechaEn(0),
          revertidaEn: cuenta.estado === 'ANULADA' ? new Date().toISOString() : null,
        },
      ],
    });
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/cuentas', () => cuentas)
      .en('GET', `/cartera/cuentas/${CUENTA.id}`, () => detalle(cuentas[0]))
      .en('GET', `/cartera/cuentas/${nueva.id}`, () => detalle(nueva))
      .en('GET', '/cartera/pagos', () => [PAGO])
      .en('GET', `/cartera/cuentas/${CUENTA.id}/anulacion/vista-previa`, () => ({
        aporteFondo: 3200,
        saldoFondo: 500000,
        saldoFondoResultante: 496800,
        fondoQuedaNegativo: false,
      }))
      .en('POST', `/cartera/cuentas/${CUENTA.id}/anulacion`, () => {
        cuentas = [anulada];
        return anulada;
      })
      .en('POST', `/cartera/cuentas/${CUENTA.id}/refacturacion`, () => {
        cuentas = [anulada, nueva];
        return nueva;
      });
    await e.iniciar('/admin/cartera?pestana=cuentas');

    await page.getByRole('button', { name: `Detalle de ${CUENTA.numero}` }).click();
    await page.getByRole('button', { name: 'Anular cuenta' }).click();
    const dialogo = page.getByRole('dialog', { name: `¿Anular la cuenta ${CUENTA.numero}?` });
    await expect(dialogo).toContainText('vuelve a ser saldo a favor');
    await expect(dialogo).toContainText('consejo y a la revisoría fiscal');
    await expect(dialogo).toContainText('Su aporte al fondo de imprevistos ($3.200) se reversa');
    await expect(dialogo).not.toContainText('quedará en negativo');
    // Un motivo muy corto no se envía.
    await dialogo.getByLabel('Motivo de la anulación').fill('Error');
    await dialogo.getByRole('button', { name: 'Anular cuenta' }).click();
    await expect(dialogo).toContainText('al menos 10 caracteres');
    expect(e.enviadas('POST', `/cartera/cuentas/${CUENTA.id}/anulacion`)).toHaveLength(0);
    await dialogo.getByLabel('Motivo de la anulación').fill(motivo);
    await dialogo.getByRole('button', { name: 'Anular cuenta' }).click();
    await expect(page.getByText(`Cuenta ${CUENTA.numero} anulada.`)).toBeVisible();
    expect(e.enviadas('POST', `/cartera/cuentas/${CUENTA.id}/anulacion`)[0].cuerpo).toEqual({
      motivo,
    });
    const seccion = page.getByRole('region', { name: `${CUENTA.numero} · Torre 1 101` });
    await expect(seccion).toContainText('Cuenta anulada');
    await expect(seccion).toContainText(`Motivo: ${motivo}`);
    await expect(seccion).toContainText('Revertido el');
    await expect(page.getByRole('cell', { name: 'Anulada', exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Volver a facturar esta unidad' }).click();
    const confirmacion = page.getByRole('dialog');
    await expect(confirmacion).toContainText('con los valores de la cuenta original');
    await confirmacion.getByRole('button', { name: 'Volver a facturar' }).click();
    await expect(page.getByText('Cuenta 2026-000013 generada.')).toBeVisible();
    expect(e.enviadas('POST', `/cartera/cuentas/${CUENTA.id}/refacturacion`)).toHaveLength(1);
    await expect(page.getByText('Reemplaza una cuenta anulada')).toBeVisible();
  });

  test('advierte antes de anular si el fondo de imprevistos quedará en negativo', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/cuentas', () => [CUENTA])
      .en('GET', `/cartera/cuentas/${CUENTA.id}`, () => ({
        cuenta: CUENTA,
        items: [],
        intereses: [],
        aplicaciones: [],
      }))
      .en('GET', '/cartera/pagos', () => [])
      .en('GET', `/cartera/cuentas/${CUENTA.id}/anulacion/vista-previa`, () => ({
        aporteFondo: 3200,
        saldoFondo: 1000,
        saldoFondoResultante: -2200,
        fondoQuedaNegativo: true,
      }));
    await e.iniciar('/admin/cartera?pestana=cuentas');

    await page.getByRole('button', { name: `Detalle de ${CUENTA.numero}` }).click();
    await page.getByRole('button', { name: 'Anular cuenta' }).click();
    const dialogo = page.getByRole('dialog', { name: `¿Anular la cuenta ${CUENTA.numero}?` });
    const advertencia = dialogo.getByRole('alert');
    await expect(advertencia).toContainText('el fondo de imprevistos quedará en negativo');
    await expect(advertencia).toContainText('Hoy tiene $1.000');
    await expect(advertencia).toContainText('tendrá -$2.200');
    await expect(advertencia).toContainText('Se avisará al consejo');
    await dialogo.getByRole('button', { name: 'Cancelar' }).click();
    await expect(dialogo).toBeHidden();
    expect(e.enviadas('POST', `/cartera/cuentas/${CUENTA.id}/anulacion`)).toHaveLength(0);
  });

  test('el fondo en negativo se resalta con un aviso', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/fondo', () => ({ saldo: -2200, movimientos: [] })).en(
      'GET',
      '/documentos',
      () => [],
    );
    await e.iniciar('/admin/cartera?pestana=fondo');
    await expect(page.getByText('-$2.200')).toBeVisible();
    await expect(page.getByRole('alert')).toContainText('El fondo de imprevistos está en negativo');
  });

  test('anular un pago en línea exige la fecha y el soporte de la devolución', async ({ page }) => {
    const motivo = 'El residente pagó dos veces la misma cuota';
    const enLinea: PagoCuota = { ...PAGO, canal: 'WOMPI', metodo: 'PSE' };
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/cartera/cuentas', () => [CUENTA])
      .en('GET', `/cartera/cuentas/${CUENTA.id}`, () => ({
        cuenta: CUENTA,
        items: [],
        intereses: [],
        aplicaciones: [],
      }))
      .en('GET', '/cartera/pagos', () => [enLinea])
      .en('POST', `/cartera/pagos/${PAGO.id}/anulacion`, () => ({
        ...enLinea,
        estado: 'ANULADO',
        anuladoEn: new Date().toISOString(),
        motivoAnulacion: motivo,
        devolucionFecha: fechaEn(0),
        tieneSoporteAnulacion: true,
      }));
    await e.iniciar('/admin/cartera?pestana=cuentas');

    await page.getByRole('button', { name: `Detalle de ${CUENTA.numero}` }).click();
    await page.getByRole('button', { name: 'Anular pago' }).click();
    const dialogo = page.getByRole('dialog', {
      name: `¿Anular el pago del recibo ${PAGO.recibo}?`,
    });
    await expect(dialogo).toContainText('tuCasa no devuelve el dinero');
    await dialogo.getByLabel('Motivo de la anulación').fill(motivo);
    await dialogo.getByRole('button', { name: 'Anular pago' }).click();
    // Sin la fecha de la devolución no se envía: el foco va al campo que falta.
    await expect(dialogo.getByLabel('Día de la devolución')).toBeFocused();
    await expect(dialogo).toContainText('Este campo es obligatorio');
    await dialogo
      .getByLabel('Día de la devolución')
      .fill(fechaEn(0).split('-').reverse().join('/'));
    await dialogo.getByRole('button', { name: 'Anular pago' }).click();
    await expect(dialogo).toContainText('Adjunta el soporte de la devolución');
    expect(e.enviadas('POST', `/cartera/pagos/${PAGO.id}/anulacion`)).toHaveLength(0);

    await dialogo.getByLabel('Soporte de la devolución').setInputFiles({
      name: 'devolucion.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4'),
    });
    await dialogo.getByRole('button', { name: 'Anular pago' }).click();
    await expect(page.getByText(`Recibo ${PAGO.recibo} anulado.`)).toBeVisible();
    expect(e.enviadas('POST', `/cartera/pagos/${PAGO.id}/anulacion`)[0].cuerpo).toEqual({
      motivo,
      devolucionFecha: fechaEn(0),
      soporte: 'devolucion.pdf',
    });
  });
});
