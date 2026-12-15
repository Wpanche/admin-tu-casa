import { expect, type Page, test } from '@playwright/test';
import type { Cotizacion, TarifaPublica } from '../../projects/landing/src/app/tipos';
import { PUERTO_LANDING } from '../../playwright.config';

/**
 * La página de venta es una app aparte. Pide /config.json y /api/v1/publico/* a su propio
 * origen (la distribución de CloudFront los reenvía); aquí se responden dentro de la prueba.
 */
test.use({ baseURL: `http://localhost:${PUERTO_LANDING}` });

const PORTAL = 'https://portal.pruebas.example.com';

/** Tarifa que la prueba registra como si la hubiera guardado el súper administrador. */
const TARIFA: TarifaPublica = {
  plan: {
    nombre: 'Tarifa registrada en la prueba',
    vigenteDesde: '2026-01-01',
    valorMinimoMensual: 90_000,
    descuentoPagoAnualPct: '15',
    diasPrueba: 30,
    tramos: [
      { viviendasDesde: 1, viviendasHasta: 100, valorPorVivienda: 1_400 },
      { viviendasDesde: 101, viviendasHasta: null, valorPorVivienda: 1_100 },
    ],
  },
  contacto: {
    nombre: 'Empresa registrada en la prueba',
    ciudad: 'Ciudad registrada',
    telefono: '6015550000',
    email: 'ventas@pruebas.example.com',
  },
};

function cotizacion(viviendas: number): Cotizacion {
  const mensual = 100 * 1_400 + (viviendas - 100) * 1_100;
  return {
    viviendas,
    mensual: {
      valorTotal: mensual,
      pasos: [
        { concepto: 'Viviendas 1 a 100: 100 × $1.400', valor: 140_000, negociado: false },
        {
          concepto: `Viviendas 101 a ${viviendas}: ${viviendas - 100} × $1.100`,
          valor: (viviendas - 100) * 1_100,
          negociado: false,
        },
      ],
    },
    anual: { valorTotal: Math.round(mensual * 12 * 0.85), pasos: [] },
  };
}

/** Abre la landing con la tarifa dada y devuelve las cotizaciones que pidió. */
async function abrir(page: Page, tarifa: TarifaPublica): Promise<number[]> {
  const pedidas: number[] = [];
  await page.route('**/config.json', (r) => r.fulfill({ json: { portalUrl: PORTAL } }));
  await page.route('**/api/v1/publico/tarifa', (r) => r.fulfill({ json: tarifa }));
  await page.route('**/api/v1/publico/tarifa/cotizacion?*', (r) => {
    const viviendas = Number(new URL(r.request().url()).searchParams.get('viviendas'));
    pedidas.push(viviendas);
    return r.fulfill({ json: cotizacion(viviendas) });
  });
  // El portal es otro sitio: la prueba no lo abre.
  await page.route(`${PORTAL}/**`, (r) => r.fulfill({ body: 'portal' }));
  await page.goto('/');
  return pedidas;
}

const PLANES = 'Un solo plan, todos los módulos';

test('el visitante ve los precios guardados, cotiza su conjunto y escribe a tuCasa', async ({
  page,
}) => {
  const pedidas = await abrir(page, TARIFA);
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    'administración de tu conjunto',
  );
  const planes = page.getByRole('region', { name: PLANES });
  await expect(planes.getByRole('row', { name: /1 a 100 \$1\.400/ })).toBeVisible();
  await expect(planes.getByRole('row', { name: /101 en adelante \$1\.100/ })).toBeVisible();
  await expect(planes.getByText('Valor mínimo mensual: $90.000.')).toBeVisible();
  await expect(planes.getByText('Pago anual con 15 % de descuento.')).toBeVisible();
  await expect(planes.getByText('30 días de prueba sin costo.')).toBeVisible();

  await planes.getByLabel('Cantidad de viviendas').fill('120');
  await expect(planes.getByText('$162.000')).toBeVisible();
  expect(pedidas).toContain(120);
  const quiero = planes.getByRole('link', { name: 'Quiero esta tarifa' });
  const correo = decodeURIComponent((await quiero.getAttribute('href')) ?? '');
  expect(correo).toContain('mailto:ventas@pruebas.example.com');
  expect(correo).toContain('120 viviendas');
  expect(correo).toContain('$162.000 al mes');

  await expect(page.getByRole('link', { name: '6015550000' })).toHaveAttribute(
    'href',
    'tel:6015550000',
  );
  await expect(page.getByRole('contentinfo')).toContainText('Empresa registrada en la prueba');
  // «Ingresar» lleva al portal, que vive en otro dominio.
  await expect(page.getByRole('link', { name: 'Ingresar', exact: true })).toHaveAttribute(
    'href',
    PORTAL,
  );
});

test('ofrece WhatsApp, la agenda de demostraciones y las cifras públicas si vienen', async ({
  page,
}) => {
  await abrir(page, {
    ...TARIFA,
    contacto: {
      ...TARIFA.contacto!,
      whatsapp: '573001234567',
      urlDemo: 'https://agenda.pruebas.example.com/demo',
    },
    resumenPlataforma: { conjuntosActivos: 12, viviendasGestionadas: 3450 },
  });
  const heroe = page.getByRole('region', { name: /administración de tu conjunto/ });
  await expect(heroe.getByRole('link', { name: 'Agenda una demostración' })).toHaveAttribute(
    'href',
    'https://agenda.pruebas.example.com/demo',
  );
  // Con agenda en línea, el botón de correo del encabezado se reemplaza.
  await expect(heroe.getByRole('link', { name: 'Solicita una demostración' })).toHaveCount(0);
  await expect(heroe.getByRole('link', { name: 'Escríbenos por WhatsApp' })).toHaveAttribute(
    'href',
    `https://wa.me/573001234567?text=${encodeURIComponent('Hola, quiero conocer tuCasa para mi conjunto.')}`,
  );
  await expect(heroe.getByText('3.450')).toBeVisible();
  await expect(heroe.getByText('ya se administran con tuCasa')).toBeVisible();

  // Si ya cotizó, el mensaje de WhatsApp dice cuántas viviendas tiene el conjunto.
  const planes = page.getByRole('region', { name: PLANES });
  await planes.getByLabel('Cantidad de viviendas').fill('120');
  await expect(planes.getByText('$162.000')).toBeVisible();
  const contacto = page.getByRole('region', { name: 'Hablemos de tu conjunto' });
  await expect(contacto.getByRole('link', { name: 'WhatsApp +57 300 123 4567' })).toHaveAttribute(
    'href',
    /de%20120%20viviendas/,
  );
  await expect(contacto.getByRole('link', { name: 'Agenda una demostración' })).toBeVisible();
});

test('sin WhatsApp, agenda ni cifras públicas no muestra esos botones', async ({ page }) => {
  await abrir(page, TARIFA);
  await expect(page.getByRole('link', { name: 'Solicita una demostración' })).toBeVisible();
  await expect(page.getByRole('link', { name: /WhatsApp/ })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Agenda una demostración' })).toHaveCount(0);
  await expect(page.getByText('ya se administran con tuCasa')).toHaveCount(0);
});

test('sin tarifa publicada la página no muestra precios', async ({ page }) => {
  await abrir(page, { plan: null, contacto: null });
  await expect(page.getByText('Estamos preparando los planes.')).toBeVisible();
  await expect(page.getByText(/\$\d/)).toHaveCount(0);
  await expect(page.getByLabel('Cantidad de viviendas')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Solicita una demostración' })).toHaveCount(0);
});

for (const ancho of [1280, 375]) {
  test(`la página de venta queda alineada y sin desborde a ${ancho} px`, async ({ page }) => {
    await page.setViewportSize({ width: ancho, height: 900 });
    await abrir(page, TARIFA);
    const planes = page.getByRole('region', { name: PLANES });
    await planes.getByLabel('Cantidad de viviendas').fill('120');
    await expect(planes.getByText('$162.000')).toBeVisible();
    const problemas = await page.evaluate(() => {
      const fallas: string[] = [];
      if (document.documentElement.scrollWidth > window.innerWidth) {
        fallas.push('desborde horizontal');
      }
      // Las tarjetas de módulos de una misma fila miden lo mismo.
      const filas = new Map<number, number[]>();
      for (const t of Array.from(document.querySelectorAll('.tc-landing-modulo'))) {
        const caja = t.getBoundingClientRect();
        const fila = Math.round(caja.top);
        filas.set(fila, [...(filas.get(fila) ?? []), caja.height]);
      }
      for (const altos of filas.values()) {
        if (Math.max(...altos) - Math.min(...altos) > 1) fallas.push('tarjetas de distinta altura');
      }
      // Cada cifra del cálculo empieza en el mismo borde que su etiqueta.
      for (const grupo of Array.from(document.querySelectorAll('.tc-landing-total > div'))) {
        const dt = grupo.querySelector('dt')!.getBoundingClientRect();
        const texto = document.createRange();
        texto.selectNodeContents(grupo.querySelector('dd')!);
        if (Math.abs(texto.getBoundingClientRect().left - dt.left) > 1) {
          fallas.push('cifra desalineada de su etiqueta');
        }
      }
      // Los títulos de todas las secciones empiezan en el mismo borde.
      const izquierdas = Array.from(
        document.querySelectorAll('.tc-landing-titulo, .tc-landing-subtitulo'),
      ).map((h) => Math.round(h.getBoundingClientRect().left));
      if (new Set(izquierdas).size > 1)
        fallas.push(`títulos desalineados: ${izquierdas.join(', ')}`);
      return fallas;
    });
    expect(problemas).toEqual([]);
  });
}
