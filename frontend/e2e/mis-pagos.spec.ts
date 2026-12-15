import { expect, test } from '@playwright/test';
import type {
  Cobro,
  EstadoCuentaCartera,
  MediosPagoCuota,
  PagoCuota,
} from '../src/app/core/api/tipos';
import { reserva } from './soporte/datos';
import { Escenario, UNIDAD_ID, errorApi, fechaEn, perfil } from './soporte/escenario';

const ESTADO_CUENTA: EstadoCuentaCartera = {
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  referenciaPago: 'T1-101',
  saldoPendiente: 320000,
  saldoVencido: 0,
  saldoAFavor: 0,
  diaEmision: 1,
  diaLimitePago: 10,
  cuentas: [
    {
      id: '00000000-0000-4000-8000-000000000c01',
      unidadId: UNIDAD_ID,
      unidadEtiqueta: 'Torre 1 101',
      periodo: '2026-12',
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
    },
  ],
};

const MEDIOS: MediosPagoCuota = {
  canales: ['COMPROBANTE'],
  llave: null,
  titular: null,
  banco: null,
};

function pagoCuota(cambios: Partial<PagoCuota> = {}): PagoCuota {
  return {
    id: '00000000-0000-4000-8000-000000000c11',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    cuentaCobroId: null,
    registradoPorNombre: 'Ana Residente',
    monto: 300000,
    canal: 'COMPROBANTE',
    metodo: 'TRANSFERENCIA',
    referencia: 'TRF-1',
    tieneComprobante: true,
    estado: 'APROBADO',
    movimientoBancarioId: null,
    observacionAdmin: null,
    fechaPago: fechaEn(-30),
    resueltoEn: new Date().toISOString(),
    recibo: 'RC-0001',
    saldoAFavor: 0,
    creadoEn: new Date().toISOString(),
    anuladoEn: null,
    anuladoPorNombre: null,
    motivoAnulacion: null,
    devolucionFecha: null,
    tieneSoporteAnulacion: false,
    ...cambios,
  };
}

function cobro(cambios: Partial<Cobro> = {}): Cobro {
  const ahora = new Date().toISOString();
  return {
    id: '00000000-0000-4000-8000-000000000c21',
    consecutivo: '2026-000042',
    ocupacionId: '00000000-0000-4000-8000-000000000c22',
    parqueaderoCodigo: 'V-02',
    unidadVisitadaId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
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
    tokenComprobante: '00000000-0000-4000-8000-000000000c23',
    enSalida: false,
    ...cambios,
  };
}

test.describe('Mis pagos', () => {
  test('el residente ve lo pendiente, lo que está en verificación y lo pagado, y paga un alquiler', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    const aprobada = reserva({
      fecha: fechaEn(4),
      estado: 'APROBADA',
      valor: 150000,
      pagoDevueltoMotivo: 'No llegó la transferencia',
    });
    const alquileres = [
      aprobada,
      reserva({
        id: '00000000-0000-4000-8000-000000000c31',
        fecha: fechaEn(-20),
        estado: 'CONFIRMADA',
        valor: 80000,
        pagadaEn: new Date(Date.now() - 25 * 86_400_000).toISOString(),
      }),
    ];
    e.en('GET', `/cartera/unidades/${UNIDAD_ID}/estado-cuenta`, () => ESTADO_CUENTA)
      .en('GET', '/cartera/medios-pago', () => MEDIOS)
      .en('GET', '/cartera/pagos', () => [
        pagoCuota(),
        pagoCuota({
          id: '00000000-0000-4000-8000-000000000c12',
          monto: 20000,
          estado: 'EN_REVISION',
          recibo: null,
          fechaPago: fechaEn(-1),
        }),
      ])
      .en('GET', '/reservas/alquileres', () => alquileres)
      .en('GET', '/parqueaderos/mio/cobros', () => [
        cobro({ id: '00000000-0000-4000-8000-000000000c24', estado: 'PENDIENTE', placa: 'EEE555' }),
        cobro(),
      ])
      .en('GET', '/reservas/pago/llave', () => ({
        llave: '@conjuntoprueba',
        tipo: 'ALFANUMERICA',
        banco: 'Banco de pruebas',
        titular: 'Conjunto de pruebas E2E',
        nitTitular: null,
      }))
      .en('POST', `/reservas/${aprobada.id}/pago`, () => {
        alquileres[0] = { ...aprobada, pagoReportadoEn: new Date().toISOString() };
        return alquileres[0];
      });
    await e.iniciar('/mis-pagos');

    await expect(page.getByRole('heading', { name: 'Mis pagos', level: 1 })).toBeVisible();
    // Por pagar: administración + alquiler aprobado + parqueadero del visitante.
    const resumen = page.getByRole('definition').first();
    await expect(resumen).toHaveText('$476.000');
    // La fecha de pago: la de la cuenta pendiente y la regla del conjunto.
    const diaPago = page.getByRole('region', { name: 'Fecha de pago de la administración' });
    await expect(diaPago).toContainText(/Paga hasta el \d+ de \p{L}+ de \d{4}/u);
    await expect(diaPago).toContainText(
      'La cuota se paga hasta el día 10 de cada mes. La cuenta de cobro llega el día 1.',
    );
    const porPagar = page.getByRole('region', { name: 'Por pagar' });
    await expect(porPagar.getByText('Administración · Torre 1 101')).toBeVisible();
    await expect(
      porPagar.getByText(
        'Tienes un pago en revisión: espera la respuesta antes de pagar otra vez.',
      ),
    ).toBeVisible();
    await expect(porPagar.getByText('Parqueadero · visitante EEE555')).toBeVisible();
    await expect(porPagar.getByText('Pago no verificado: No llegó la transferencia')).toBeVisible();

    const verificacion = page.getByRole('region', { name: 'En verificación' });
    await expect(verificacion.getByText('Pago de administración · Torre 1 101')).toBeVisible();

    const historial = page.getByRole('region', { name: 'Historial del último año' });
    await expect(historial.getByText('Alquiler · Salón social')).toBeVisible();
    await expect(historial.getByText('Parqueadero · visitante DDD444')).toBeVisible();
    await historial.getByRole('radio', { name: 'Parqueadero de visitantes' }).click();
    await expect(historial.getByText('Alquiler · Salón social')).toHaveCount(0);
    await expect(historial.getByText('Parqueadero · visitante DDD444')).toBeVisible();

    // Paga el alquiler desde aquí: pasa a verificación.
    await porPagar
      .getByRole('listitem')
      .filter({ hasText: 'Alquiler · Salón social' })
      .getByRole('button', { name: 'Pagar' })
      .click();
    const dialogo = page.getByRole('dialog', { name: 'Pagar la reserva' });
    await expect(dialogo.getByText('@conjuntoprueba')).toBeVisible();
    await dialogo.getByLabel('Comprobante del pago').setInputFiles({
      name: 'pago.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4\n%%EOF\n'),
    });
    await dialogo.getByRole('button', { name: 'Enviar comprobante' }).click();
    await expect(dialogo).toBeHidden();
    await expect(verificacion.getByText('Alquiler · Salón social')).toBeVisible();
    await expect(resumen).toHaveText('$326.000');
  });

  test('el residente paga la administración por llave Bre-B siguiendo los pasos', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', `/cartera/unidades/${UNIDAD_ID}/estado-cuenta`, () => ESTADO_CUENTA)
      .en('GET', '/cartera/medios-pago', () => ({
        canales: ['LLAVE_BRE_B', 'COMPROBANTE'],
        llave: '@conjuntoprueba',
        titular: 'Conjunto de pruebas',
        banco: 'Banco de pruebas',
      }))
      .en('GET', '/cartera/pagos', () => [])
      .en('GET', '/reservas/alquileres', () => [])
      .en('GET', '/parqueaderos/mio/cobros', () => [])
      // El primer envío parece repetido; al confirmarlo se registra.
      .en('POST', '/cartera/pagos/llave', () =>
        e.enviadas('POST', '/cartera/pagos/llave').length === 1
          ? errorApi(
              409,
              'PAGO_POSIBLEMENTE_DUPLICADO',
              'Ya hay un pago en revisión de Torre 1 101 por $320.000 con la referencia M123.',
            )
          : pagoCuota({ estado: 'EN_REVISION' }),
      );
    await e.iniciar('/mis-pagos');

    await page
      .getByRole('region', { name: 'Por pagar' })
      .getByRole('button', { name: 'Pagar' })
      .click();
    const dialogo = page.getByRole('dialog', { name: 'Pagar la administración' });
    await expect(dialogo.getByText('$320.000').first()).toBeVisible();
    await dialogo.getByRole('button', { name: /Transferir desde la app de mi banco/ }).click();

    // Pasos numerados, cada dato con su botón para copiar.
    const pasos = dialogo.getByRole('list', { name: 'Pasos para transferir' });
    await expect(pasos.getByRole('listitem')).toHaveCount(5);
    await expect(pasos.getByText('@conjuntoprueba')).toBeVisible();
    await expect(pasos.getByText('T1-101')).toBeVisible();
    await expect(
      dialogo.getByRole('button', { name: 'Copiar la llave @conjuntoprueba' }),
    ).toBeVisible();

    // Avisar que pagó: el valor y la fecha ya vienen llenos.
    await dialogo.getByRole('button', { name: 'Ya hice la transferencia' }).click();
    await expect(dialogo.getByText(/Pagaste \$320\.000 hoy, \d+ de/)).toBeVisible();
    // Si pagó otro valor, el campo muestra los miles con punto mientras escribe.
    await dialogo.getByRole('button', { name: 'Pagué otro valor u otro día' }).click();
    const valor = dialogo.getByLabel('Valor que pagaste');
    await expect(valor).toHaveValue('320.000');
    await valor.fill('1500000');
    await expect(valor).toHaveValue('1.500.000');
    await valor.fill('320000');
    // En Bre-B el número de la transacción es obligatorio (máximo 60 caracteres, como el API).
    const avisar = dialogo.getByRole('button', { name: 'Avisar que ya pagué' });
    await expect(avisar).toBeDisabled();
    const referencia = dialogo.getByRole('textbox', { name: 'Número de la transacción' });
    await expect(referencia).toHaveAttribute('maxlength', '60');
    await referencia.fill('M123');
    await avisar.click();
    // Parece repetido: se confirma que es otro pago y se reenvía.
    const confirmacion = page.getByRole('dialog', { name: '¿Es un pago diferente?' });
    await expect(confirmacion).toContainText('con la referencia M123');
    await confirmacion.getByRole('button', { name: 'Sí, registrarlo' }).click();
    await expect(dialogo).toBeHidden();
    await expect(
      page.getByText('Pago registrado. La administración lo revisa y te envía el recibo.'),
    ).toBeVisible();
    const envios = e.enviadas('POST', '/cartera/pagos/llave');
    expect(envios).toHaveLength(2);
    expect(envios[0].cuerpo).toMatchObject({ referencia: 'M123', monto: '320000' });
    expect(envios[0].cuerpo).not.toHaveProperty('confirmarDuplicado');
    expect(envios[1].cuerpo).toMatchObject({ referencia: 'M123', confirmarDuplicado: 'true' });
  });

  test('sin pendientes muestra que está al día', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    e.en('GET', `/cartera/unidades/${UNIDAD_ID}/estado-cuenta`, () => ({
      ...ESTADO_CUENTA,
      saldoPendiente: 0,
      cuentas: [],
    }))
      .en('GET', '/cartera/medios-pago', () => MEDIOS)
      .en('GET', '/cartera/pagos', () => [])
      .en('GET', '/reservas/alquileres', () => [])
      .en('GET', '/parqueaderos/mio/cobros', () => []);
    await e.iniciar('/mis-pagos');
    await expect(page.getByText('Estás al día: no tienes pagos pendientes.')).toBeVisible();
    // Aunque esté al día, sabe hasta cuándo pagar la próxima cuota.
    await expect(
      page.getByRole('region', { name: 'Fecha de pago de la administración' }),
    ).toContainText('La cuota se paga hasta el día 10 de cada mes.');
    await expect(page.getByText('No hay pagos registrados en este periodo.')).toBeVisible();
  });
});
