import { expect, test } from '@playwright/test';
import type {
  AppConSecreto,
  AppDomicilios,
  AppEnConjunto,
  CodigoVinculacion,
  DomicilioEsperado,
  VinculacionDomicilios,
} from '../src/app/core/api/tipos';
import { Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

const APP_ID = '00000000-0000-4000-8000-000000000901';
const DOMICILIO_ID = '00000000-0000-4000-8000-000000000902';
const VINCULACION_ID = '00000000-0000-4000-8000-000000000903';

function domicilio(cambios: Partial<DomicilioEsperado> = {}): DomicilioEsperado {
  const ahora = Date.now();
  return {
    id: DOMICILIO_ID,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    origen: 'INTEGRACION',
    aplicacion: 'App E2E',
    comercio: 'Pizzería E2E',
    domiciliarioNombre: 'Daniel Domiciliario',
    domiciliarioDocumento: '1012345678',
    placa: 'ABC12D',
    llegadaEstimada: new Date(ahora + 10 * 60_000).toISOString(),
    desde: new Date(ahora).toISOString(),
    venceEn: new Date(ahora + 3_600_000).toISOString(),
    estado: 'ESPERADO',
    registroAccesoId: null,
    ...cambios,
  };
}

test('el guarda registra la entrada de un domicilio anunciado en 3 clics o menos', async ({
  page,
}) => {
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
  let esperados = [domicilio()];
  e.en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/domicilios/esperados', () => esperados)
    .en('POST', `/domicilios/esperados/${DOMICILIO_ID}/ingreso`, () => {
      esperados = [];
      return domicilio({ estado: 'INGRESO' });
    });
  await e.iniciar('/porteria');
  await expect(page.getByRole('heading', { name: 'Domicilios esperados (1)' })).toBeVisible();

  await page
    .getByRole('button', { name: 'Registrar ingreso de App E2E · Pizzería E2E para Torre 1 101' })
    .click();
  const dialogo = page.getByRole('dialog');
  await expect(dialogo.getByText('1012345678')).toBeVisible();
  const registrar = dialogo.getByRole('button', { name: 'Registrar ingreso' });
  await expect(registrar).toBeDisabled();
  await dialogo.getByLabel('La cédula física coincide con el documento anunciado').check();
  await registrar.click();

  await expect(page.getByText('Ingreso registrado.')).toBeVisible();
  await expect(page.getByRole('heading', { name: /Domicilios esperados/ })).toHaveCount(0);
  expect(e.enviadas('POST', `/domicilios/esperados/${DOMICILIO_ID}/ingreso`)[0].cuerpo).toEqual({
    documentoVerificado: true,
  });
  expect(
    await page.evaluate(() => (window as unknown as { clicsE2e: number }).clicsE2e),
  ).toBeLessThanOrEqual(3);
});

test('el guarda escribe los datos del domiciliario de un aviso del residente', async ({ page }) => {
  const e = new Escenario(page, perfil('Gloria Guarda', ['GUARD']));
  e.en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/domicilios/esperados', () => [
      domicilio({
        origen: 'MANUAL',
        aplicacion: null,
        comercio: 'Farmacia E2E',
        domiciliarioNombre: null,
        domiciliarioDocumento: null,
        placa: null,
        llegadaEstimada: null,
      }),
    ])
    .en('POST', `/domicilios/esperados/${DOMICILIO_ID}/ingreso`, () =>
      domicilio({ estado: 'INGRESO' }),
    );
  await e.iniciar('/porteria');
  await page.getByRole('button', { name: /Registrar ingreso de Farmacia E2E/ }).click();
  const dialogo = page.getByRole('dialog');
  await expect(dialogo.getByLabel('Nombre del domiciliario')).toBeFocused();
  await page.keyboard.type('Mario Mensajero');
  await dialogo.getByLabel('Documento').fill('1.023.456.789');
  await dialogo.getByLabel('Placa (opcional)').fill('xyz-98e');
  await dialogo.getByLabel('Verifiqué la cédula física').check();
  await dialogo.getByRole('button', { name: 'Registrar ingreso' }).click();
  await expect(page.getByText('Ingreso registrado.')).toBeVisible();
  expect(e.enviadas('POST', `/domicilios/esperados/${DOMICILIO_ID}/ingreso`)[0].cuerpo).toEqual({
    documentoVerificado: true,
    nombre: 'Mario Mensajero',
    documento: '1023456789',
    placa: 'XYZ98E',
  });
});

test('el residente avisa que espera un domicilio y vincula una app aceptada', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
  const apps: AppEnConjunto[] = [{ id: APP_ID, nombre: 'App E2E', aceptada: true }];
  let vinculaciones: VinculacionDomicilios[] = [];
  let esperados: DomicilioEsperado[] = [];
  const pendiente: VinculacionDomicilios = {
    id: VINCULACION_ID,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    appId: APP_ID,
    appNombre: 'App E2E',
    estado: 'PENDIENTE',
    codigoVenceEn: new Date(Date.now() + 15 * 60_000).toISOString(),
    vinculadaEn: null,
  };
  e.en('GET', '/domicilios/apps', () => apps)
    .en('GET', '/domicilios/vinculaciones', () => vinculaciones)
    .en('GET', '/domicilios/esperados', () => esperados)
    .en('POST', '/domicilios/esperados', () => {
      esperados = [domicilio({ origen: 'MANUAL', aplicacion: null, comercio: 'Farmacia E2E' })];
      return esperados[0];
    })
    .en('POST', '/domicilios/vinculaciones', (): CodigoVinculacion => {
      vinculaciones = [pendiente];
      return { vinculacion: pendiente, codigo: '482913' };
    });
  await e.iniciar('/domicilios');
  await expect(page.getByRole('heading', { name: 'Mis domicilios' })).toBeVisible();

  await page.getByLabel('Comercio (opcional)').fill('Farmacia E2E');
  await page.getByRole('button', { name: 'Avisar a portería' }).click();
  await expect(page.getByText('Portería ya sabe que esperas un domicilio.')).toBeVisible();
  const aviso = e.enviadas('POST', '/domicilios/esperados')[0].cuerpo as Record<string, unknown>;
  expect(aviso).toMatchObject({ unidadId: UNIDAD_ID, aplicacion: null, comercio: 'Farmacia E2E' });
  const horas =
    (Date.parse(aviso['hasta'] as string) - Date.parse(aviso['desde'] as string)) / 3_600_000;
  expect(horas).toBeGreaterThan(0);
  expect(horas).toBeLessThanOrEqual(12);
  await expect(page.getByText('Farmacia E2E')).toBeVisible();

  await page.getByRole('button', { name: 'Vincular App E2E' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Vincular App E2E' });
  const generar = dialogo.getByRole('button', { name: 'Generar código' });
  await expect(generar).toBeDisabled();
  await dialogo.getByRole('checkbox').check();
  await generar.click();
  await expect(dialogo.getByLabel('Código de vinculación')).toHaveText('482913');
  expect(e.enviadas('POST', '/domicilios/vinculaciones')[0].cuerpo).toEqual({
    unidadId: UNIDAD_ID,
    appId: APP_ID,
    consentimiento: true,
  });
  await dialogo.getByRole('button', { name: 'Listo' }).click();
  await expect(page.getByText(/Código pendiente/)).toBeVisible();
});

test('el SUPER_ADMIN registra una app y ve el secreto una sola vez', async ({ page }) => {
  const e = new Escenario(page, { ...perfil('Sofía Plataforma', []), superAdmin: true });
  let apps: AppDomicilios[] = [];
  const app: AppDomicilios = {
    id: APP_ID,
    nombre: 'App E2E',
    urlEventos: 'https://app.e2e.local/eventos',
    secretoPista: 'f00d',
    estado: 'ACTIVO',
    creadoEn: new Date().toISOString(),
  };
  e.en('GET', '/plataforma/domicilios/apps', () => apps)
    .en('GET', '/plataforma/domicilios/eventos', () => [])
    .en('POST', '/plataforma/domicilios/apps', (): AppConSecreto => {
      apps = [app];
      return { app, secreto: 'secreto-de-prueba-que-no-se-guarda' };
    });
  await e.iniciar('/plataforma/domicilios');
  await expect(page.getByRole('heading', { name: 'Apps de domicilios' })).toBeVisible();

  await page.getByRole('button', { name: 'Registrar app' }).click();
  const formulario = page.getByRole('dialog', { name: 'Registrar app de domicilios' });
  await formulario.getByLabel('Nombre').fill('App E2E');
  await formulario.getByLabel('URL de eventos').fill('http://inseguro.local');
  await formulario.getByRole('button', { name: 'Registrar' }).click();
  await expect(formulario.getByLabel('URL de eventos')).toHaveAttribute('aria-invalid', 'true');
  await formulario.getByLabel('URL de eventos').fill('https://app.e2e.local/eventos');
  await formulario.getByRole('button', { name: 'Registrar' }).click();

  const secreto = page.getByRole('dialog', { name: 'Secreto de App E2E' });
  await expect(secreto.getByLabel('Secreto de firma')).toHaveText(
    'secreto-de-prueba-que-no-se-guarda',
  );
  expect(e.enviadas('POST', '/plataforma/domicilios/apps')[0].cuerpo).toEqual({
    nombre: 'App E2E',
    urlEventos: 'https://app.e2e.local/eventos',
  });
  await secreto.getByRole('button', { name: 'Listo' }).click();
  await expect(page.getByText('Secreto …f00d')).toBeVisible();
  await expect(page.getByText('secreto-de-prueba-que-no-se-guarda')).toHaveCount(0);
});
