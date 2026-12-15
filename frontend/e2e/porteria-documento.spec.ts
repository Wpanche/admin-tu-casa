import { expect, test } from '@playwright/test';
import type { VisitaPorteria } from '../src/app/core/api/tipos';
import { errorApi, Escenario, perfil, UNIDAD_ID } from './soporte/escenario';

/**
 * Búsqueda por documento en portería: las búsquedas sin resultado tienen un límite por minuto
 * (hallazgo H6). Al alcanzarlo, el guarda ve el mensaje del API y no quedan resultados viejos.
 */
const MENSAJE_LIMITE =
  'Demasiadas búsquedas por documento sin resultado seguidas; espera un minuto o busca por ' +
  'código o unidad';

function visita(): VisitaPorteria {
  const ahora = Date.now();
  return {
    id: '00000000-0000-4000-8000-000000000921',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    autorizadaPor: 'Rosa Residente',
    nombreVisitante: 'Ana María Gómez',
    documentoVisitante: '1020304050',
    telefonoVisitante: null,
    placaVehiculo: null,
    fechaInicio: new Date(ahora - 5 * 60_000).toISOString(),
    fechaFin: new Date(ahora + 4 * 3_600_000).toISOString(),
    origen: 'PREVIA',
    estado: 'PENDIENTE',
    vigente: true,
  };
}

test('al alcanzar el límite de búsquedas por documento se muestra el mensaje y se limpia la lista', async ({
  page,
}) => {
  let bloqueado = false;
  const e = new Escenario(page, perfil('Gloria Guarda', ['GUARD']))
    .en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => [])
    .en('GET', '/porteria/visitas', (_peticion, parametros) => {
      if (bloqueado) return errorApi(429, 'DEMASIADOS_INTENTOS', MENSAJE_LIMITE);
      return parametros.get('documento') === '1020304050' ? [visita()] : [];
    });
  await e.iniciar('/porteria');
  await page.getByRole('radio', { name: 'Documento' }).click();
  const campo = page.getByLabel('Documento del visitante');

  await campo.fill('1.020.304.050');
  await campo.press('Enter');
  const lista = page.getByRole('list', { name: 'Visitas con ese documento' });
  await expect(lista.getByText('Ana María Gómez → Torre 1 101')).toBeVisible();
  expect(e.enviadas('GET', '/porteria/visitas')).toHaveLength(1);

  bloqueado = true;
  await campo.fill('1020304050');
  await campo.press('Enter');
  await expect(page.getByRole('alert')).toHaveText(MENSAJE_LIMITE);
  await expect(lista).toHaveCount(0);
});
