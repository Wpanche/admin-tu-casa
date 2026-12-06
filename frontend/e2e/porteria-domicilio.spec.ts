import { expect, test } from '@playwright/test';
import type {
  Acceso,
  FichaUnidad,
  ResultadoBusqueda,
  UnidadPorteria,
} from '../src/app/core/api/tipos';
import { Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

/** Criterio 4: el guarda registra la llegada de un domicilio en 3 clics o menos. */
const UNIDAD: UnidadPorteria = {
  id: UNIDAD_ID,
  torreBloque: 'Torre 1',
  numero: '101',
  tipo: 'APARTAMENTO',
};

const FICHA: FichaUnidad = {
  unidad: UNIDAD,
  residentes: [{ nombre: 'Ana Residente', tipo: 'PROPIETARIO' }],
  vehiculos: [],
  visitas: [],
  correspondencia: [],
  trasteos: [],
};

function acceso(nombre: string): Acceso {
  return {
    id: '00000000-0000-4000-8000-000000000801',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    guardaNombre: 'Gloria Guarda',
    autorizacionId: null,
    tipo: 'DOMICILIO',
    nombrePersona: nombre,
    documento: null,
    placa: null,
    metodoValidacion: 'BUSQUEDA_UNIDAD',
    documentoVerificado: false,
    observaciones: null,
    horaEntrada: new Date().toISOString(),
    horaSalida: null,
  };
}

test('el guarda registra un domicilio en 3 clics o menos desde portería', async ({ page }) => {
  // Cuenta los clics reales (del ratón o de la pantalla táctil) desde que carga la app.
  await page.addInitScript(() => {
    const ventana = window as unknown as { clicsE2e: number };
    ventana.clicsE2e = 0;
    document.addEventListener(
      'click',
      (evento) => {
        if (evento.isTrusted) ventana.clicsE2e++;
      },
      true,
    );
  });
  const e = new Escenario(page, perfil('Gloria Guarda', ['GUARD']));
  const resultados: ResultadoBusqueda[] = [{ unidad: UNIDAD, placas: [] }];
  e.en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/porteria/buscar', () => resultados)
    .en('GET', `/porteria/unidades/${UNIDAD_ID}`, () => FICHA)
    .en('POST', '/porteria/accesos', () => acceso('Rappi Juan'));
  await e.iniciar('/porteria');
  await expect(page.getByRole('heading', { name: 'Portería' })).toBeVisible();
  const clics = (): Promise<number> =>
    page.evaluate(() => (window as unknown as { clicsE2e: number }).clicsE2e);
  expect(await clics()).toBe(0);

  // Teclear la unidad no cuenta: el campo de búsqueda ya tiene el foco al abrir portería.
  await expect(page.getByLabel('Torre y apartamento, o placa')).toBeFocused();
  await page.keyboard.type('101');
  await page.getByRole('button', { name: /Torre 1 101/ }).click();
  await page.getByRole('button', { name: 'Domicilio o proveedor' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Ingreso a Torre 1 101' });
  await expect(dialogo.getByRole('radio', { name: 'Domicilio' })).toBeChecked();
  // El nombre recibe el foco al abrir el diálogo: se escribe sin tocar el campo.
  await expect(dialogo.getByLabel('Nombre')).toBeFocused();
  await page.keyboard.type('Rappi Juan');
  // Se espera la respuesta: la llamada queda registrada en el escenario antes de responder.
  const envio = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/porteria/accesos'),
  );
  await dialogo.getByRole('button', { name: 'Registrar ingreso' }).click();
  await envio;

  expect(await clics()).toBeLessThanOrEqual(3);
  expect(e.enviadas('POST', '/porteria/accesos')[0].cuerpo).toEqual({
    unidadId: UNIDAD_ID,
    tipo: 'DOMICILIO',
    nombrePersona: 'Rappi Juan',
    documento: null,
    placa: null,
    documentoVerificado: false,
    observaciones: null,
  });
  await expect(page.getByText('Ingreso registrado.')).toBeVisible();
});
