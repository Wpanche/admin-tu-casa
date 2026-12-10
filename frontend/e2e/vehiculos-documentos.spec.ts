import { expect, type Page, test } from '@playwright/test';
import type { DocumentoVehiculo, RequisitoVehiculo, Vehiculo } from '../src/app/core/api/tipos';
import { Escenario, fechaEn, membresia, perfil, UNIDAD_ID } from './soporte/escenario';

/** Vehículos con documentos por tipo: la administración define qué se pide, el residente sube y se aprueba. */

const VEHICULO_ID = '00000000-0000-4000-8000-000000000951';
const LICENCIA_ID = '00000000-0000-4000-8000-000000000952';
const SOAT_ID = '00000000-0000-4000-8000-000000000953';

function vehiculo(cambios: Partial<Vehiculo> = {}): Vehiculo {
  return {
    id: VEHICULO_ID,
    unidadId: UNIDAD_ID,
    placa: 'ABC123',
    tipo: 'CARRO',
    marcaColor: 'Mazda gris',
    estado: 'PENDIENTE',
    motivoRechazo: null,
    revisadoEn: null,
    solicitaParqueadero: false,
    ...cambios,
  };
}

function requisito(id: string, nombre: string, pideVencimiento: boolean): RequisitoVehiculo {
  return { id, tipoVehiculo: 'CARRO', nombre, descripcion: null, pideVencimiento };
}

function documento(
  id: string,
  requisitoId: string,
  nombre: string,
  venceEn: string | null,
): DocumentoVehiculo {
  return {
    id,
    requisitoId,
    venceEn,
    archivo: {
      id: `${id.slice(0, -3)}999`,
      nombre,
      tipoContenido: 'application/pdf',
      tamanoBytes: 1024,
      subidoEn: new Date().toISOString(),
    },
  };
}

const REQUISITOS = [
  requisito(LICENCIA_ID, 'Licencia de tránsito', false),
  requisito(SOAT_ID, 'SOAT', true),
];

const PDF = {
  name: 'soat.pdf',
  mimeType: 'application/pdf',
  buffer: Buffer.from('%PDF-1.4\n%%EOF\n'),
};

async function sinDesborde(page: Page): Promise<number> {
  return page.getByRole('dialog').evaluate((d) => d.scrollWidth - d.clientWidth);
}

test('la administración define los documentos que se piden por tipo de vehículo', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  let requisitos: RequisitoVehiculo[] = [];
  e.en('GET', '/vehiculos', () => [])
    .en('GET', '/unidades', () => [])
    .en('GET', '/mascotas/vencimientos', () => [])
    .en('GET', '/vehiculos/requisitos', () => requisitos)
    .en('POST', '/vehiculos/requisitos', () => {
      requisitos = [requisito(SOAT_ID, 'SOAT', true)];
      return requisitos[0];
    })
    .en('DELETE', `/vehiculos/requisitos/${SOAT_ID}`, () => {
      requisitos = [];
      return null;
    });
  await e.iniciar('/vehiculos-mascotas');

  await expect(
    page.getByText('Aún no pides documentos para ningún tipo de vehículo.'),
  ).toBeVisible();
  const formulario = page.getByRole('form', { name: 'Agregar documento requerido' });
  await formulario.getByLabel('Documento', { exact: true }).fill('SOAT');
  await formulario.getByLabel('Tiene fecha de vencimiento').check();
  await formulario.getByRole('button', { name: 'Agregar' }).click();

  await expect(page.getByText('Con vencimiento')).toBeVisible();
  expect(e.enviadas('POST', '/vehiculos/requisitos')[0].cuerpo).toEqual({
    tipoVehiculo: 'CARRO',
    nombre: 'SOAT',
    descripcion: null,
    pideVencimiento: true,
  });

  await page.getByRole('button', { name: 'Dejar de pedir SOAT' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Dejar de pedir' }).click();
  await expect(
    page.getByText('Aún no pides documentos para ningún tipo de vehículo.'),
  ).toBeVisible();
  expect(e.enviadas('DELETE', `/vehiculos/requisitos/${SOAT_ID}`)).toHaveLength(1);
});

test('quien vive en la unidad sube los documentos y el SOAT pide fecha de vencimiento', async ({
  page,
}) => {
  const residente = {
    ...perfil('Pedro Propietario', ['RESIDENT']),
    membresias: [{ ...membresia('RESIDENT'), resideEnUnidad: true }],
  };
  const e = new Escenario(page, residente);
  let documentos: DocumentoVehiculo[] = [
    documento('00000000-0000-4000-8000-000000000961', LICENCIA_ID, 'licencia.pdf', null),
  ];
  e.en('GET', `/unidades/${UNIDAD_ID}`, () => ({
    id: UNIDAD_ID,
    torreBloque: 'Torre 1',
    numero: '101',
    tipo: 'APARTAMENTO',
    coeficiente: '1.0000',
    activa: true,
  }))
    .en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [])
    .en('GET', '/vehiculos', () => [vehiculo()])
    .en('GET', '/mascotas', () => [])
    .en('GET', '/vehiculos/requisitos', () => REQUISITOS)
    .en('GET', `/vehiculos/${VEHICULO_ID}/documentos`, () => documentos)
    .en('POST', `/vehiculos/${VEHICULO_ID}/documentos`, () => {
      const nuevo = documento(
        '00000000-0000-4000-8000-000000000962',
        SOAT_ID,
        'soat.pdf',
        fechaEn(200),
      );
      documentos = [...documentos, nuevo];
      return nuevo;
    });
  await e.iniciar(`/unidades/${UNIDAD_ID}`);

  await page.getByRole('button', { name: 'Documentos' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Documentos de ABC123' });
  await expect(dialogo.getByText('Falta')).toHaveCount(1);
  await expect(dialogo.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);

  // Sin fecha no se sube el SOAT.
  const campoSoat = dialogo.getByLabel('Agregar archivo: SOAT');
  await campoSoat.setInputFiles(PDF);
  await expect(dialogo.getByRole('alert')).toContainText('Indica primero cuándo vence: SOAT.');
  expect(e.enviadas('POST', `/vehiculos/${VEHICULO_ID}/documentos`)).toHaveLength(0);

  await dialogo.getByLabel('Vence el').fill(fechaEn(200));
  await campoSoat.setInputFiles(PDF);
  await expect(dialogo.getByText('Falta')).toHaveCount(0);
  await expect(dialogo.getByText('Cargado')).toHaveCount(2);
  expect(e.enviadas('POST', `/vehiculos/${VEHICULO_ID}/documentos`)[0].cuerpo).toMatchObject({
    requisitoId: SOAT_ID,
    venceEn: fechaEn(200),
    archivo: 'soat.pdf',
  });
  expect(await sinDesborde(page), 'el diálogo cabe a lo ancho').toBeLessThanOrEqual(1);
});

test('la administración aprueba solo con los documentos completos y rechaza con motivo', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  let documentos: DocumentoVehiculo[] = [
    documento('00000000-0000-4000-8000-000000000961', LICENCIA_ID, 'licencia.pdf', null),
  ];
  let actual = vehiculo();
  e.en('GET', '/vehiculos', () => [actual])
    .en('GET', '/unidades', () => [])
    .en('GET', '/mascotas/vencimientos', () => [])
    .en('GET', '/vehiculos/requisitos', () => REQUISITOS)
    .en('GET', `/vehiculos/${VEHICULO_ID}/documentos`, () => documentos)
    .en('POST', `/vehiculos/${VEHICULO_ID}/rechazo`, () => {
      actual = vehiculo({
        estado: 'RECHAZADO',
        motivoRechazo: 'Falta el SOAT vigente',
        revisadoEn: new Date().toISOString(),
      });
      return actual;
    })
    .en('POST', `/vehiculos/${VEHICULO_ID}/aprobacion`, () => {
      actual = vehiculo({ estado: 'APROBADO', revisadoEn: new Date().toISOString() });
      return actual;
    });
  await e.iniciar('/vehiculos-mascotas');

  const fila = page.getByRole('row', { name: /ABC123/ });
  await expect(fila.getByText('Por revisar')).toBeVisible();
  await fila.getByRole('button', { name: 'Revisar' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Documentos de ABC123' });
  await expect(dialogo.getByRole('button', { name: 'Aprobar' })).toBeDisabled();

  await dialogo.getByRole('button', { name: 'Rechazar' }).click();
  const motivo = page.getByRole('dialog', { name: 'Rechazar ABC123' });
  await motivo.getByLabel('Motivo').fill('Falta el SOAT vigente');
  await motivo.getByRole('button', { name: 'Rechazar' }).click();
  await expect(dialogo.getByText('Motivo del rechazo: Falta el SOAT vigente')).toBeVisible();
  expect(e.enviadas('POST', `/vehiculos/${VEHICULO_ID}/rechazo`)[0].cuerpo).toEqual({
    motivo: 'Falta el SOAT vigente',
  });

  // Con Esc el listado también se entera del cambio.
  await page.keyboard.press('Escape');
  await expect(dialogo).toHaveCount(0);
  await expect(fila.getByText('Rechazado')).toBeVisible();

  // Filtro por estado.
  await page.getByRole('combobox', { name: 'Estado' }).click();
  await page.getByRole('option', { name: 'Por revisar' }).click();
  await expect(page.getByText('Sin vehículos.')).toBeVisible();
  await expect(page.getByRole('listbox')).toHaveCount(0);
  await page.getByRole('combobox', { name: 'Estado' }).click();
  await page.getByRole('option', { name: 'Rechazado' }).click();
  await expect(fila).toBeVisible();

  documentos = [
    ...documentos,
    documento('00000000-0000-4000-8000-000000000962', SOAT_ID, 'soat.pdf', fechaEn(200)),
  ];
  await fila.getByRole('button', { name: 'Documentos' }).click();
  await dialogo.getByRole('button', { name: 'Aprobar' }).click();
  await expect(dialogo.getByText('Aprobado', { exact: true })).toBeVisible();
  await dialogo.getByRole('button', { name: 'Cerrar' }).click();
  await expect(fila).toHaveCount(0);
  expect(e.enviadas('POST', `/vehiculos/${VEHICULO_ID}/aprobacion`)).toHaveLength(1);
});

test.describe('Alineación de vehículos y documentos', () => {
  for (const ancho of [1280, 375]) {
    test(`filtros, requisitos y diálogo a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/vehiculos', () => [vehiculo()])
        .en('GET', '/unidades', () => [])
        .en('GET', '/mascotas/vencimientos', () => [])
        .en('GET', '/vehiculos/requisitos', () => REQUISITOS)
        .en('GET', `/vehiculos/${VEHICULO_ID}/documentos`, () => []);
      await e.iniciar('/vehiculos-mascotas');
      await expect(page.getByText('Licencia de tránsito', { exact: true })).toBeVisible();

      // Los dos filtros arrancan a la misma altura y tienen la misma caja.
      const placa = await page
        .getByLabel('Buscar placa')
        .locator('xpath=ancestor::mat-form-field')
        .boundingBox();
      const estado = await page
        .getByRole('combobox', { name: 'Estado' })
        .locator('xpath=ancestor::mat-form-field')
        .boundingBox();
      if (ancho > 600) expect(Math.abs(placa!.y - estado!.y)).toBeLessThanOrEqual(1);
      else expect(Math.abs(placa!.x - estado!.x)).toBeLessThanOrEqual(1);
      expect(Math.abs(placa!.height - estado!.height)).toBeLessThanOrEqual(1);

      // Los tres campos del alta de requisito comparten la línea superior en escritorio.
      const formulario = page.getByRole('form', { name: 'Agregar documento requerido' });
      const cajas = await formulario
        .locator('mat-form-field')
        .evaluateAll((campos) =>
          campos.map((c) =>
            c.querySelector('.mat-mdc-text-field-wrapper')!.getBoundingClientRect(),
          ),
        );
      const izquierdas = new Set(cajas.map((c) => Math.round(c.left)));
      const arribas = new Set(cajas.map((c) => Math.round(c.top)));
      if (ancho > 600) expect(arribas.size, 'misma línea').toBe(1);
      else expect(izquierdas.size, 'misma columna').toBe(1);
      const desborde = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(desborde, 'la página no se desborda').toBeLessThanOrEqual(0);

      await page
        .getByRole('row', { name: /ABC123/ })
        .getByRole('button', { name: 'Revisar' })
        .click();
      await page
        .getByRole('dialog')
        .getByLabel('Agregar archivo: SOAT')
        .waitFor({ state: 'attached' });
      expect(await sinDesborde(page), 'el diálogo cabe a lo ancho').toBeLessThanOrEqual(1);
    });
  }
});
