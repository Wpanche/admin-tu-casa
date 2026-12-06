import { expect, test } from '@playwright/test';
import type {
  DetalleFacturaSuscripcion,
  DetalleSuscripcion,
  FacturaSuscripcion,
  MetricasPlataforma,
  Perfil,
  Suscripcion,
} from '../src/app/core/api/tipos';
import { CONJUNTO_ID, Escenario, fechaEn, perfil } from './soporte/escenario';

const SUSCRIPCION_ID = '00000000-0000-4000-8000-000000000801';
const FACTURA_ID = '00000000-0000-4000-8000-000000000802';

function suscripcion(cambios: Partial<Suscripcion> = {}): Suscripcion {
  return {
    id: SUSCRIPCION_ID,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    estado: 'EN_MORA',
    periodicidad: 'MENSUAL',
    fechaInicio: fechaEn(-40),
    finPrueba: null,
    creadaEn: new Date().toISOString(),
    canceladaEn: null,
    motivoCancelacion: null,
    ...cambios,
  };
}

function factura(cambios: Partial<FacturaSuscripcion> = {}): FacturaSuscripcion {
  return {
    id: FACTURA_ID,
    numero: 12,
    suscripcionId: SUSCRIPCION_ID,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    periodoDesde: fechaEn(-40),
    periodoHasta: fechaEn(-11),
    periodicidad: 'MENSUAL',
    cantidadViviendas: 120,
    valorBase: 480_000,
    pasos: [
      { concepto: '120 viviendas × $ 4.000', valor: 480_000, negociado: false },
      { concepto: 'Descuento negociado 10 %', valor: -48_000, negociado: true },
    ],
    valorTotal: 432_000,
    valorPagado: 0,
    saldo: 432_000,
    fechaEmision: fechaEn(-40),
    fechaVencimiento: fechaEn(-30),
    estado: 'VENCIDA',
    anuladaEn: null,
    motivoAnulacion: null,
    ...cambios,
  };
}

function superAdmin(): Perfil {
  return { ...perfil('Sofía Plataforma', []), superAdmin: true };
}

test.describe('Suscripciones', () => {
  test('la administración suspendida ve el aviso y descarga sus facturas', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/suscripcion', () => ({
      estado: 'SUSPENDIDA',
      periodicidad: 'MENSUAL',
      finPrueba: null,
      facturas: [factura()],
    })).en('GET', `/suscripcion/facturas/${FACTURA_ID}/pdf`, () => ({
      url: 'about:blank',
    }));
    await e.iniciar('/suscripcion');
    await expect(page.getByText('Suscripción suspendida:')).toBeVisible();
    await expect(page.locator('[data-estado]')).toHaveText('Suspendida');
    await expect(page.getByRole('cell', { name: /432\.000/ }).first()).toBeVisible();
    await page.getByRole('button', { name: 'PDF' }).click();
    await expect
      .poll(() => e.enviadas('GET', `/suscripcion/facturas/${FACTURA_ID}/pdf`).length)
      .toBe(1);
  });

  test('el súper administrador registra el pago de una factura vencida', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    let actual = factura();
    const pagos: DetalleFacturaSuscripcion['pagos'] = [];
    const detalle = (): DetalleSuscripcion => ({
      suscripcion: suscripcion({ estado: actual.estado === 'PAGADA' ? 'ACTIVA' : 'EN_MORA' }),
      condiciones: [],
      facturas: [actual],
      viviendas: 120,
    });
    const rutaConjunto = `/plataforma/conjuntos/${CONJUNTO_ID}`;
    const rutaFactura = `/plataforma/facturas-suscripcion/${FACTURA_ID}`;
    e.en('GET', rutaConjunto, () => ({
      id: CONJUNTO_ID,
      nombre: 'Conjunto de pruebas E2E',
      nit: '900000000',
      direccion: 'Calle 1 # 2-3',
      ciudad: 'Bogotá',
      telefono: null,
      emailAdministracion: null,
      etapa: 'EN_OPERACION',
      activo: true,
    }))
      .en('GET', `${rutaConjunto}/actas`, () => [])
      .en('GET', `${rutaConjunto}/organos`, () => [])
      .en('GET', `${rutaConjunto}/propietarios`, () => [])
      .en('GET', '/plataforma/suscripciones', () => [detalle().suscripcion])
      .en('GET', `/plataforma/suscripciones/${SUSCRIPCION_ID}`, detalle)
      .en('GET', rutaFactura, () => ({ factura: actual, pagos }))
      .en('POST', `${rutaFactura}/pagos`, () => {
        actual = factura({ valorPagado: 432_000, saldo: 0, estado: 'PAGADA' });
        pagos.push({
          id: '00000000-0000-4000-8000-000000000803',
          monto: 432_000,
          metodo: 'TRANSFERENCIA',
          referencia: 'TRF-889',
          fechaPago: fechaEn(0),
          registradoPorNombre: 'Sofía Plataforma',
          registradoEn: new Date().toISOString(),
        });
        return { factura: actual, pagos };
      });
    await e.iniciar(`/plataforma/conjuntos/${CONJUNTO_ID}`);
    await expect(page.getByText('En mora', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Detalle' }).click();
    await expect(page.getByText('Descuento negociado 10 %')).toBeVisible();
    await page.getByLabel('Referencia').fill('TRF-889');
    await page.getByRole('button', { name: 'Registrar pago' }).click();
    await expect(page.getByText('Activa', { exact: true })).toBeVisible();
    await expect(page.getByText('Factura 12 · Pagada')).toBeVisible();
    expect(e.enviadas('POST', `${rutaFactura}/pagos`)[0].cuerpo).toEqual({
      monto: 432_000,
      metodo: 'TRANSFERENCIA',
      referencia: 'TRF-889',
      fechaPago: fechaEn(0),
    });
  });

  test('las métricas señalan los conjuntos que operan sin suscripción', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    const metricas: MetricasPlataforma = {
      conjuntosActivos: 2,
      viviendasTotales: 240,
      suscripciones: { ACTIVA: 1 },
      ingresosRecurrentesMensuales: 432_000,
      saldoVencido: 0,
      recaudadoMes: 432_000,
      sinSuscripcion: [{ id: CONJUNTO_ID, nombre: 'Conjunto sin cobro E2E' }],
    };
    e.en('GET', '/plataforma/metricas', () => metricas).en(
      'GET',
      '/plataforma/suscripciones',
      () => [suscripcion({ estado: 'ACTIVA' })],
    );
    await e.iniciar('/plataforma/suscripciones');
    await expect(page.locator('[data-metrica="sin-suscripcion"]')).toHaveText('Sin suscripción: 1');
    const enlace = page.getByRole('link', { name: 'Conjunto sin cobro E2E' });
    await expect(enlace).toHaveAttribute('href', `/plataforma/conjuntos/${CONJUNTO_ID}`);
  });

  test('tras un abono el formulario queda limpio con el nuevo saldo', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    let actual = factura();
    const pagos: DetalleFacturaSuscripcion['pagos'] = [];
    const rutaConjunto = `/plataforma/conjuntos/${CONJUNTO_ID}`;
    const rutaFactura = `/plataforma/facturas-suscripcion/${FACTURA_ID}`;
    e.en('GET', rutaConjunto, () => ({
      id: CONJUNTO_ID,
      nombre: 'Conjunto de pruebas E2E',
      nit: '900000000',
      direccion: 'Calle 1 # 2-3',
      ciudad: 'Bogotá',
      telefono: null,
      emailAdministracion: null,
      etapa: 'EN_OPERACION',
      activo: true,
    }))
      .en('GET', `${rutaConjunto}/actas`, () => [])
      .en('GET', `${rutaConjunto}/organos`, () => [])
      .en('GET', `${rutaConjunto}/propietarios`, () => [])
      .en('GET', '/plataforma/suscripciones', () => [suscripcion()])
      .en('GET', `/plataforma/suscripciones/${SUSCRIPCION_ID}`, () => ({
        suscripcion: suscripcion(),
        condiciones: [],
        facturas: [actual],
        viviendas: 120,
      }))
      .en('GET', rutaFactura, () => ({ factura: actual, pagos }))
      .en('POST', `${rutaFactura}/pagos`, () => {
        actual = factura({ valorPagado: 200_000, saldo: 232_000 });
        pagos.push({
          id: '00000000-0000-4000-8000-000000000804',
          monto: 200_000,
          metodo: 'TRANSFERENCIA',
          referencia: 'TRF-ABONO',
          fechaPago: fechaEn(0),
          registradoPorNombre: 'Sofía Plataforma',
          registradoEn: new Date().toISOString(),
        });
        return { factura: actual, pagos };
      });
    await e.iniciar(`/plataforma/conjuntos/${CONJUNTO_ID}`);
    await page.getByRole('button', { name: 'Detalle' }).click();
    await page.getByLabel('Monto').fill('200000');
    await page.getByLabel('Referencia').fill('TRF-ABONO');
    await page.getByRole('button', { name: 'Registrar pago' }).click();
    await expect(page.getByText('Pago registrado.')).toBeVisible();
    await expect(page.getByLabel('Referencia')).toHaveValue('');
    await expect(page.getByLabel('Monto')).toHaveValue('232000');
  });
});
