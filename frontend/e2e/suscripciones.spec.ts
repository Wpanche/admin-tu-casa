import { expect, test } from '@playwright/test';
import type {
  Conjunto,
  DetalleFacturaSuscripcion,
  DetalleSuscripcion,
  FacturaSuscripcion,
  MetricasPlataforma,
  Perfil,
  Suscripcion,
  Tarifa,
} from '../src/app/core/api/tipos';
import { CONJUNTO_ID, Escenario, errorApi, fechaEn, perfil } from './soporte/escenario';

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
    inicioCobro: fechaEn(-40),
    reanudadaDesde: null,
    ...cambios,
  };
}

function conjunto(): Conjunto {
  return {
    id: CONJUNTO_ID,
    nombre: 'Conjunto de pruebas E2E',
    nit: '900000000',
    direccion: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    telefono: null,
    emailAdministracion: null,
    etapa: 'EN_OPERACION',
    usarColorEnPortal: false,
    activo: true,
  };
}

function tarifa(cambios: Partial<Tarifa> = {}): Tarifa {
  return {
    id: '00000000-0000-4000-8000-000000000811',
    nombre: 'Tarifa general',
    vigenteDesde: fechaEn(-30),
    valorMinimoMensual: 100_000,
    descuentoPagoAnualPct: '10',
    diasPrueba: 30,
    diasGracia: 5,
    diasPago: 10,
    tramos: [{ viviendasDesde: 1, viviendasHasta: null, valorPorVivienda: 4_000 }],
    creadoEn: new Date().toISOString(),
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
      sinSuscripcion: [
        {
          id: CONJUNTO_ID,
          nombre: 'Conjunto sin cobro E2E',
          creadoEl: fechaEn(-40),
          graciaHasta: fechaEn(-10),
        },
      ],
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
    await expect(page.getByText(/Prueba terminada el/)).toBeVisible();
  });

  test('el alta de un conjunto elige la tarifa vigente y crea su suscripción', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    const futura = tarifa({
      id: '00000000-0000-4000-8000-000000000812',
      nombre: 'Tarifa siguiente',
      vigenteDesde: fechaEn(10),
      diasPrueba: 15,
    });
    e.en('GET', '/plataforma/conjuntos', () => [])
      .en('GET', '/plataforma/tarifas', () => [futura, tarifa()])
      .en('POST', '/plataforma/conjuntos', () => conjunto());
    await e.iniciar('/plataforma/conjuntos');
    await page.getByRole('button', { name: 'Nuevo conjunto' }).click();
    const dialogo = page.getByRole('dialog');
    await dialogo.getByLabel('Nombre').fill('Conjunto nuevo E2E');
    await dialogo.getByLabel('NIT').fill('900111222-3');
    await dialogo.getByLabel('Dirección').fill('Calle 10 # 20-30');
    await dialogo.getByLabel('Ciudad').fill('Bogotá');
    await expect(dialogo.getByText('Empieza en prueba por 30 días.')).toBeVisible();
    await dialogo.getByRole('combobox', { name: 'Periodicidad' }).click();
    await page.getByRole('option', { name: 'Anual' }).click();
    await dialogo.getByRole('button', { name: 'Crear' }).click();
    await expect(dialogo).toBeHidden();
    expect(e.enviadas('POST', '/plataforma/conjuntos')[0].cuerpo).toEqual({
      nombre: 'Conjunto nuevo E2E',
      nit: '900111222-3',
      direccion: 'Calle 10 # 20-30',
      ciudad: 'Bogotá',
      telefono: null,
      emailAdministracion: null,
      tarifaId: tarifa().id,
      periodicidad: 'ANUAL',
      fechaInicio: fechaEn(0),
    });
  });

  test('reactivar pide el motivo y explica las facturas pendientes', async ({ page }) => {
    const e = new Escenario(page, superAdmin());
    let actual = suscripcion({
      estado: 'CANCELADA',
      canceladaEn: new Date().toISOString(),
      motivoCancelacion: 'Fin del contrato',
    });
    let intentos = 0;
    const rutaConjunto = `/plataforma/conjuntos/${CONJUNTO_ID}`;
    const rutaReactivar = `/plataforma/suscripciones/${SUSCRIPCION_ID}/reactivacion`;
    e.en('GET', rutaConjunto, () => conjunto())
      .en('GET', `${rutaConjunto}/actas`, () => [])
      .en('GET', `${rutaConjunto}/organos`, () => [])
      .en('GET', `${rutaConjunto}/propietarios`, () => [])
      .en('GET', '/plataforma/suscripciones', () => [actual])
      .en('GET', `/plataforma/suscripciones/${SUSCRIPCION_ID}`, () => ({
        suscripcion: actual,
        condiciones: [],
        facturas: [factura()],
        viviendas: 120,
      }))
      .en('POST', rutaReactivar, () => {
        intentos += 1;
        if (intentos === 1) {
          return errorApi(
            409,
            'FACTURAS_PENDIENTES',
            'La suscripción tiene facturas vencidas con saldo: N.º 12 (saldo 432.000 pesos).',
          );
        }
        actual = suscripcion({
          estado: 'ACTIVA',
          reanudadaDesde: fechaEn(0),
          inicioCobro: fechaEn(0),
        });
        return actual;
      });
    await e.iniciar(rutaConjunto);
    await expect(page.getByText('Cancelada', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Reactivar' }).click();
    await page.getByRole('dialog').getByLabel('Motivo').fill('Volvió a contratar');
    await page.getByRole('dialog').getByRole('button', { name: 'Reactivar' }).click();
    await expect(page.locator('[data-facturas-pendientes]')).toContainText('N.º 12');
    expect(e.enviadas('POST', rutaReactivar)[0].cuerpo).toEqual({ motivo: 'Volvió a contratar' });

    await page.getByRole('button', { name: 'Reactivar' }).click();
    await page.getByRole('dialog').getByLabel('Motivo').fill('Pagó la factura');
    await page.getByRole('dialog').getByRole('button', { name: 'Reactivar' }).click();
    await expect(page.getByText('Suscripción reactivada.')).toBeVisible();
    await expect(page.getByText('Activa', { exact: true })).toBeVisible();
    await expect(page.locator('[data-facturas-pendientes]')).toHaveCount(0);
    await expect(page.getByText(/el cobro se reanudó/)).toBeVisible();
  });

  test('sin suscripción y con la prueba vencida la administración ve el aviso', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', '/suscripcion', () => ({
      estado: null,
      periodicidad: null,
      finPrueba: null,
      facturas: [],
      graciaHasta: fechaEn(-2),
      graciaPorVencer: false,
      graciaVencida: true,
    }));
    await e.iniciar('/suscripcion');
    await expect(page.getByText('Terminó la prueba de tuCasa:')).toBeVisible();
    await expect(
      page.getByText(/administración está en solo lectura hasta que se registre/).first(),
    ).toBeVisible();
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
    await expect(page.getByLabel('Monto')).toHaveValue('232.000');
  });
});
