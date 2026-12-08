import { expect, type Page, test } from '@playwright/test';
import type { Cotizacion, TarifaPublica } from '../src/app/core/api/tipos';
import { Escenario, perfil } from './soporte/escenario';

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
  const anual = Math.round(mensual * 12 * 0.85);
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
    anual: { valorTotal: anual, pasos: [] },
  };
}

function escenario(page: Page, tarifa: TarifaPublica): Escenario {
  return new Escenario(page, perfil('Visitante', []))
    .en('GET', '/publico/tarifa', () => tarifa)
    .en('GET', '/publico/tarifa/cotizacion', (_p, q) => cotizacion(Number(q.get('viviendas'))));
}

test('el visitante ve los precios guardados, cotiza su conjunto y escribe a tuCasa', async ({
  page,
}) => {
  const e = escenario(page, TARIFA);
  await e.iniciarSinSesion('/');
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    'administración de tu conjunto',
  );
  const planes = page.getByRole('region', { name: 'Un solo plan, todos los módulos' });
  await expect(planes.getByRole('row', { name: /1 a 100 \$1\.400/ })).toBeVisible();
  await expect(planes.getByRole('row', { name: /101 en adelante \$1\.100/ })).toBeVisible();
  await expect(planes.getByText('Valor mínimo mensual: $90.000.')).toBeVisible();
  await expect(planes.getByText('Pago anual con 15 % de descuento.')).toBeVisible();
  await expect(planes.getByText('30 días de prueba sin costo.')).toBeVisible();

  await planes.getByLabel('Cantidad de viviendas').fill('120');
  await expect(planes.getByText('$162.000')).toBeVisible();
  expect(e.enviadas('GET', '/publico/tarifa/cotizacion').length).toBeGreaterThan(0);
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

  await page.getByRole('link', { name: 'Ingresar', exact: true }).click();
  await expect(page).toHaveURL(/\/auth\/login/);
});

test('sin tarifa publicada la página no muestra precios', async ({ page }) => {
  await escenario(page, { plan: null, contacto: null }).iniciarSinSesion('/');
  await expect(page.getByText('Estamos preparando los planes.')).toBeVisible();
  await expect(page.getByText(/\$\d/)).toHaveCount(0);
  await expect(page.getByLabel('Cantidad de viviendas')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Solicita una demostración' })).toHaveCount(0);
});

test('con sesión la raíz lleva al portal y la página sigue en /planes', async ({ page }) => {
  const e = escenario(page, TARIFA);
  e.en('GET', '/push/cobertura', () => ({ total: 0, conPush: 0 }));
  await e.iniciar('/');
  // La raíz no muestra la página de venta: el usuario sin roles termina en «sin acceso».
  await expect(page).toHaveURL(/\/sin-acceso$/);
  await expect(page.getByRole('region', { name: 'Un solo plan, todos los módulos' })).toHaveCount(
    0,
  );
  await page.goto('/planes');
  await expect(page.getByRole('region', { name: 'Un solo plan, todos los módulos' })).toBeVisible();
});

for (const ancho of [1280, 375]) {
  test(`la página de venta queda alineada y sin desborde a ${ancho} px`, async ({ page }) => {
    await page.setViewportSize({ width: ancho, height: 900 });
    await escenario(page, TARIFA).iniciarSinSesion('/');
    const planes = page.getByRole('region', { name: 'Un solo plan, todos los módulos' });
    await planes.getByLabel('Cantidad de viviendas').fill('120');
    await expect(planes.getByText('$162.000')).toBeVisible();
    const problemas = await page.evaluate(() => {
      const fallas: string[] = [];
      if (document.documentElement.scrollWidth > window.innerWidth)
        fallas.push('desborde horizontal');
      // Las tarjetas de módulos de una misma fila empiezan a la misma altura y miden lo mismo.
      const tarjetas = Array.from(document.querySelectorAll('.tc-landing-modulo')).map((t) =>
        t.getBoundingClientRect(),
      );
      const filas = new Map<number, DOMRect[]>();
      for (const t of tarjetas)
        filas.set(Math.round(t.top), [...(filas.get(Math.round(t.top)) ?? []), t]);
      for (const fila of filas.values()) {
        const altos = fila.map((t) => t.height);
        if (Math.max(...altos) - Math.min(...altos) > 1) fallas.push('tarjetas de distinta altura');
      }
      // Cada cifra del cálculo empieza en el mismo borde que su etiqueta.
      for (const grupo of Array.from(document.querySelectorAll('.tc-landing-total > div'))) {
        const dt = grupo.querySelector('dt')!.getBoundingClientRect();
        const dd = grupo.querySelector('dd')!.getBoundingClientRect();
        const texto = document.createRange();
        texto.selectNodeContents(grupo.querySelector('dd')!);
        if (Math.abs(texto.getBoundingClientRect().left - dt.left) > 1 || dd.left !== dt.left) {
          fallas.push('cifra desalineada de su etiqueta');
        }
      }
      // Bordes izquierdos de las secciones alineados con el título de la página.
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
