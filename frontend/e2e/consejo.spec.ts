import { expect, test } from '@playwright/test';
import type { CambioConsejo, Perfil, VistaConsejo } from '../src/app/core/api/tipos';
import { CONJUNTO_ID, Escenario, fechaEn, perfil } from './soporte/escenario';

const ANA = '00000000-0000-4000-8000-000000000901';
const BETO = '00000000-0000-4000-8000-000000000902';
const CARLA = '00000000-0000-4000-8000-000000000903';
const MEMBRESIA_BETO = '00000000-0000-4000-8000-000000000912';
const CAMBIO = '00000000-0000-4000-8000-000000000920';

function vista(cambios: Partial<VistaConsejo> = {}): VistaConsejo {
  return {
    miembros: [
      {
        membresiaId: '00000000-0000-4000-8000-000000000911',
        usuarioId: ANA,
        nombreCompleto: 'Ana Pérez',
        desde: fechaEn(-300),
      },
      {
        membresiaId: MEMBRESIA_BETO,
        usuarioId: BETO,
        nombreCompleto: 'Beto Ruiz',
        desde: fechaEn(-300),
      },
    ],
    candidatos: [{ id: CARLA, nombreCompleto: 'Carla Gómez', unidad: 'Torre 2 302' }],
    periodoHasta: fechaEn(-5),
    vencido: true,
    pendiente: null,
    historial: [],
    puedeVotar: false,
    yaVoto: false,
    ...cambios,
  };
}

function cambio(cambios: Partial<CambioConsejo> = {}): CambioConsejo {
  return {
    id: CAMBIO,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    fechaAsamblea: fechaEn(0),
    periodoHasta: fechaEn(364),
    entrantes: [{ id: CARLA, nombreCompleto: 'Carla Gómez', unidad: 'Torre 2 302' }],
    salientes: [{ id: MEMBRESIA_BETO, nombreCompleto: 'Beto Ruiz', unidad: null }],
    revisa: 'CONSEJO',
    estado: 'PENDIENTE',
    motivoRechazo: null,
    propuestoEn: new Date().toISOString(),
    resueltoEn: null,
    votos: [],
    consejerosVigentes: 2,
    votosNecesarios: 2,
    ...cambios,
  };
}

test.describe('Miembros del consejo', () => {
  test('la administración registra el cambio que eligió la asamblea', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Administradora', ['ADMIN']));
    let actual = vista();
    e.en('GET', '/consejo', () => actual).en('POST', '/consejo/cambios', () => {
      actual = vista({ pendiente: cambio() });
      return actual.pendiente;
    });
    await e.iniciar('/consejo-administracion');

    await expect(
      page.getByRole('heading', { level: 1, name: 'Miembros del consejo' }),
    ).toBeVisible();
    await expect(page.getByText(/El periodo del consejo venció/)).toBeVisible();
    const actuales = page.getByRole('region', { name: 'Consejo actual' });
    await expect(actuales.getByText('Ana Pérez')).toBeVisible();

    const formulario = page.getByRole('region', { name: 'Registrar cambio de consejo' });
    const enviar = formulario.getByRole('button', { name: 'Enviar al consejo' });
    await expect(enviar).toBeDisabled();
    await formulario.getByRole('checkbox', { name: 'Beto Ruiz' }).check();
    const entran = formulario.getByRole('combobox', { name: 'Entran al consejo' });
    await entran.fill('gomez');
    await page.getByRole('option', { name: /Carla Gómez/ }).click();
    const elegidos = formulario.getByRole('list', { name: /Entran/ });
    await expect(elegidos.getByRole('listitem')).toHaveText([/Carla Gómez · Torre 2 302/]);
    await expect(entran).toHaveValue('');
    await entran.fill('nadie así');
    await expect(page.getByRole('option', { name: 'Ningún propietario coincide' })).toBeVisible();
    await entran.fill('');
    await page.keyboard.press('Escape');
    // Quitar y volver a elegir desde la lista aparte.
    await elegidos.getByRole('button', { name: 'Quitar a Carla Gómez' }).click();
    await expect(formulario.getByText('Aún no has elegido a nadie.')).toBeVisible();
    await entran.fill('302');
    await page.getByRole('option', { name: /Carla Gómez/ }).click();
    await expect(formulario.getByText('El consejo queda con 2 miembros.')).toBeVisible();
    await formulario.getByLabel('Acta de la asamblea (PDF)').setInputFiles({
      name: 'acta-consejo.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 acta'),
    });
    await enviar.click();

    await expect(page.getByText('Cambio enviado al consejo.')).toBeVisible();
    expect(e.enviadas('POST', '/consejo/cambios')[0].cuerpo).toEqual({
      fechaAsamblea: fechaEn(0),
      periodoHasta: fechaEn(364),
      entrantes: CARLA,
      salientes: MEMBRESIA_BETO,
      acta: 'acta-consejo.pdf',
    });
    const pendiente = page.getByRole('region', { name: 'Cambio por aprobar' });
    await expect(pendiente.getByText('0 de 2 votos a favor necesarios')).toBeVisible();
    await expect(pendiente.getByRole('button', { name: 'Cancelar cambio' })).toBeVisible();
    await expect(pendiente.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
  });

  test('un consejero rechaza el cambio con un motivo', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Pérez', ['CONSEJO']));
    e.en('GET', '/consejo', () =>
      vista({ pendiente: cambio(), puedeVotar: true, candidatos: [] }),
    ).en('POST', `/consejo/cambios/${CAMBIO}/votos`, () => ({ estado: 'PENDIENTE' }));
    await e.iniciar('/consejo-administracion');

    const pendiente = page.getByRole('region', { name: 'Cambio por aprobar' });
    await expect(pendiente.getByText('Carla Gómez')).toBeVisible();
    await expect(page.getByRole('region', { name: 'Registrar cambio de consejo' })).toHaveCount(0);
    await pendiente.getByRole('button', { name: 'Rechazar' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Rechazar el cambio de consejo' });
    await dialogo.getByLabel('Motivo').fill('El acta no menciona a Carla');
    await dialogo.getByRole('button', { name: 'Rechazar' }).click();
    await expect(page.getByText('Voto registrado. Faltan votos para decidir.')).toBeVisible();
    expect(e.enviadas('POST', `/consejo/cambios/${CAMBIO}/votos`)[0].cuerpo).toEqual({
      voto: 'RECHAZADO',
      comentario: 'El acta no menciona a Carla',
    });
  });
});

test('tuCasa valida el primer consejo de un conjunto', async ({ page }) => {
  const sofia: Perfil = { ...perfil('Sofía Plataforma', []), superAdmin: true };
  const e = new Escenario(page, sofia);
  let pendientes = [
    cambio({ revisa: 'PLATAFORMA', salientes: [], consejerosVigentes: 0, votosNecesarios: 1 }),
  ];
  e.en('GET', '/plataforma/cambios-consejo', () => pendientes).en(
    'POST',
    `/plataforma/cambios-consejo/${CAMBIO}/resolver`,
    () => {
      pendientes = [];
      return null;
    },
  );
  await e.iniciar('/plataforma/cambios-consejo');

  const tarjeta = page.getByRole('region', { name: 'Conjunto de pruebas E2E' });
  await expect(tarjeta.getByText('Primer consejo')).toBeVisible();
  const entran = tarjeta.getByRole('region', { name: 'Entran (1)' });
  await expect(entran.getByRole('listitem')).toHaveText([/Carla Gómez\s*Torre 2 302/]);
  await expect(tarjeta.getByRole('region', { name: 'Salen (0)' })).toContainText('Nadie sale');
  await tarjeta.getByRole('button', { name: 'Aprobar' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Aprobar' }).click();
  await expect(page.getByText('Cambio aprobado y aplicado.')).toBeVisible();
  await expect(page.getByText('No hay cambios de consejo por revisar.')).toBeVisible();
  expect(e.enviadas('POST', `/plataforma/cambios-consejo/${CAMBIO}/resolver`)[0].cuerpo).toEqual({
    aprobar: true,
    motivo: null,
  });
});

test('el consejero ve en el menú lo que espera su voto', async ({ page }) => {
  const e = new Escenario(page, perfil('Ana Pérez', ['RESIDENT', 'CONSEJO']));
  e.en('GET', '/pendientes', () => [
    {
      clave: 'solicitudes_por_votar',
      texto: 'Solicitudes esperando tu voto',
      cantidad: 2,
      ruta: '/consejo',
    },
    {
      clave: 'cambios_consejo_por_votar',
      texto: 'Cambio de consejo esperando tu voto',
      cantidad: 1,
      ruta: '/consejo-administracion',
    },
  ]).en('GET', '/consejo', () => vista({ pendiente: cambio(), puedeVotar: true, candidatos: [] }));
  await e.iniciar('/inicio');

  const menu = page.getByRole('navigation', { name: 'Menú del conjunto' });
  await expect(
    menu.getByRole('link', { name: /Aprobaciones del consejo.*2 por resolver/ }),
  ).toBeVisible();
  const miembros = menu.getByRole('link', { name: /Miembros del consejo.*1 por resolver/ });
  await expect(miembros).toBeVisible();
  // Sigue viendo su portal de propietario.
  await expect(menu.getByRole('link', { name: 'Mis pagos' })).toBeVisible();

  await page.getByRole('button', { name: 'Notificaciones: 3 por resolver' }).click();
  await page.getByRole('menuitem', { name: /Cambio de consejo esperando tu voto/ }).click();
  await expect(page).toHaveURL(/\/consejo-administracion$/);
  await expect(
    page
      .getByRole('region', { name: 'Cambio por aprobar' })
      .getByRole('button', { name: 'Aprobar' }),
  ).toBeVisible();
});
