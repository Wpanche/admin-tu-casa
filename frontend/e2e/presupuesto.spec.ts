import { expect, test } from '@playwright/test';
import type {
  Correspondencia,
  EjecucionPresupuestal,
  Presupuesto,
  ProyectoPresupuesto,
  SimulacionCuotas,
} from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, fechaEn, perfil } from './soporte/escenario';

const ANIO = new Date().getFullYear();
const VIGILANCIA = '00000000-0000-4000-8000-000000000801';
const ASEO = '00000000-0000-4000-8000-000000000802';
const MES = new Date().getMonth() + 1;
const CONCEPTO = 'cartera.concepto.00000000-0000-4000-8000-000000000803';

function proyecto(ingresos: ProyectoPresupuesto['ingresos'] = []): ProyectoPresupuesto {
  const totalGastos = 60_000_000;
  const totalIngresos = ingresos.reduce((suma, i) => suma + i.valor, 0);
  const aRepartir = totalGastos - totalIngresos;
  const cuotaMensual = Math.ceil(aRepartir / 12);
  return {
    gastos: [
      { categoriaId: ASEO, nombre: 'Aseo', valor: 12_000_000 },
      { categoriaId: VIGILANCIA, nombre: 'Vigilancia', valor: 48_000_000 },
    ],
    ingresos,
    totalGastos,
    totalIngresos,
    aRepartir,
    cuotaMensual,
    porcentajeFondo: '1.00',
    fondoMensual: Math.round(cuotaMensual / 100),
  };
}

function vista(cambios: Partial<Presupuesto> = {}): Presupuesto {
  return {
    anio: ANIO,
    borrador: proyecto(),
    borradorDifiere: true,
    versiones: [],
    cuotaVigente: 4_500_000,
    ...cambios,
  };
}

function ejecucion(version: number | null): EjecucionPresupuestal {
  const pagadoPorMes = Array.from({ length: 12 }, (_, i) => (i === MES - 1 ? 13_000_000 : 0));
  return {
    anio: ANIO,
    version,
    corte: MES,
    totalPresupuesto: 60_000_000,
    totalALaFecha: 5_000_000 * MES,
    totalEjecutado: 13_000_000,
    totalComprometido: 0,
    lineas: [
      {
        categoriaId: ASEO,
        nombre: 'Aseo',
        presupuestoAnual: 12_000_000,
        presupuestoALaFecha: 1_000_000 * MES,
        ejecutado: 13_000_000,
        comprometido: 0,
        enTramite: 0,
        disponible: -1_000_000,
        desviacion: 13_000_000 - 1_000_000 * MES,
        porcentaje: '108.33',
        estado: 'EXCEDIDO',
        pagadoPorMes,
      },
      {
        categoriaId: VIGILANCIA,
        nombre: 'Vigilancia',
        presupuestoAnual: 48_000_000,
        presupuestoALaFecha: 4_000_000 * MES,
        ejecutado: 0,
        comprometido: 0,
        enTramite: 0,
        disponible: 48_000_000,
        desviacion: -4_000_000 * MES,
        porcentaje: '0.00',
        estado: 'EN_RANGO',
        pagadoPorMes: Array.from({ length: 12 }, () => 0),
      },
    ],
    ingresos: Array.from({ length: MES }, (_, i) => ({
      mes: i + 1,
      presupuestado: 5_050_000,
      facturado: 5_100_000,
      recaudado: 4_900_000,
    })),
  };
}

const SIMULACION: SimulacionCuotas = {
  anio: ANIO,
  cuotaMensual: 5_000_000,
  fondoMensual: 50_000,
  sumaCoeficientes: '100.0000',
  cuotas: [
    {
      unidadId: UNIDAD_ID,
      unidad: 'Torre 1 101',
      coeficiente: '100.0000',
      ordinaria: 5_000_000,
      fondo: 50_000,
      total: 5_050_000,
      vigente: 4_545_000,
      diferencia: 505_000,
    },
  ],
};

test.describe('Presupuesto y ejecución presupuestal', () => {
  test('la administración ajusta otros ingresos y registra la aprobación de la asamblea', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let actual = vista();
    e.en('GET', `/presupuestos/${ANIO}`, () => actual)
      .en('GET', `/presupuestos/${ANIO}/ejecucion`, () => ejecucion(null))
      .en('GET', `/presupuestos/${ANIO}/cuotas`, () => SIMULACION)
      .en('PUT', `/presupuestos/${ANIO}/ingresos`, () => {
        actual = vista({
          borrador: proyecto([{ nombre: 'Parqueadero de visitantes', valor: 2_400_000 }]),
        });
        return actual;
      })
      .en('GET', '/configuracion', () => ({
        etapa: 'EN_OPERACION',
        sumaCoeficientes: '100.0000',
        coeficientesCompletos: true,
        solicitudOperacion: null,
        secciones: [
          {
            seccion: 'CARTERA',
            parametros: [
              {
                parametro: CONCEPTO,
                etiqueta: 'Administración',
                pendiente: false,
                valor: {
                  nombre: 'Administración',
                  tipo: 'ORDINARIA',
                  porCoeficiente: true,
                  valorBase: 4_500_000,
                  activo: true,
                },
              },
              {
                parametro: 'cartera.porcentaje_fondo_imprevistos',
                etiqueta: 'Fondo de imprevistos',
                pendiente: false,
                valor: '1.00',
              },
            ],
          },
        ],
      }))
      .en('POST', '/configuracion/cambios', () => ({}))
      .en('POST', `/presupuestos/${ANIO}/aprobaciones`, () => {
        actual = vista({
          borrador: actual.borrador,
          borradorDifiere: false,
          versiones: [
            {
              version: 1,
              fechaAsamblea: fechaEn(0),
              proyecto: actual.borrador as ProyectoPresupuesto,
              observaciones: null,
              aprobadoPor: 'Ana Administradora',
              aprobadoEn: new Date().toISOString(),
            },
          ],
        });
        return actual;
      });
    await e.iniciar('/presupuesto');

    // Sin aprobación, la ejecución se mide contra el borrador y lo dice.
    await expect(
      page.getByText(`La asamblea aún no ha aprobado el presupuesto ${ANIO}`),
    ).toBeVisible();
    const fila = page.getByRole('row', { name: /Aseo/ });
    await expect(fila.getByText('Excedido')).toBeVisible();
    await expect(
      fila.getByRole('cell', { name: /-\$\s?1\.000\.000|−\$\s?1\.000\.000/ }),
    ).toBeVisible();

    await page.getByRole('tab', { name: 'Borrador y aprobación' }).click();
    await expect(page.getByText('La cuota que se factura hoy es distinta')).toBeVisible();
    await page.getByRole('button', { name: 'Agregar ingreso' }).click();
    await page.getByLabel('Concepto').fill('Parqueadero de visitantes');
    await page.getByLabel('Valor del año').fill('2400000');
    await page.getByRole('button', { name: 'Guardar ingresos' }).click();
    await expect(page.getByText('Otros ingresos guardados.')).toBeVisible();
    expect(e.enviadas('PUT', `/presupuestos/${ANIO}/ingresos`)[0].cuerpo).toEqual({
      ingresos: [{ nombre: 'Parqueadero de visitantes', valor: 2_400_000 }],
    });

    await page.getByLabel('Acta de la asamblea (PDF)').setInputFiles({
      name: 'acta.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 acta'),
    });
    await page.getByRole('button', { name: 'Registrar aprobación' }).click();
    await expect(page.getByText('Versión 1 · asamblea del')).toBeVisible();
    const [aprobacion] = e.enviadas('POST', `/presupuestos/${ANIO}/aprobaciones`);
    expect(aprobacion.cuerpo).toMatchObject({ fechaAsamblea: fechaEn(0), acta: 'acta.pdf' });

    // Con el presupuesto aprobado, la administración envía la cuota nueva al consejo.
    await page.getByRole('button', { name: 'Aplicar a la cuota' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Aplicar la cuota del presupuesto' });
    await expect(dialogo.getByText('«Administración» pasa a $4.800.000 al mes')).toBeVisible();
    await expect(dialogo.getByLabel('Motivo del cambio')).toHaveValue(
      new RegExp(`^Presupuesto ${ANIO} aprobado por la asamblea del`),
    );
    await dialogo.getByRole('button', { name: 'Enviar al consejo' }).click();
    await expect(page.getByText('Solicitud enviada al consejo.')).toBeVisible();
    expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
      cambios: [{ parametro: CONCEPTO, valor: { valorBase: 4_800_000, porCoeficiente: true } }],
    });

    await page.getByRole('tab', { name: 'Cuotas por unidad' }).click();
    const unidad = page.getByRole('row', { name: /Torre 1 101/ });
    await expect(unidad.getByRole('cell', { name: '+$505.000' })).toBeVisible();
  });

  test('el asistente explica cómo se llena y lleva a cada paso', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    e.en('GET', `/presupuestos/${ANIO}`, () => vista())
      .en('GET', `/presupuestos/${ANIO}/ejecucion`, () => ejecucion(null))
      .en('GET', `/presupuestos/${ANIO}/cuotas`, () => SIMULACION);
    await e.iniciar('/presupuesto');

    await page.getByRole('button', { name: '¿Cómo se llena?' }).click();
    const dialogo = page.getByRole('dialog', { name: '¿Cómo se llena el presupuesto?' });
    // Con los gastos ya cargados, arranca en el primer paso pendiente: la aprobación.
    await expect(
      dialogo.getByRole('heading', { name: '4. Aprobación de la asamblea' }),
    ).toBeVisible();
    await expect(dialogo.getByText('Paso 5 de 7')).toBeVisible();
    await expect(dialogo.getByRole('button', { name: '1. Gastos del año · Hecho' })).toBeVisible();

    await dialogo.getByRole('button', { name: 'Anterior' }).click();
    await expect(dialogo.getByRole('heading', { name: '3. Revisa la cuota' })).toBeVisible();
    await dialogo.getByRole('button', { name: 'Ver cuotas por unidad' }).click();
    await expect(dialogo).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'Cuotas por unidad' })).toHaveAttribute(
      'aria-selected',
      'true',
    );

    await page.getByRole('button', { name: '¿Cómo se llena?' }).click();
    await dialogo.getByRole('button', { name: '1. Gastos del año · Hecho' }).click();
    await dialogo.getByRole('button', { name: 'Ir a Configuración › Egresos' }).click();
    await expect(page).toHaveURL(/\/admin\/configuracion\?seccion=egresos/);
  });

  test('el propietario ve la ejecución aprobada sin el borrador ni las cuotas', async ({
    page,
  }) => {
    const e = new Escenario(page, perfil('Pedro Propietario', ['RESIDENT']));
    e.en('GET', `/presupuestos/${ANIO}`, () =>
      vista({
        borrador: null,
        borradorDifiere: false,
        cuotaVigente: null,
        versiones: [
          {
            version: 2,
            fechaAsamblea: fechaEn(-30),
            proyecto: proyecto(),
            observaciones: null,
            aprobadoPor: 'Ana Administradora',
            aprobadoEn: new Date().toISOString(),
          },
        ],
      }),
    ).en('GET', `/presupuestos/${ANIO}/ejecucion`, () => ejecucion(2));
    await e.iniciar('/presupuesto');

    await expect(page.getByText(/reforma, versión 2/)).toBeVisible();
    await expect(page.getByRole('row', { name: /Vigilancia/ }).getByText('En rango')).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Borrador y aprobación' })).toHaveCount(0);
    expect(e.enviadas('GET', `/presupuestos/${ANIO}/cuotas`)).toHaveLength(0);
    await expect(page.getByRole('alert')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '¿Cómo se llena?' })).toHaveCount(0);
  });
});

test('el residente ve cuánto lleva su correspondencia en portería', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
  const recibida = new Date(Date.now() - 4 * 86_400_000 - 60_000).toISOString();
  const pendiente: Correspondencia = {
    id: '00000000-0000-4000-8000-000000000901',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    guardaNombre: 'Guarda de turno',
    tipo: 'PAQUETE',
    remitente: 'Tienda en línea',
    tieneFoto: false,
    estado: 'EN_PORTERIA',
    fechaRecepcion: recibida,
    fechaEntrega: null,
    recibidoPorNombre: null,
  };
  e.en('GET', '/correspondencia', () => [pendiente]);
  await e.iniciar('/correspondencia');
  await expect(page.getByText('En portería · hace 4 días')).toBeVisible();
  await expect(page.getByText(/cuando portería lo entrega/)).toBeVisible();
});
