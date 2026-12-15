import { expect, type Page, test } from '@playwright/test';
import type { Membresia, Perfil, Rol, TipoResidente, Unidad } from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, errorApi, membresia, perfil } from './soporte/escenario';

/**
 * El menú de cada rol muestra solo lo que el API le deja abrir, y lo que el menú no muestra
 * tampoco se abre escribiendo la URL.
 */

function residente(tipo: TipoResidente, reside: boolean): Membresia {
  return { ...membresia('RESIDENT'), tipoResidente: tipo, resideEnUnidad: reside };
}

function perfilCon(nombre: string, ...membresias: Membresia[]): Perfil {
  return { ...perfil(nombre, []), membresias };
}

function conRoles(nombre: string, ...roles: Rol[]): Perfil {
  return perfil(nombre, roles);
}

const UNIDAD: Unidad = {
  id: UNIDAD_ID,
  torreBloque: 'Torre 1',
  numero: '101',
  tipo: 'APARTAMENTO',
  coeficiente: '0.010000',
  activa: true,
};

function menu(page: Page) {
  return page.getByRole('navigation', { name: 'Menú del conjunto' });
}

async function verMenu(page: Page, visibles: string[], ocultas: string[]): Promise<void> {
  const nav = menu(page);
  await expect(nav.getByRole('link', { name: 'Inicio', exact: true })).toBeVisible();
  for (const texto of visibles) {
    await expect(nav.getByRole('link', { name: texto, exact: true }), texto).toBeVisible();
  }
  for (const texto of ocultas) {
    await expect(nav.getByRole('link', { name: texto, exact: true }), texto).toHaveCount(0);
  }
}

test.describe('Menú por rol', () => {
  test('el consejo ve control y finanzas en lectura, sin portería ni contabilidad', async ({
    page,
  }) => {
    await new Escenario(page, conRoles('Carla Consejo', 'CONSEJO')).iniciar('/inicio');
    await verMenu(
      page,
      ['Cartera', 'Egresos', 'Presupuesto', 'Aprobaciones del consejo', 'Miembros del consejo'],
      ['Portería', 'Caja', 'Contabilidad', 'Usuarios', 'Mis pagos', 'Mis visitas'],
    );
  });

  test('el auditor y el revisor fiscal ven la contabilidad; el auditor no descarga', async ({
    page,
  }) => {
    const e = new Escenario(page, conRoles('Andrés Auditor', 'AUDITOR'))
      .en('GET', '/contabilidad/exportaciones', () => [
        {
          id: '00000000-0000-4000-8000-000000000901',
          periodo: '2026-11',
          formato: 'CSV_GENERICO',
          registros: 12,
          generadaEn: '2026-12-01T10:00:00-05:00',
          generadaPorNombre: 'Admin',
          hashSha256: 'abc123',
        },
      ])
      .en('GET', '/contabilidad/facturas', () => []);
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Cartera', 'Contabilidad', 'Control y auditoría'],
      ['Aprobaciones del consejo', 'Miembros del consejo', 'Caja', 'Convivencia'],
    );

    await menu(page).getByRole('link', { name: 'Contabilidad', exact: true }).click();
    await expect(page).toHaveURL(/\/contabilidad$/);
    await expect(page.getByRole('cell', { name: '2026-11', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Descargar' })).toHaveCount(0);
  });

  test('el revisor fiscal ve la contabilidad', async ({ page }) => {
    await new Escenario(page, conRoles('Rita Revisora', 'REVISOR_FISCAL')).iniciar('/inicio');
    await verMenu(page, ['Contabilidad', 'Cartera'], ['Aprobaciones del consejo', 'Usuarios']);
  });

  test('la cartera del control no muestra la bandeja de pagos de la administración', async ({
    page,
  }) => {
    await new Escenario(page, conRoles('Carla Consejo', 'CONSEJO')).iniciar('/admin/cartera');
    await expect(page.getByRole('tab', { name: 'Indicadores' })).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Pagos', exact: true })).toBeVisible();
    await expect(page.getByRole('tab', { name: 'Pagos por revisar' })).toHaveCount(0);
  });

  test('el guarda ve su operación y las unidades sin enlace al detalle', async ({ page }) => {
    const e = new Escenario(page, conRoles('Gabriel Guarda', 'GUARD')).en(
      'GET',
      '/unidades',
      () => [UNIDAD],
    );
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Portería', 'Correspondencia', 'Trasteos', 'Minuta y accesos', 'Unidades'],
      ['Cartera', 'Documentos', 'PQRS', 'Mis visitas', 'Usuarios'],
    );

    await menu(page).getByRole('link', { name: 'Unidades', exact: true }).click();
    await expect(page.getByRole('cell', { name: '101', exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: '101', exact: true })).toHaveCount(0);

    // Por URL tampoco: el API le responde 404 al detalle.
    await page.goto(`/unidades/${UNIDAD_ID}`);
    await expect(page).toHaveURL(/\/unidades$/);
  });

  test('el propietario no residente no ve ni abre lo de quien vive en la unidad', async ({
    page,
  }) => {
    const e = new Escenario(page, perfilCon('Pedro Propietario', residente('PROPIETARIO', false)));
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Mis pagos', 'Mi estado de cuenta', 'Asambleas', 'Presupuesto', 'Arrendar o vender'],
      ['Mis visitas', 'Mi parqueadero', 'Mis domicilios', 'Correspondencia', 'Trasteos'],
    );

    for (const ruta of [
      '/visitas',
      '/parqueadero',
      '/domicilios',
      '/correspondencia',
      '/trasteos',
    ]) {
      await page.goto(ruta);
      await expect(page, ruta).toHaveURL(/\/inicio$/);
    }
  });

  test('el arrendatario no ve ni abre lo que es de los propietarios', async ({ page }) => {
    const e = new Escenario(page, perfilCon('Laura Arrendataria', residente('ARRENDATARIO', true)));
    await e.iniciar('/inicio');
    await verMenu(
      page,
      ['Mis visitas', 'Mi parqueadero', 'Correspondencia', 'Mis pagos', 'Convivencia'],
      [
        'Asambleas',
        'Presupuesto',
        'Control y auditoría',
        'Informes de transparencia',
        'Arrendar o vender',
      ],
    );

    for (const ruta of ['/presupuesto', '/control', '/transparencia']) {
      await page.goto(ruta);
      await expect(page, ruta).toHaveURL(/\/inicio$/);
    }
  });

  test('el familiar sin permiso de finanzas ve un aviso claro en su estado de cuenta', async ({
    page,
  }) => {
    const e = new Escenario(page, perfilCon('Felipe Familiar', residente('FAMILIAR', true)))
      .en('GET', `/cartera/unidades/${UNIDAD_ID}/estado-cuenta`, () =>
        errorApi(404, 'UNIDAD_NO_ENCONTRADA', 'La unidad no existe'),
      )
      .en('GET', '/cartera/medios-pago', () => ({ canales: [] }))
      .en('GET', '/cartera/pagos', () => [])
      .en('GET', '/cartera/certificados', () => []);
    await e.iniciar('/cartera');
    await expect(
      page.getByText('No tienes acceso al estado de cuenta de esta unidad.'),
    ).toBeVisible();
    await expect(page.getByText('La unidad no existe')).toHaveCount(0);
  });
});
