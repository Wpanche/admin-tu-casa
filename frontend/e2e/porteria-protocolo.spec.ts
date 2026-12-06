import { expect, test } from '@playwright/test';
import type {
  Acceso,
  FichaUnidad,
  ResultadoBusqueda,
  UnidadPorteria,
  VisitaPorteria,
} from '../src/app/core/api/tipos';
import { Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

/**
 * El visitante llegó sin autorización y el residente no respondió: cuando la tarea periódica
 * vence la espera (EXPIRADO), el diálogo de la portería pasa al protocolo del conjunto en lugar
 * de cerrarse.
 */
const UNIDAD: UnidadPorteria = {
  id: UNIDAD_ID,
  torreBloque: 'Torre 1',
  numero: '101',
  tipo: 'APARTAMENTO',
};
const VISITA_ID = '00000000-0000-4000-8000-000000000901';

function visita(estado: VisitaPorteria['estado'], finEnMs: number): VisitaPorteria {
  const ahora = Date.now();
  return {
    id: VISITA_ID,
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    autorizadaPor: 'Gloria Guarda',
    nombreVisitante: 'Luisa Pérez',
    documentoVisitante: '52987654',
    telefonoVisitante: null,
    placaVehiculo: null,
    fechaInicio: new Date(ahora - 3 * 60_000).toISOString(),
    fechaFin: new Date(ahora + finEnMs).toISOString(),
    origen: 'EN_PORTERIA',
    estado,
    vigente: false,
  };
}

const ACCESO: Acceso = {
  id: '00000000-0000-4000-8000-000000000802',
  unidadId: UNIDAD_ID,
  unidadEtiqueta: 'Torre 1 101',
  guardaNombre: 'Gloria Guarda',
  autorizacionId: VISITA_ID,
  tipo: 'VISITANTE',
  nombrePersona: 'Luisa Pérez',
  documento: '52987654',
  placa: null,
  metodoValidacion: 'PROTOCOLO_CONJUNTO',
  documentoVerificado: true,
  observaciones: 'Autorizó por citófono',
  horaEntrada: new Date().toISOString(),
  horaSalida: null,
};

test('una espera vencida (EXPIRADO) lleva al protocolo del conjunto', async ({ page }) => {
  const e = new Escenario(page, perfil('Gloria Guarda', ['GUARD']));
  const ficha: FichaUnidad = {
    unidad: UNIDAD,
    residentes: [{ nombre: 'Ana Residente', tipo: 'PROPIETARIO' }],
    vehiculos: [],
    // Al abrir la ficha aún corre la espera de la respuesta del residente.
    visitas: [visita('ESPERANDO_RESIDENTE', 60_000)],
    correspondencia: [],
    trasteos: [],
  };
  const resultados: ResultadoBusqueda[] = [{ unidad: UNIDAD, placas: [] }];
  e.en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/porteria/buscar', () => resultados)
    .en('GET', `/porteria/unidades/${UNIDAD_ID}`, () => ficha)
    // La consulta siguiente ya la encuentra vencida por la tarea periódica.
    .en('GET', `/porteria/visitas/${VISITA_ID}`, () => visita('EXPIRADO', -60_000))
    .en('POST', `/porteria/visitas/${VISITA_ID}/protocolo`, () => ACCESO);
  await e.iniciar('/porteria');

  await page.getByLabel('Torre y apartamento, o placa').fill('101');
  await page.getByRole('button', { name: /Torre 1 101/ }).click();
  await page.getByRole('button', { name: 'Validar' }).click();
  const dialogo = page.getByRole('dialog', { name: 'Luisa Pérez' });
  await expect(dialogo.getByText(/Esperando la respuesta del residente · quedan/)).toBeVisible();

  // Tras la consulta periódica (cada 3 s) la visita llega EXPIRADO.
  await expect(dialogo.getByText('El residente no respondió a tiempo.')).toBeVisible({
    timeout: 10_000,
  });
  const registrar = dialogo.getByRole('button', { name: 'Registrar por protocolo' });
  await expect(registrar).toBeDisabled();
  await dialogo.getByLabel('Protocolo aplicado').fill('Autorizó por citófono');
  await dialogo.getByRole('checkbox', { name: /Verifiqué el documento/ }).check();
  // Se espera la respuesta: la llamada queda registrada en el escenario antes de responder.
  const envio = page.waitForResponse(
    (r) =>
      r.request().method() === 'POST' &&
      r.url().endsWith(`/porteria/visitas/${VISITA_ID}/protocolo`),
  );
  await registrar.click();
  await envio;
  expect(e.enviadas('POST', `/porteria/visitas/${VISITA_ID}/protocolo`)[0].cuerpo).toEqual({
    documentoVerificado: true,
    observaciones: 'Autorizó por citófono',
  });
  await expect(page.getByText('Ingreso de Luisa Pérez registrado.')).toBeVisible();
});
