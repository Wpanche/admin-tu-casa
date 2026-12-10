import { expect, test } from '@playwright/test';
import { Escenario, UNIDAD_ID, perfil } from './soporte/escenario';

const NOTIFICACION_ID = '00000000-0000-4000-8000-000000000901';

test.describe('Campana de notificaciones', () => {
  test('la administración ve la PQRS nueva y lo que tiene por resolver', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let leida = false;
    e.en('GET', '/notificaciones', () => ({
      sinLeer: leida ? 0 : 1,
      notificaciones: [
        {
          id: NOTIFICACION_ID,
          tipo: 'PQRS',
          titulo: 'Nueva PQRS 2026-0007',
          cuerpo: 'Queja: Ruido en la noche',
          ruta: '/pqrs',
          creadaEn: new Date(Date.now() - 5 * 60_000).toISOString(),
          leida,
        },
      ],
    }))
      .en('GET', '/pendientes', () => [
        { clave: 'pqrs', texto: 'PQRS por resolver', cantidad: 3, ruta: '/pqrs' },
        { clave: 'reservas', texto: 'Reservas por aprobar', cantidad: 2, ruta: '/zonas-comunes' },
      ])
      .en('POST', `/notificaciones/${NOTIFICACION_ID}/leida`, () => {
        leida = true;
        return null;
      })
      .en('GET', '/pqrs', () => []);
    await e.iniciar('/inicio');

    // El menú lateral muestra cuántos trámites esperan en cada sección.
    const menu = page.getByRole('navigation', { name: 'Menú del conjunto' });
    await expect(menu.getByRole('link', { name: /PQRS.*3 por resolver/ })).toBeVisible();

    const campana = page.getByRole('button', {
      name: /^Notificaciones: 1 sin leer, 5 por resolver$/,
    });
    await expect(campana).toBeVisible();
    await campana.click();
    const panel = page.getByRole('menu');
    await expect(panel.getByRole('heading', { name: 'Por resolver' })).toBeVisible();
    await expect(panel.getByRole('menuitem', { name: /Reservas por aprobar\s*2/ })).toBeVisible();
    const aviso = panel.getByRole('menuitem', { name: /Sin leer: Nueva PQRS 2026-0007/ });
    await expect(aviso).toContainText('hace 5 minutos');

    await aviso.click();
    await expect(page).toHaveURL(/\/pqrs$/);
    expect(e.enviadas('POST', `/notificaciones/${NOTIFICACION_ID}/leida`)).toHaveLength(1);
    await expect(
      page.getByRole('button', { name: 'Notificaciones: 5 por resolver' }),
    ).toBeVisible();
  });

  test('marcar todas como leídas deja la campana sin pendientes', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Residente', ['RESIDENT']));
    let leida = false;
    e.en('GET', '/notificaciones', () => ({
      sinLeer: leida ? 0 : 1,
      notificaciones: [
        {
          id: NOTIFICACION_ID,
          tipo: 'PQRS',
          titulo: 'Respuesta a tu PQRS 2026-0007',
          cuerpo: 'Se habló con la unidad vecina.',
          ruta: '/pqrs',
          creadaEn: new Date().toISOString(),
          leida,
        },
      ],
    })).en('POST', '/notificaciones/leidas', () => {
      leida = true;
      return null;
    });
    await e.iniciar('/inicio');

    await page.getByRole('button', { name: 'Notificaciones: 1 sin leer' }).click();
    await page.getByRole('button', { name: 'Marcar todas como leídas' }).click();
    await expect(page.getByRole('menuitem', { name: /^Respuesta a tu PQRS/ })).toBeVisible();
    expect(e.enviadas('POST', '/notificaciones/leidas')).toHaveLength(1);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('button', { name: 'Notificaciones', exact: true })).toBeVisible();
  });

  test('la solicitud de paz y salvo lleva a la pestaña de certificados', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/pendientes', () => [
      {
        clave: 'certificados_por_emitir',
        texto: 'Paz y salvos y certificados por emitir',
        cantidad: 1,
        ruta: '/admin/cartera?pestana=certificados',
      },
    ]).en('GET', '/cartera/certificados', () => [
      {
        id: '00000000-0000-4000-8000-000000000911',
        unidadId: UNIDAD_ID,
        unidadEtiqueta: 'Torre 1 · 101',
        tipo: 'PAZ_Y_SALVO',
        estado: 'SOLICITADO',
        solicitadoPorNombre: 'Ana Residente',
        solicitadoEn: new Date().toISOString(),
        fechaCorte: null,
        firmadoPorNombre: null,
        emitidoEn: null,
        codigoVerificacion: null,
        vigenteHasta: null,
        motivoRechazo: null,
        anuladoEn: null,
        motivoAnulacion: null,
      },
    ]);
    await e.iniciar('/inicio');

    const menu = page.getByRole('navigation', { name: 'Menú del conjunto' });
    await expect(menu.getByRole('link', { name: /Cartera.*1 por resolver/ })).toBeVisible();
    await page.getByRole('button', { name: 'Notificaciones: 1 por resolver' }).click();
    await page.getByRole('menuitem', { name: /Paz y salvos y certificados por emitir/ }).click();

    await expect(page).toHaveURL(/\/admin\/cartera\?pestana=certificados$/);
    await expect(page.getByRole('tab', { name: 'Certificados' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await expect(page.getByRole('button', { name: 'Emitir' })).toBeVisible();
  });
});
