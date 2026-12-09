import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';
import type { Celda, InscritoSorteo, Vehiculo } from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, errorApi, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';
import { configuracionConvivencia } from './soporte/datos';

/** Sorteo de parqueaderos por vehículo: cupos por tipo, inscripción y lista que arma el sistema. */

const VEHICULO_ID = '00000000-0000-4000-8000-000000004301';
const CELDA_CARRO = '00000000-0000-4000-8000-000000004311';
const CELDA_MOTO = '00000000-0000-4000-8000-000000004312';

function vehiculo(cambios: Partial<Vehiculo> = {}): Vehiculo {
  return {
    id: VEHICULO_ID,
    unidadId: UNIDAD_ID,
    placa: 'ABC123',
    tipo: 'CARRO',
    marcaColor: null,
    estado: 'APROBADO',
    motivoRechazo: null,
    revisadoEn: null,
    solicitaParqueadero: false,
    ...cambios,
  };
}

function celda(id: string, codigo: string, tipoVehiculo: Celda['tipoVehiculo']): Celda {
  return {
    id,
    codigo,
    zona: 'Sótano 1',
    tipoVehiculo,
    categoria: 'COMUNAL',
    unidadPrivadaId: null,
    unidadPrivadaEtiqueta: null,
    fueraDeServicio: false,
    motivoFueraServicio: null,
  };
}

function inscrito(
  indice: number,
  placa: string,
  tipo: InscritoSorteo['tipo'],
  motivo: InscritoSorteo['motivo'] = null,
  detalle: string | null = null,
): InscritoSorteo {
  return {
    vehiculoId: `00000000-0000-4000-8000-00000000440${indice}`,
    placa,
    tipo,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    motivo,
    detalle,
  };
}

const INSCRITOS: InscritoSorteo[] = [
  inscrito(1, 'ABC123', 'CARRO'),
  inscrito(2, 'XYZ987', 'CARRO', 'SALDO_VENCIDO'),
  inscrito(3, 'DEF456', 'CARRO', 'DOCUMENTOS_INCOMPLETOS', 'SOAT'),
  inscrito(4, 'MOT11A', 'MOTO', 'POR_REVISAR'),
];

function conSorteo(e: Escenario, inscritos: InscritoSorteo[]): Escenario {
  return e
    .en('GET', '/parqueaderos/sorteos', () => [])
    .en('GET', '/parqueaderos/sorteos/compromisos', () => [])
    .en('GET', '/parqueaderos/sorteos/inscritos', () => inscritos)
    .en('GET', '/parqueaderos/asignaciones', () => ({
      celdas: [celda(CELDA_CARRO, 'C-01', 'CARRO'), celda(CELDA_MOTO, 'M-01', 'MOTO')],
      asignaciones: [],
    }))
    .en('GET', '/parqueaderos/pagos-duplicados', () => []);
}

function conUnidad(e: Escenario, vehiculos: () => Vehiculo[]): Escenario {
  return e
    .en('GET', `/unidades/${UNIDAD_ID}`, () => ({
      id: UNIDAD_ID,
      torreBloque: 'Torre 1',
      numero: '101',
      tipo: 'APARTAMENTO',
      coeficiente: '1.0000',
      activa: true,
    }))
    .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [])
    .en('GET', '/vehiculos', vehiculos)
    .en('GET', '/mascotas', () => []);
}

/** Desborde horizontal de la página en px (0 si cabe). */
function desborde(page: Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
}

/** Diferencia máxima entre el centro vertical de cada pastilla y el del texto de su fila. */
async function pastillasDescentradas(page: Page, filas: string): Promise<number> {
  return page.locator(filas).evaluateAll((items) =>
    Math.max(
      0,
      ...items.map((li) => {
        const texto = li.firstElementChild!.getBoundingClientRect();
        const pastilla = li.querySelector('.tc-pastilla')!.getBoundingClientRect();
        // Si la pastilla bajó a otra línea (celular), no se compara con el texto.
        if (pastilla.top >= texto.bottom) return 0;
        return Math.abs(texto.top + texto.height / 2 - (pastilla.top + pastilla.height / 2));
      }),
    ),
  );
}

async function abrirSorteo(page: Page, e: Escenario): Promise<void> {
  await e.iniciar('/admin/parqueaderos?pestana=sorteo');
  await page.getByRole('heading', { name: 'Nuevo sorteo' }).waitFor();
}

test('la administración ve quién entra al sorteo y por qué quedan fuera los demás', async ({
  page,
}) => {
  await abrirSorteo(page, conSorteo(new Escenario(page, perfil('Admin', ['ADMIN'])), INSCRITOS));
  const inscritos = page.locator('.tc-inscritos > li');
  await expect(inscritos).toHaveCount(4);
  await expect(page.getByText('Vehículos inscritos (1 entran de 4)')).toBeVisible();
  const publicar = page.getByRole('button', { name: 'Publicar compromiso' });
  await expect(publicar).toBeDisabled();

  await page.getByRole('checkbox', { name: /M-01/ }).check();
  await expect(inscritos).toHaveCount(1);
  await expect(inscritos.first()).toContainText('MOT11A');
  await expect(inscritos.first()).toContainText('Documentos por revisar');
  await expect(publicar).toBeDisabled();

  await page.getByRole('checkbox', { name: /M-01/ }).uncheck();
  await page.getByRole('checkbox', { name: /C-01/ }).check();
  await expect(inscritos).toHaveCount(3);
  await expect(inscritos.filter({ hasText: 'ABC123' })).toContainText('Entra');
  await expect(inscritos.filter({ hasText: 'XYZ987' })).toContainText(
    'La unidad tiene saldo vencido',
  );
  await expect(inscritos.filter({ hasText: 'DEF456' })).toContainText(
    'Documentos incompletos o vencidos: SOAT',
  );
  await expect(page.getByRole('checkbox', { name: /ABC123/ })).toHaveCount(0);
});

test('el compromiso se publica solo con las celdas: los vehículos los pone el sistema', async ({
  page,
}) => {
  const e = conSorteo(new Escenario(page, perfil('Admin', ['ADMIN'])), INSCRITOS).en(
    'POST',
    '/parqueaderos/sorteos/compromisos',
    () => errorApi(422, 'SIN_PARTICIPANTES', 'No hay vehículos que cumplan las reglas'),
  );
  await abrirSorteo(page, e);
  await page.getByRole('checkbox', { name: /C-01/ }).check();
  await page.getByLabel('Vigente hasta').fill('2099-12-31');
  await page.getByRole('button', { name: 'Publicar compromiso' }).click();
  await expect(page.getByText('No hay vehículos que cumplan las reglas')).toBeVisible();
  expect(e.enviadas('POST', '/parqueaderos/sorteos/compromisos')[0].cuerpo).toEqual({
    celdaIds: [CELDA_CARRO],
    vigenciaHasta: '2099-12-31',
  });
});

test('quien vive en la unidad inscribe el vehículo y ve el error de cupo', async ({ page }) => {
  let actual = vehiculo();
  let intentos = 0;
  const residente = perfil('Pedro Propietario', ['RESIDENT']);
  const e = conUnidad(new Escenario(page, residente), () => [actual]).en(
    'PUT',
    `/vehiculos/${VEHICULO_ID}/solicitud-parqueadero`,
    (peticion) => {
      const { solicita } = peticion.postDataJSON() as { solicita: boolean };
      if (solicita && intentos++ > 0) {
        return errorApi(422, 'CUPO_SORTEO', 'Cada unidad inscribe hasta 1 carro al sorteo');
      }
      actual = vehiculo({ solicitaParqueadero: solicita });
      return actual;
    },
  );
  await e.iniciar(`/unidades/${UNIDAD_ID}`);
  const interruptor = page.getByRole('switch', {
    name: 'Inscribir ABC123 en el sorteo de parqueaderos',
  });
  await expect(interruptor).not.toBeChecked();
  await interruptor.click();
  await expect(page.getByText('ABC123 quedó inscrito en el sorteo.')).toBeVisible();
  await expect(interruptor).toBeChecked();
  expect(e.enviadas('PUT', `/vehiculos/${VEHICULO_ID}/solicitud-parqueadero`)[0].cuerpo).toEqual({
    solicita: true,
  });

  await interruptor.click();
  await expect(page.getByText('ABC123 salió del sorteo.')).toBeVisible();
  await expect(interruptor).not.toBeChecked();
  await interruptor.click();
  await expect(page.getByText('Cada unidad inscribe hasta 1 carro al sorteo')).toBeVisible();
  await expect(interruptor).not.toBeChecked();
});

test('la administración y el consejo fijan los cupos y la regla de morosos', async ({ page }) => {
  const base = configuracionConvivencia();
  const parametro = (nombre: string, etiqueta: string, valor: unknown) => ({
    parametro: `parqueaderos.${nombre}`,
    etiqueta,
    valor,
    pendiente: false,
  });
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', () => ({
    ...base,
    secciones: [
      ...base.secciones,
      {
        seccion: 'PARQUEADEROS' as const,
        parametros: [
          parametro('modalidad', 'Modalidad de parqueaderos', 'COMUNAL'),
          parametro('cupo_sorteo_carro', 'Carros por unidad en el sorteo', 1),
          parametro('cupo_sorteo_moto', 'Motos por unidad en el sorteo', 1),
          parametro('cupo_sorteo_bicicleta', 'Bicicletas por unidad en el sorteo', 1),
          parametro(
            'excluir_morosos_sorteo',
            'Las unidades con saldo vencido no entran al sorteo',
            false,
          ),
        ],
      },
    ],
  }))
    .en('GET', '/unidades', () => [])
    .en('POST', '/configuracion/cambios', () => ({
      id: '00000000-0000-4000-8000-000000004391',
      tipo: 'APROBACION',
      estado: 'PENDIENTE',
      motivo: 'Acta del consejo',
      propuestaPorId: '00000000-0000-4000-8000-000000000301',
      propuestaPorNombre: 'Admin',
      creadaEn: new Date().toISOString(),
      expiraEn: null,
      resueltaEn: null,
      aplicadaEn: null,
      motivoResolucion: null,
      cambios: [],
      aprobadores: [],
    }));
  await e.iniciar('/admin/configuracion');
  await abrirSeccion(page, 'Parqueaderos');
  await page.getByLabel('Motos por unidad en el sorteo').fill('3');
  await page.getByLabel('Bicicletas por unidad en el sorteo').fill('0');
  await page
    .getByRole('checkbox', { name: 'Las unidades con saldo vencido no entran al sorteo' })
    .check();
  // Los tres cupos comparten línea en escritorio y columna en el celular.
  const cajas = await page
    .locator('.tc-cupos-sorteo .mat-mdc-text-field-wrapper')
    .evaluateAll((c) => c.map((x) => x.getBoundingClientRect()));
  expect(cajas).toHaveLength(3);
  expect(new Set(cajas.map((c) => Math.round(c.top))).size, 'misma línea').toBe(1);
  expect(new Set(cajas.map((c) => Math.round(c.height))).size, 'misma altura').toBe(1);
  await page
    .getByRole('button', { name: /Enviar al consejo|Guardar cambios/ })
    .last()
    .click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Motivo del cambio').fill('Acta del consejo');
  await dialogo.getByRole('button', { name: /Enviar|Guardar/ }).click();
  await expect.poll(() => e.enviadas('POST', '/configuracion/cambios').length).toBe(1);
  const { cambios } = e.enviadas('POST', '/configuracion/cambios')[0].cuerpo as {
    cambios: { parametro: string; valor: unknown }[];
  };
  expect(cambios).toEqual(
    expect.arrayContaining([
      { parametro: 'parqueaderos.cupo_sorteo_moto', valor: 3 },
      { parametro: 'parqueaderos.cupo_sorteo_bicicleta', valor: 0 },
      { parametro: 'parqueaderos.excluir_morosos_sorteo', valor: true },
    ]),
  );
  expect(cambios).toHaveLength(3);
});

test.describe('Alineación del sorteo por vehículo', () => {
  for (const ancho of [1280, 375]) {
    test(`inscritos del sorteo e inscripción del residente a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      await abrirSorteo(
        page,
        conSorteo(new Escenario(page, perfil('Admin', ['ADMIN'])), INSCRITOS),
      );
      await page.getByRole('checkbox', { name: /C-01/ }).check();
      await expect(page.locator('.tc-inscritos > li')).toHaveCount(3);
      expect(
        await pastillasDescentradas(page, '.tc-inscritos > li'),
        'pastillas',
      ).toBeLessThanOrEqual(2);
      expect(await desborde(page), 'la página no se desborda').toBeLessThanOrEqual(0);
      // Las dos listas (celdas e inscritos) arrancan a la misma altura en escritorio.
      const listas = await page
        .locator('form fieldset')
        .evaluateAll((f) => f.map((x) => x.getBoundingClientRect()));
      if (ancho > 800) expect(Math.abs(listas[0].top - listas[1].top)).toBeLessThanOrEqual(1);
      else expect(Math.abs(listas[0].left - listas[1].left)).toBeLessThanOrEqual(1);
      await page.unrouteAll({ behavior: 'ignoreErrors' });

      await conUnidad(new Escenario(page, perfil('Pedro Propietario', ['RESIDENT'])), () => [
        vehiculo({ solicitaParqueadero: true }),
      ]).iniciar(`/unidades/${UNIDAD_ID}`);
      const interruptor = page.getByRole('switch', { name: /Inscribir ABC123/ });
      await interruptor.waitFor();
      const fila = page.locator('tr', { has: interruptor });
      const [placa, toggle] = await Promise.all([
        fila.locator('strong').boundingBox(),
        fila.locator('mat-slide-toggle').boundingBox(),
      ]);
      if (toggle!.y < placa!.y + placa!.height) {
        expect(
          Math.abs(placa!.y + placa!.height / 2 - (toggle!.y + toggle!.height / 2)),
          'el interruptor centrado con la placa',
        ).toBeLessThanOrEqual(2);
      }
      expect(await desborde(page), 'la página no se desborda').toBeLessThanOrEqual(0);
    });
  }
});
