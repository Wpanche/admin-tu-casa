import { expect, type Page, test } from '@playwright/test';
import type { VitrinaPublica } from '../../projects/landing/src/app/tipos';
import { PUERTO_LANDING } from '../../playwright.config';

/**
 * Página pública de un conjunto («/c/<dirección>»). La API se responde dentro de la prueba con
 * lo que la administración habría publicado desde el portal.
 */
test.use({ baseURL: `http://localhost:${PUERTO_LANDING}` });

const DIRECCION = 'conjunto-de-prueba';

const VITRINA: VitrinaPublica = {
  nombre: 'Conjunto registrado en la prueba',
  ciudad: 'Ciudad registrada',
  direccion: 'Calle registrada # 1-23',
  descripcion:
    'Descripción registrada en la prueba: zonas verdes, portería todo el día y parqueaderos.',
  servicios: ['Piscina', 'Gimnasio', 'Salón comunal con cocina'],
  correoContacto: 'administracion@pruebas.example.com',
  telefonoContacto: '6015550000',
  fotos: [
    { id: 'f1', descripcion: 'Fachada principal' },
    { id: 'f2', descripcion: 'Zona de juegos' },
    { id: 'f3', descripcion: 'Piscina' },
  ],
  vacantes: [
    {
      id: 'v1',
      cargo: 'Auxiliar de mantenimiento',
      descripcion: 'Mantenimiento de zonas comunes. Experiencia de un año.',
      tipoContrato: 'TERMINO_FIJO',
      salario: 1_800_000,
      comoPostular: 'Envía tu hoja de vida al correo de la administración.',
      cierra: '2099-12-31',
    },
    {
      id: 'v2',
      cargo: 'Portero',
      descripcion: 'Turnos rotativos. Curso de vigilancia vigente.',
      tipoContrato: 'TERMINO_INDEFINIDO',
      salario: null,
      comoPostular: 'Entrega la hoja de vida en la portería.',
      cierra: '2099-12-31',
    },
  ],
  licitaciones: [
    {
      id: 'l1',
      titulo: 'Pintura de fachadas',
      descripcion: 'Pintura exterior de las cuatro torres con andamio certificado.',
      categoria: 'Mantenimiento',
      cierraEn: '2099-06-30T17:00:00-05:00',
      estado: 'ABIERTA',
      adjudicadaA: null,
      valorAdjudicado: null,
      propuestasRecibidas: null,
      motivoDesierta: null,
    },
    {
      id: 'l2',
      titulo: 'Mantenimiento de ascensores',
      descripcion: 'Mantenimiento preventivo mensual de los ocho ascensores.',
      categoria: 'Ascensores',
      cierraEn: '2026-11-01T17:00:00-05:00',
      estado: 'ADJUDICADA',
      adjudicadaA: 'Ascensores Andinos S.A.S.',
      valorAdjudicado: 4_200_000,
      propuestasRecibidas: 3,
      motivoDesierta: null,
    },
  ],
  anuncios: [
    {
      id: 'a1',
      tipo: 'ARRIENDO',
      tipoUnidad: 'APARTAMENTO',
      titulo: 'Apartamento con vista a la montaña',
      descripcion: 'Tres habitaciones, cocina abierta y balcón con buena luz.',
      precio: 2_300_000,
      areaM2: 78.5,
      habitaciones: 3,
      banos: 2,
      parqueaderos: 1,
      contactoNombre: 'Contacto registrado',
      telefono: '3001234567',
      correo: null,
      fotos: [
        { id: 'af1', descripcion: 'Sala comedor' },
        { id: 'af2', descripcion: 'Balcón' },
      ],
    },
    {
      id: 'a2',
      tipo: 'VENTA',
      tipoUnidad: 'CASA',
      titulo: 'Casa esquinera con patio',
      descripcion: 'Casa de dos pisos con patio y terraza.',
      precio: 650_000_000,
      areaM2: null,
      habitaciones: 1,
      banos: null,
      parqueaderos: null,
      contactoNombre: 'Otro contacto',
      telefono: null,
      correo: 'venta@pruebas.example.com',
      fotos: [],
    },
  ],
  logoVersion: 'a1b2c3d4e5f6a7b8',
  horarioAtencion: ['Lunes a viernes: 8:00 a. m. a 5:00 p. m.', 'Sábados: 9:00 a. m. a 12:00 m.'],
  sector: 'A dos cuadras del parque principal, con colegios y transporte cerca.',
  documentos: [{ id: 'd1', titulo: 'Manual de convivencia 2026', categoria: 'MANUAL_CONVIVENCIA' }],
  colorPrincipal: '#1565c0',
  bannerVersion: 'b1c2d3e4f5a6b7c8',
};

/** PNG de 1×1 para responder las fotos. */
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=',
  'base64',
);

async function abrir(page: Page, vitrina: VitrinaPublica | null): Promise<void> {
  await page.route('**/config.json', (r) =>
    r.fulfill({ json: { portalUrl: 'https://portal.pruebas.example.com' } }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}`, (r) =>
    vitrina
      ? r.fulfill({ json: vitrina })
      : r.fulfill({
          status: 404,
          json: { codigo: 'VITRINA_NO_ENCONTRADA', mensaje: 'No existe' },
        }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}/logo?v=*`, (r) =>
    r.fulfill({ body: PNG, contentType: 'image/png' }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}/banner?v=*`, (r) =>
    r.fulfill({ body: PNG, contentType: 'image/png' }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}/fotos/*`, (r) =>
    r.fulfill({ body: PNG, contentType: 'image/png' }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}/anuncios/*/fotos/*`, (r) =>
    r.fulfill({ body: PNG, contentType: 'image/png' }),
  );
  await page.goto(`/c/${DIRECCION}`);
}

test('muestra lo que el conjunto publicó', async ({ page }) => {
  await abrir(page, VITRINA);
  await expect(page.getByRole('heading', { level: 1, name: VITRINA.nombre })).toBeVisible();
  await expect(page).toHaveTitle(`${VITRINA.nombre} · ${VITRINA.ciudad}`);
  await expect(page.getByText(VITRINA.direccion!).first()).toBeVisible();
  await expect(page.getByRole('link', { name: 'Ver en el mapa' })).toHaveAttribute(
    'href',
    /google\.com\/maps/,
  );
  await expect(page.getByRole('img', { name: 'Fachada principal' })).toBeVisible();
  // El logo encabeza la página, con su versión en el enlace para no quedar en caché.
  await expect(page.getByRole('img', { name: `Logo de ${VITRINA.nombre}` })).toHaveAttribute(
    'src',
    /\/logo\?v=a1b2c3d4e5f6a7b8$/,
  );
  const servicios = page.getByRole('region', { name: 'Lo que ofrece el conjunto' });
  for (const s of VITRINA.servicios) {
    await expect(servicios.getByRole('listitem').filter({ hasText: s })).toBeVisible();
  }
  const empleos = page.getByRole('region', { name: 'Trabaja con nosotros' });
  await expect(empleos.getByRole('heading', { name: 'Auxiliar de mantenimiento' })).toBeVisible();
  await expect(empleos.getByText('$1.800.000')).toBeVisible();
  await expect(empleos.getByText('Término indefinido')).toBeVisible();
  const licitaciones = page.getByRole('region', { name: 'Licitaciones' });
  await expect(licitaciones.getByText('Recibe propuestas', { exact: true })).toBeVisible();
  await expect(licitaciones.getByText('Ascensores Andinos S.A.S.')).toBeVisible();
  await expect(licitaciones.getByText('$4.200.000 · 3 propuestas')).toBeVisible();
  const anuncios = page.getByRole('region', { name: 'Arriendos y ventas' });
  await expect(page.getByRole('link', { name: 'Arriendos y ventas' })).toHaveAttribute(
    'href',
    '#arriendos',
  );
  await expect(anuncios.getByRole('img', { name: 'Sala comedor' })).toHaveAttribute(
    'src',
    /\/anuncios\/a1\/fotos\/af1$/,
  );
  await expect(anuncios.getByText('$2.300.000 al mes')).toBeVisible();
  await expect(
    anuncios.getByText('Apartamento · 3 habitaciones · 2 baños · 1 parqueadero · 78,5 m²'),
  ).toBeVisible();
  await expect(anuncios.getByRole('link', { name: '3001234567' })).toHaveAttribute(
    'href',
    'tel:3001234567',
  );
  await expect(anuncios.getByText('$650.000.000', { exact: true })).toBeVisible();
  await expect(anuncios.getByText('Casa · 1 habitación')).toBeVisible();
  await expect(anuncios.getByRole('link', { name: 'Escribir' })).toHaveAttribute(
    'href',
    'mailto:venta@pruebas.example.com',
  );
  await expect(page.getByRole('link', { name: 'Registrarme como proveedor' })).toHaveAttribute(
    'href',
    `/c/${DIRECCION}/proveedores`,
  );
  await expect(page.getByRole('link', { name: VITRINA.correoContacto! })).toHaveAttribute(
    'href',
    `mailto:${VITRINA.correoContacto}`,
  );

  const sector = page.getByRole('region', { name: 'Ubicación y sector' });
  await expect(sector.getByText(VITRINA.sector)).toBeVisible();
  await expect(sector.getByRole('link', { name: 'Abrir el mapa' })).toHaveAttribute(
    'href',
    /google\.com\/maps/,
  );
  const contacto = page.getByRole('region', { name: 'Contacto de la administración' });
  await expect(contacto.getByRole('heading', { name: 'Horario de atención' })).toBeVisible();
  for (const h of VITRINA.horarioAtencion) {
    await expect(contacto.getByRole('listitem').filter({ hasText: h })).toBeVisible();
  }
  await expect(page.getByRole('link', { name: 'Documentos', exact: true })).toHaveAttribute(
    'href',
    '#documentos',
  );
  await expect(
    page
      .getByRole('region', { name: 'Documentos del conjunto' })
      .getByRole('link', { name: 'Manual de convivencia 2026' }),
  ).toHaveAttribute('href', `/api/v1/publico/conjuntos/${DIRECCION}/documentos/d1`);

  // La portada va de fondo en el encabezado, con su versión en el enlace.
  const heroe = page.locator('.tc-pc-heroe');
  await expect(heroe).toHaveClass(/tc-pc-con-portada/);
  await expect(heroe).toHaveCSS(
    'background-image',
    new RegExp(`/api/v1/publico/conjuntos/${DIRECCION}/banner\\?v=b1c2d3e4f5a6b7c8`),
  );

  // El color que eligió la administración tiñe la página y la barra del navegador.
  const pagina = page.locator('tc-pagina-conjunto');
  await expect(pagina).toHaveClass(/tc-tema-conjunto/);
  await expect(pagina).toHaveCSS('--tc-semilla', '#1565c0');
  await expect(page.locator('meta[name="theme-color"]').first()).toHaveAttribute(
    'content',
    '#1565c0',
  );
});

test('muestra el lema, el WhatsApp, los datos del conjunto y la foto de portada elegida', async ({
  page,
}) => {
  await abrir(page, {
    ...VITRINA,
    lema: 'Vivir cerca de la montaña',
    whatsappContacto: '573001234567',
    anioConstruccion: 2008,
    totalViviendas: 1240,
    fotoPortadaId: 'f3',
  });
  const heroe = page.getByRole('region', { name: VITRINA.nombre });
  await expect(heroe.getByText('Vivir cerca de la montaña')).toBeVisible();
  const datos = heroe.getByRole('list', { name: 'Datos del conjunto' });
  await expect(datos.getByText('Construido en 2008')).toBeVisible();
  await expect(datos.getByText('1.240 viviendas')).toBeVisible();
  // El botón abre el chat con la administración y un saludo ya escrito.
  const mensaje = encodeURIComponent(
    `Hola, vi la página de ${VITRINA.nombre} y quiero más información.`,
  );
  await expect(heroe.getByRole('link', { name: 'Escribir por WhatsApp' })).toHaveAttribute(
    'href',
    `https://wa.me/573001234567?text=${mensaje}`,
  );
  const contacto = page.getByRole('region', { name: 'Contacto de la administración' });
  await expect(contacto.getByRole('link', { name: 'WhatsApp +57 300 123 4567' })).toHaveAttribute(
    'target',
    '_blank',
  );
  // La portada es la foto elegida (no la primera) y abre la galería en esa foto.
  const portada = heroe.getByRole('button', { name: 'Ampliar galería de fotos del conjunto' });
  await expect(portada.locator('img')).toHaveAttribute('src', /\/fotos\/f3$/);
  await portada.click();
  await expect(page.getByRole('dialog', { name: 'Visor de fotos' })).toContainText('Foto 3 de 3');
});

test('sin datos opcionales no muestra lema, WhatsApp ni cifras inventadas', async ({ page }) => {
  await abrir(page, VITRINA);
  const heroe = page.getByRole('region', { name: VITRINA.nombre });
  await expect(heroe.getByRole('list', { name: 'Datos del conjunto' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: /WhatsApp/ })).toHaveCount(0);
  await expect(page.locator('.tc-pc-eslogan')).toHaveCount(0);
  // Sin foto elegida, va la primera de la galería.
  await expect(
    heroe.getByRole('button', { name: 'Ampliar galería de fotos del conjunto' }).locator('img'),
  ).toHaveAttribute('src', /\/fotos\/f1$/);
});

test('sin dirección publicada no ofrece el mapa', async ({ page }) => {
  await abrir(page, {
    ...VITRINA,
    direccion: null,
    vacantes: [],
    fotos: [],
    licitaciones: [],
    anuncios: [],
    sector: '',
    documentos: [],
    colorPrincipal: null,
    bannerVersion: null,
  });
  await expect(page.locator('tc-pagina-conjunto')).not.toHaveClass(/tc-tema-conjunto/);
  await expect(page.locator('.tc-pc-heroe')).not.toHaveClass(/tc-pc-con-portada/);
  await expect(page.getByText(VITRINA.ciudad)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Ver en el mapa' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Trabaja con nosotros' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Empleos' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Licitaciones' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Arriendos y ventas' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Proveedores' })).toBeVisible();
});

test('una dirección que no existe lo dice sin más detalle', async ({ page }) => {
  await abrir(page, null);
  await expect(
    page.getByRole('heading', { level: 1, name: 'Esta página no está disponible' }),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: 'Conoce tuCasa' })).toBeVisible();
});

for (const ancho of [1280, 375]) {
  test(`la página del conjunto queda alineada y sin desborde a ${ancho} px`, async ({ page }) => {
    await page.setViewportSize({ width: ancho, height: 900 });
    await abrir(page, VITRINA);
    await expect(page.getByRole('heading', { name: 'Trabaja con nosotros' })).toBeVisible();
    const problemas = await page.evaluate(() => {
      const fallas: string[] = [];
      if (document.documentElement.scrollWidth > window.innerWidth) {
        fallas.push('desborde horizontal');
      }
      // Los títulos de todas las secciones empiezan en el mismo borde.
      const izquierdas = Array.from(
        document.querySelectorAll('.tc-pc-titulo, .tc-pc-subtitulo'),
      ).map((h) => Math.round(h.getBoundingClientRect().left));
      if (new Set(izquierdas).size > 1)
        fallas.push(`títulos desalineados: ${izquierdas.join(', ')}`);
      // Las fotos y las vacantes de una misma fila miden lo mismo.
      for (const selector of [
        '.tc-pc-fotos > li',
        '.tc-pc-vacantes > li',
        '.tc-pc-anuncios > li',
      ]) {
        const filas = new Map<number, number[]>();
        for (const t of Array.from(document.querySelectorAll(selector))) {
          const caja = t.getBoundingClientRect();
          const fila = Math.round(caja.top);
          filas.set(fila, [...(filas.get(fila) ?? []), caja.height]);
        }
        for (const altos of filas.values()) {
          if (Math.max(...altos) - Math.min(...altos) > 1)
            fallas.push(`${selector} de distinta altura`);
        }
      }
      return fallas;
    });
    expect(problemas).toEqual([]);
  });
}
