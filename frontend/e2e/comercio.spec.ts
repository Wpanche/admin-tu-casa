import { expect, test } from '@playwright/test';
import type {
  CategoriaComercio,
  DisponibilidadComercio,
  Emprendimiento,
  TiendaCercana,
} from '../src/app/core/api/tipos';
import { Escenario, UNIDAD_ID, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';

const CATEGORIA: CategoriaComercio = {
  id: '00000000-0000-4000-8000-000000001701',
  nombre: 'Panaderías',
  activa: true,
};

function tienda(cambios: Partial<TiendaCercana> = {}): TiendaCercana {
  return {
    id: '00000000-0000-4000-8000-000000001711',
    nombreComercial: 'Panadería de pruebas',
    razonSocial: 'Panadería de pruebas SAS',
    tipoDocumento: 'NIT',
    documento: '900123456-7',
    direccion: 'Calle 10 # 20-30',
    categoriaId: CATEGORIA.id,
    categoriaNombre: CATEGORIA.nombre,
    descripcion: 'Pan artesanal todos los días.',
    horario: null,
    contacto: { whatsapp: '3001234567', telefono: null, sitioWeb: null },
    distanciaKm: '0.40',
    ...cambios,
  };
}

function emprendimiento(cambios: Partial<Emprendimiento> = {}): Emprendimiento {
  return {
    id: '00000000-0000-4000-8000-000000001721',
    origen: 'CONJUNTO',
    nombre: 'Tortas de la torre 1',
    responsableNombre: 'Residente de pruebas',
    categoriaId: CATEGORIA.id,
    categoriaNombre: CATEGORIA.nombre,
    descripcion: 'Tortas por encargo para cumpleaños.',
    horario: null,
    contacto: { whatsapp: '3009876543', telefono: null, sitioWeb: null },
    mostrarUnidad: false,
    unidadEtiqueta: null,
    fotoIds: [],
    estado: 'PENDIENTE',
    motivo: null,
    propio: false,
    publicadoPorNombre: 'Residente de pruebas',
    creadoEn: '2026-12-01T15:00:00Z',
    ...cambios,
  };
}

function disponible(cambios: Partial<DisponibilidadComercio> = {}): DisponibilidadComercio {
  return { emprendimientos: true, tiendas: true, ocultaTarjeta: false, ...cambios };
}

test('la tarjeta «Publicidad» va al final del inicio, se oculta con un clic y no aparece en otras pantallas', async ({
  page,
}) => {
  let disponibilidad = disponible();
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  e.en('GET', '/comercio/disponibilidad', () => disponibilidad)
    .en('GET', '/comercio/tarjeta', () => [tienda()])
    .en('PUT', '/comercio/preferencias', () => {
      disponibilidad = disponible({ ocultaTarjeta: true });
      return null;
    });
  await e.iniciar('/');

  const tarjeta = page.getByRole('region', { name: 'Publicidad' });
  await expect(tarjeta.getByRole('heading', { name: 'Panadería de pruebas' })).toBeVisible();
  await tarjeta.getByRole('button', { name: 'Ocultar' }).click();
  await expect(tarjeta).toBeHidden();
  expect(e.enviadas('PUT', '/comercio/preferencias')[0].cuerpo).toEqual({
    ocultaTarjetaInicio: true,
  });

  // En pagos (cartera) no hay publicidad, aunque el residente la tenga encendida.
  disponibilidad = disponible();
  await page.evaluate(() => history.pushState({}, '', '/cartera'));
  await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Publicidad' })).toHaveCount(0);
});

test('sin comercio disponible (404) el menú no muestra tiendas ni emprendimientos y el inicio no tiene publicidad', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  await e.iniciar('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Tiendas cerca' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Emprendimientos' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Publicidad' })).toHaveCount(0);
  expect(e.enviadas('GET', '/comercio/tarjeta')).toEqual([]);

  // Entrar por la dirección tampoco muestra la pantalla.
  await page.evaluate(() => history.pushState({}, '', '/comercio/tiendas'));
  await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
  await expect(page).toHaveURL(/\/inicio$/);
});

test('tiendas cerca: filtra por categoría, registra el clic de contacto y permite reportar', async ({
  page,
  context,
}) => {
  await context.route('https://wa.me/**', (route) => route.fulfill({ body: '' }));
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  e.en('GET', '/comercio/disponibilidad', () => disponible({ emprendimientos: false }))
    .en('GET', '/comercio/tarjeta', () => [])
    .en('GET', '/comercio/categorias', () => [CATEGORIA])
    .en('GET', '/comercio/tiendas', () => [tienda()])
    .en('POST', `/comercio/tiendas/${tienda().id}/contacto`, () => null)
    .en('POST', '/comercio/reportes', () => null);
  await e.iniciar('/comercio/tiendas');

  await expect(page.getByRole('link', { name: 'Emprendimientos' })).toHaveCount(0);
  const ficha = page.getByRole('article', { name: 'Panadería de pruebas' });
  await expect(ficha).toContainText('400 m');

  const filtrada = page.waitForRequest(
    (r) => new URL(r.url()).searchParams.get('categoriaId') === CATEGORIA.id,
  );
  await page.getByRole('combobox', { name: 'Categoría' }).click();
  await page.getByRole('option', { name: 'Panaderías' }).click();
  expect(new URL((await filtrada).url()).pathname).toMatch(/\/comercio\/tiendas$/);

  const ventana = context.waitForEvent('page');
  await ficha.getByRole('link', { name: /WhatsApp/ }).click();
  await (await ventana).close();
  await expect
    .poll(() => e.enviadas('POST', `/comercio/tiendas/${tienda().id}/contacto`).length)
    .toBe(1);

  await ficha.getByRole('button', { name: /Reportar/ }).click();
  await page.getByLabel('Qué pasó').fill('Publica precios que no respeta.');
  await page.getByRole('dialog').getByRole('button', { name: 'Reportar' }).click();
  await expect
    .poll(() => e.enviadas('POST', '/comercio/reportes')[0]?.cuerpo)
    .toEqual({
      tipoPublicacion: 'TIENDA',
      publicacionId: tienda().id,
      motivo: 'Publica precios que no respeta.',
    });
});

test('un residente publica un emprendimiento y la administración lo aprueba', async ({ page }) => {
  const pendiente = emprendimiento();
  let publicados: Emprendimiento[] = [];
  let pendientes: Emprendimiento[] = [];
  const e = new Escenario(page, perfil('Admin y residente', ['ADMIN', 'RESIDENT']));
  e.en('GET', '/comercio/disponibilidad', () => disponible({ tiendas: false }))
    .en('GET', '/comercio/categorias', () => [CATEGORIA])
    .en('GET', '/comercio/emprendimientos', (_, p) =>
      p.get('estado') === 'PUBLICADO'
        ? publicados
        : p.get('estado') === 'PENDIENTE'
          ? pendientes
          : [],
    )
    .en('GET', '/comercio/emprendimientos/mios', () =>
      pendientes.map((x) => ({ ...x, propio: true })),
    )
    .en('GET', '/comercio/reportes', () => [])
    .en('POST', '/comercio/emprendimientos', () => {
      pendientes = [pendiente];
      return pendiente;
    })
    .en('POST', `/comercio/emprendimientos/${pendiente.id}/aprobacion`, () => {
      publicados = [{ ...pendiente, estado: 'PUBLICADO' }];
      pendientes = [];
      return publicados[0];
    });
  await e.iniciar('/comercio/emprendimientos');

  await page.getByRole('button', { name: /Publicar emprendimiento/ }).click();
  await page.getByLabel('Nombre del emprendimiento').fill('Tortas de la torre 1');
  await page.getByRole('combobox', { name: 'Categoría' }).click();
  await page.getByRole('option', { name: 'Panaderías' }).click();
  await page.getByLabel('Qué ofreces').fill('Tortas por encargo para cumpleaños.');
  await page.getByLabel('WhatsApp').fill('3009876543');
  await page.getByRole('checkbox', { name: /Autorizo publicar/ }).check();
  await page.getByRole('checkbox', { name: /Declaro que el emprendimiento/ }).check();
  await page.getByRole('button', { name: 'Enviar a revisión' }).click();

  await expect(page.getByText(/La administración lo revisa antes de publicarlo/)).toBeVisible();
  const envio = e.enviadas('POST', '/comercio/emprendimientos')[0].cuerpo as Record<string, string>;
  expect(envio).toMatchObject({
    origen: 'CONJUNTO',
    nombre: 'Tortas de la torre 1',
    unidadId: UNIDAD_ID,
    responsableNombre: 'Admin y residente',
    aceptaDatos: 'true',
    declaraCumplimiento: 'true',
    mostrarUnidad: 'false',
  });

  await page.getByRole('tab', { name: 'Por revisar (1)' }).click();
  await page.getByRole('button', { name: 'Aprobar' }).click();
  await expect(page.getByText('«Tortas de la torre 1» quedó publicado.')).toBeVisible();
  await page.getByRole('tab', { name: 'Publicados' }).click();
  await expect(page.getByRole('article', { name: 'Tortas de la torre 1' })).toBeVisible();
});

test('el propietario que no vive en la unidad solo recomienda emprendimientos del vecindario', async ({
  page,
}) => {
  const base = perfil('Propietario no residente', ['RESIDENT']);
  const noResidente = {
    ...base,
    membresias: base.membresias.map((m) => ({ ...m, resideEnUnidad: false })),
  };
  const e = new Escenario(page, noResidente);
  e.en('GET', '/comercio/disponibilidad', () => disponible({ tiendas: false }))
    .en('GET', '/comercio/categorias', () => [CATEGORIA])
    .en('GET', '/comercio/emprendimientos', () => [])
    .en('GET', '/comercio/emprendimientos/mios', () => [])
    .en('POST', '/comercio/emprendimientos', () =>
      emprendimiento({ origen: 'VECINDARIO', propio: true }),
    );
  await e.iniciar('/comercio/emprendimientos');

  await page.getByRole('button', { name: /Publicar emprendimiento/ }).click();
  await expect(page.getByRole('combobox', { name: 'Origen' })).toContainText('vecindario');
  await expect(page.getByRole('combobox', { name: 'Unidad' })).toHaveCount(0);
  await page.getByRole('combobox', { name: 'Origen' }).click();
  await expect(page.getByRole('option')).toHaveCount(1);
  await page.keyboard.press('Escape');
  await page.getByLabel('Nombre del emprendimiento').fill('Panadería del barrio');
  await page.getByRole('combobox', { name: 'Categoría' }).click();
  await page.getByRole('option', { name: 'Panaderías' }).click();
  await page.getByLabel('Qué ofreces').fill('Pan artesanal todos los días.');
  await page.getByLabel('WhatsApp').fill('3009876543');
  await page.getByRole('checkbox', { name: /Autorizo publicar/ }).check();
  await page.getByRole('checkbox', { name: /Declaro que el emprendimiento/ }).check();
  await page.getByRole('button', { name: 'Enviar a revisión' }).click();

  await expect(page.getByText(/La administración lo revisa antes de publicarlo/)).toBeVisible();
  const envio = e.enviadas('POST', '/comercio/emprendimientos')[0].cuerpo as Record<string, string>;
  expect(envio['origen']).toBe('VECINDARIO');
  expect(envio['unidadId']).toBeUndefined();
});

test('el conjunto apaga la publicidad de tiendas cercanas con aprobación del consejo', async ({
  page,
}) => {
  const parametro = (nombre: string, etiqueta: string, valor: unknown) => ({
    parametro: `comercio.${nombre}`,
    etiqueta,
    valor,
    pendiente: false,
  });
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', () => ({
    etapa: 'EN_OPERACION',
    sumaCoeficientes: '100.0000',
    coeficientesCompletos: true,
    solicitudOperacion: null,
    secciones: [
      {
        seccion: 'COMERCIO',
        parametros: [
          parametro('emprendimientos_habilitados', 'Mostrar la sección de emprendimientos', false),
          parametro('reportes_para_pausar', 'Reportes que pausan una publicación', 3),
          parametro('tiendas_habilitadas', 'Mostrar la publicidad de tiendas cercanas', true),
          parametro('tiendas_bloqueadas', 'Tiendas cercanas bloqueadas en el conjunto', []),
        ],
      },
    ],
  }))
    .en('GET', '/comercio/tiendas-del-conjunto', () => [])
    .en('POST', '/configuracion/cambios', () => ({
      id: '00000000-0000-4000-8000-000000001791',
      tipo: 'APROBACION',
      estado: 'PENDIENTE',
      motivo: 'Decisión del consejo',
      propuestaPorId: '00000000-0000-4000-8000-000000000301',
      propuestaPorNombre: 'Admin',
      creadaEn: new Date().toISOString(),
      expiraEn: null,
      resueltaEn: null,
      aplicadaEn: null,
      motivoResolucion: null,
      cambios: [],
      aprobadores: [],
    }));
  await e.iniciar('/admin/configuracion');
  await abrirSeccion(page, 'Comercio vecinal');
  const publicidad = page.getByRole('checkbox', {
    name: 'Mostrar la publicidad de tiendas cercanas',
  });
  await expect(publicidad).toBeChecked();
  await publicidad.uncheck();
  await page.getByRole('button', { name: 'Enviar al consejo' }).first().click();
  const dialogo = page.getByRole('dialog');
  await dialogo.getByLabel('Motivo del cambio').fill('Decisión del consejo');
  await dialogo.getByRole('button', { name: 'Enviar' }).click();
  await expect(page.getByText('Solicitud enviada al consejo.')).toBeVisible();
  expect(e.enviadas('POST', '/configuracion/cambios')[0].cuerpo).toMatchObject({
    cambios: [{ parametro: 'comercio.tiendas_habilitadas', valor: false }],
  });
});
