import { expect, type Page, test } from '@playwright/test';
import type {
  Acceso,
  FichaUnidad,
  ResultadoBusqueda,
  UnidadPorteria,
  VisitaPorteria,
} from '../src/app/core/api/tipos';
import { errorApi, Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

/**
 * Portería: unidades cuyos residentes no usan tuCasa (registro por protocolo con constancia de
 * quién autorizó) y ventana para registrar el ingreso tras la aprobación del residente.
 */
const UNIDAD: UnidadPorteria = {
  id: UNIDAD_ID,
  torreBloque: 'Torre 1',
  numero: '101',
  tipo: 'APARTAMENTO',
};
const VISITA_ID = '00000000-0000-4000-8000-000000000911';

function ficha(visitas: VisitaPorteria[], residentes: FichaUnidad['residentes']): FichaUnidad {
  return { unidad: UNIDAD, residentes, vehiculos: [], visitas, correspondencia: [], trasteos: [] };
}

function escenario(e: Escenario, datos: FichaUnidad): Escenario {
  const resultados: ResultadoBusqueda[] = [{ unidad: UNIDAD, placas: [] }];
  return e
    .en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/porteria/buscar', () => resultados)
    .en('GET', `/porteria/unidades/${UNIDAD_ID}`, () => datos);
}

async function abrirFicha(e: Escenario, page: Page): Promise<void> {
  await e.iniciar('/porteria');
  await page.getByLabel('Torre y apartamento, o placa').fill('101');
  await page.getByRole('button', { name: /Torre 1 101/ }).click();
}

test('unidad sin residentes en la app: se registra el ingreso con quién autorizó', async ({
  page,
}) => {
  const e = escenario(new Escenario(page, perfil('Gloria Guarda', ['GUARD'])), ficha([], []));
  const acceso: Acceso = {
    id: '00000000-0000-4000-8000-000000000812',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    guardaNombre: 'Gloria Guarda',
    autorizacionId: null,
    tipo: 'VISITANTE',
    nombrePersona: 'Pedro Pérez',
    documento: '80111222',
    placa: null,
    metodoValidacion: 'PROTOCOLO_CONJUNTO',
    documentoVerificado: true,
    observaciones: 'Autorizó por citófono: Marta Gómez',
    horaEntrada: new Date().toISOString(),
    horaSalida: null,
  };
  e.en('POST', '/porteria/visitas', () =>
    errorApi(
      409,
      'UNIDAD_SIN_RESIDENTES',
      'Nadie que viva en la unidad usa tuCasa; sigue el protocolo del conjunto',
    ),
  ).en('POST', '/porteria/accesos', () => acceso);
  await abrirFicha(e, page);
  await page.getByRole('button', { name: 'Visitante sin autorización' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Nombre').fill('Pedro Pérez');
  await dialogo.getByLabel('Documento de identidad').fill('80.111.222');
  await dialogo.getByRole('button', { name: 'Pedir aprobación' }).click();

  await expect(dialogo.getByText(/Nadie que viva en esta unidad usa tuCasa/)).toBeVisible();
  const registrar = dialogo.getByRole('button', { name: 'Registrar ingreso' });
  await expect(registrar).toBeDisabled();
  await dialogo
    .getByLabel('¿Quién autorizó el ingreso?')
    .fill('Autorizó por citófono: Marta Gómez');
  await dialogo.getByRole('checkbox', { name: /Verifiqué el documento/ }).check();
  const envio = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/porteria/accesos'),
  );
  await registrar.click();
  await envio;
  expect(e.enviadas('POST', '/porteria/accesos')[0].cuerpo).toEqual({
    unidadId: UNIDAD_ID,
    tipo: 'VISITANTE',
    nombrePersona: 'Pedro Pérez',
    documento: '80111222',
    placa: null,
    documentoVerificado: true,
    observaciones: 'Autorizó por citófono: Marta Gómez',
  });
  await expect(page.getByText('Ingreso de Pedro Pérez registrado.')).toBeVisible();
});

test('visita aprobada en portería: muestra hasta cuándo se puede registrar el ingreso', async ({
  page,
}) => {
  const ahora = Date.now();
  const aprobada: VisitaPorteria = {
    id: VISITA_ID,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    autorizadaPor: 'Gloria Guarda',
    nombreVisitante: 'Carlos Ruiz',
    documentoVisitante: '79123456',
    telefonoVisitante: null,
    placaVehiculo: null,
    fechaInicio: new Date(ahora - 5 * 60_000).toISOString(),
    fechaFin: new Date(ahora + 25 * 60_000).toISOString(),
    origen: 'EN_PORTERIA',
    estado: 'PENDIENTE',
    vigente: true,
  };
  const e = escenario(
    new Escenario(page, perfil('Gloria Guarda', ['GUARD'])),
    ficha([aprobada], [{ nombre: 'Ana Residente', tipo: 'PROPIETARIO' }]),
  );
  await abrirFicha(e, page);
  await page.getByRole('button', { name: 'Validar' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Carlos Ruiz' });
  await expect(
    dialogo.locator('p:not(.sr-only)', { hasText: 'El residente aprobó el ingreso.' }),
  ).toBeVisible();
  await expect(dialogo.getByText(/Registra el ingreso antes de las .* · quedan/)).toBeVisible();
});
