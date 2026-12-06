import { expect, test } from '@playwright/test';
import type { Solicitud } from '../src/app/core/api/tipos';
import {
  CONDUCTA_ID,
  configuracionConvivencia as configuracion,
  ZONA_ESENCIAL_ID as ZONA_ID,
} from './soporte/datos';
import { Escenario, perfil } from './soporte/escenario';

/** Fase 19: la conducta define los días de restricción y una zona esencial nunca se restringe. */

function solicitud(): Solicitud {
  return {
    id: '00000000-0000-4000-8000-000000000613',
    tipo: 'APROBACION',
    estado: 'PENDIENTE',
    motivo: 'Reglamento',
    propuestaPorId: '00000000-0000-4000-8000-000000000301',
    propuestaPorNombre: 'Admin',
    creadaEn: new Date().toISOString(),
    expiraEn: null,
    resueltaEn: null,
    aplicadaEn: null,
    motivoResolucion: null,
    cambios: [],
    aprobadores: [],
  };
}

async function enviar(page: import('@playwright/test').Page): Promise<void> {
  await page.getByRole('button', { name: 'Enviar al consejo' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Motivo del cambio').fill('Reglamento actualizado');
  await dialogo.getByRole('button', { name: 'Enviar' }).click();
  await expect(page.getByText('Solicitud enviada al consejo.')).toBeVisible();
}

test('la administración define los días de restricción de una conducta', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', configuracion).en('POST', '/configuracion/cambios', solicitud);
  await e.iniciar('/admin/configuracion');
  await page.getByRole('tab', { name: 'Convivencia' }).click();
  const dias = page.getByLabel('Restricción (días)');
  await expect(dias).toHaveValue('0');
  await dias.fill('400');
  await dias.blur();
  await expect(dias).toHaveAttribute('aria-invalid', 'true');
  await dias.fill('30');
  await enviar(page);
  expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
    cambios: [
      {
        parametro: `convivencia.conducta.${CONDUCTA_ID}`,
        valor: { nombre: 'Daños en el salón', valorMulta: 0, diasRestriccion: 30 },
      },
    ],
  });
});

test('una zona esencial no se bloquea por mora', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', configuracion).en('POST', '/configuracion/cambios', solicitud);
  await e.iniciar('/admin/configuracion');
  await page.getByRole('tab', { name: 'Zonas comunes' }).click();
  const mora = page.getByLabel('Bloquear si la unidad está en mora');
  await expect(mora).toBeChecked();
  await page.getByLabel('Zona esencial').check();
  await expect(mora).not.toBeChecked();
  await expect(mora).toBeDisabled();
  await enviar(page);
  expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
    cambios: [
      {
        parametro: `zonas.zona.${ZONA_ID}`,
        valor: { nombre: 'Lavandería', esencial: true, bloquearSiEnMora: false },
      },
    ],
  });
});

test('las reglas generales de reservas se proponen como cambio de la sección', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', configuracion).en('POST', '/configuracion/cambios', solicitud);
  await e.iniciar('/admin/configuracion');
  await page.getByRole('tab', { name: 'Zonas comunes' }).click();
  await expect(page.getByLabel('Horas para confirmar una reserva pendiente')).toHaveValue('48');
  await page.getByLabel('Reservas activas por unidad en una zona').fill('3');
  await enviar(page);
  expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
    cambios: [{ parametro: 'zonas.max_reservas_activas', valor: 3 }],
  });
});
