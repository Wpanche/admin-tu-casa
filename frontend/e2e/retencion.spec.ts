import { expect, test } from '@playwright/test';
import type { Configuracion, RetencionPlataforma, Solicitud } from '../src/app/core/api/tipos';
import { configuracionConvivencia } from './soporte/datos';
import { Escenario, errorApi, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';

/** Plazos de retención: el del conjunto pasa por el consejo; los de la plataforma, por tuCasa. */

const PARAMETRO = 'retencion.dias_emprendimientos_cerrados';
const ETIQUETA = 'Días para anonimizar emprendimientos cerrados';

function configuracion(): Configuracion {
  return {
    ...configuracionConvivencia(),
    secciones: [
      {
        seccion: 'RETENCION',
        parametros: [{ parametro: PARAMETRO, etiqueta: ETIQUETA, valor: 90, pendiente: false }],
      },
    ],
  };
}

function solicitud(): Solicitud {
  return {
    id: '00000000-0000-4000-8000-000000000636',
    tipo: 'APROBACION',
    estado: 'PENDIENTE',
    motivo: 'Retención',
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

test('la administración propone los días de los emprendimientos cerrados', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', configuracion).en('POST', '/configuracion/cambios', solicitud);
  await e.iniciar('/admin/configuracion');
  await abrirSeccion(page, 'Retención de datos');
  await expect(page.getByText(/se borran de forma definitiva/)).toBeVisible();
  const dias = page.getByLabel(ETIQUETA);
  await expect(dias).toHaveValue('90');
  await dias.fill('4000');
  await dias.blur();
  await expect(dias).toHaveAttribute('aria-invalid', 'true');
  await dias.fill('30');
  await page.getByRole('button', { name: 'Enviar al consejo' }).click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Motivo del cambio').fill('Política de privacidad');
  await dialogo.getByRole('button', { name: 'Enviar' }).click();
  await expect(page.getByText('Solicitud enviada al consejo.')).toBeVisible();
  expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
    cambios: [{ parametro: PARAMETRO, valor: 30 }],
  });
});

test('el súper administrador guarda los plazos de la plataforma', async ({ page }) => {
  const vigente: RetencionPlataforma = {
    diasEventosDomicilios: 90,
    diasCuerpoCorreos: 90,
    diasAvisosPush: 30,
    actualizadoEn: null,
  };
  const e = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
  e.en('GET', '/plataforma/retencion', () => vigente).en('PUT', '/plataforma/retencion', (p) => ({
    ...(p.postDataJSON() as object),
    actualizadoEn: new Date().toISOString(),
  }));
  await e.iniciar('/plataforma/retencion');
  await expect(page.getByText('Rigen los valores por defecto de tuCasa.')).toBeVisible();
  await expect(page.getByText(/Se vacían el asunto y el cuerpo/)).toBeVisible();
  const correos = page.getByLabel('Correos enviados (días)');
  await expect(correos).toHaveValue('90');
  await correos.fill('0');
  await page.getByRole('button', { name: 'Guardar plazos' }).click();
  await expect(correos).toHaveAttribute('aria-invalid', 'true');
  expect(e.enviadas('PUT', '/plataforma/retencion')).toHaveLength(0);

  await correos.fill('180');
  await page.getByLabel('Avisos push cerrados (días)').fill('7');
  await page.getByRole('button', { name: 'Guardar plazos' }).click();
  await expect(page.getByText('Plazos guardados.')).toBeVisible();
  await expect(page.getByText(/Última modificación/)).toBeVisible();
  expect(e.enviadas('PUT', '/plataforma/retencion')[0].cuerpo).toEqual({
    diasCuerpoCorreos: 180,
    diasAvisosPush: 7,
    diasEventosDomicilios: 90,
  });
});

test('un error del servidor se muestra sin perder lo escrito', async ({ page }) => {
  const e = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
  e.en('GET', '/plataforma/retencion', () => ({
    diasEventosDomicilios: 90,
    diasCuerpoCorreos: 90,
    diasAvisosPush: 30,
    actualizadoEn: null,
  })).en('PUT', '/plataforma/retencion', () =>
    errorApi(422, 'DATOS_INVALIDOS', 'Los días deben estar entre 1 y 3650'),
  );
  await e.iniciar('/plataforma/retencion');
  const campo = page.getByLabel('Eventos de apps de domicilios (días)');
  // Se espera el valor vigente: si se escribe antes de que llegue, la carga lo reemplaza.
  await expect(campo).toHaveValue('90');
  await campo.fill('60');
  await page.getByRole('button', { name: 'Guardar plazos' }).click();
  await expect(page.getByRole('alert')).toContainText('entre 1 y 3650');
  await expect(page.getByLabel('Eventos de apps de domicilios (días)')).toHaveValue('60');
});
