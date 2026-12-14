import { expect, test } from '@playwright/test';
import { Escenario, perfil } from './soporte/escenario';

/**
 * Contraste WCAG 2.2 de los pares de colores del tema, medido con los colores ya resueltos en
 * el navegador (los tokens usan `light-dark()` y `color-mix()`). Texto: 4,5:1. Bordes, barras e
 * íconos: 3:1. Cada fila: [nombre, primer plano, fondo, mínimo].
 */
const PARES: [string, string, string, number][] = [
  ['Texto / fondo del contenido', '--mat-sys-on-surface', '--mat-sys-surface-container-low', 4.5],
  [
    'Texto secundario / contenido',
    '--mat-sys-on-surface-variant',
    '--mat-sys-surface-container-low',
    4.5,
  ],
  [
    'Texto secundario / tarjeta',
    '--mat-sys-on-surface-variant',
    '--mat-sys-surface-container-lowest',
    4.5,
  ],
  [
    'Primario (enlaces, títulos) / contenido',
    '--mat-sys-primary',
    '--mat-sys-surface-container-low',
    4.5,
  ],
  ['Primario / tarjeta', '--mat-sys-primary', '--mat-sys-surface-container-lowest', 4.5],
  ['Botón relleno: texto / fondo', '--mat-sys-on-primary', '--mat-sys-primary', 4.5],
  [
    'Contenedor primario (menú activo)',
    '--mat-sys-on-primary-container',
    '--mat-sys-primary-container',
    4.5,
  ],
  [
    'Contenedor secundario (avisos)',
    '--mat-sys-on-secondary-container',
    '--mat-sys-secondary-container',
    4.5,
  ],
  [
    'Contenedor terciario (alertas)',
    '--mat-sys-on-tertiary-container',
    '--mat-sys-tertiary-container',
    4.5,
  ],
  ['Error / contenido', '--mat-sys-error', '--mat-sys-surface-container-low', 4.5],
  ['Error / tarjeta', '--mat-sys-error', '--mat-sys-surface-container-lowest', 4.5],
  ['Contenedor de error', '--mat-sys-on-error-container', '--mat-sys-error-container', 4.5],
  [
    'Detalle del gráfico (superficie inversa)',
    '--mat-sys-inverse-on-surface',
    '--mat-sys-inverse-surface',
    4.5,
  ],
  ['Barra superior: texto / fondo', '--tc-barra-tinta', '--tc-barra-fondo', 4.5],
  ['Menú lateral: texto / fondo', '--mat-sys-on-surface', '--mat-sys-surface', 4.5],
  ['Selección (botón elegido, menú activo)', '--tc-seleccion-tinta', '--tc-seleccion', 4.5],
  [
    'Borde de campo / contenido (no texto)',
    '--mat-sys-outline',
    '--mat-sys-surface-container-low',
    3,
  ],
  [
    'Barra residentes / contenido (no texto)',
    '--mat-sys-primary',
    '--mat-sys-surface-container-low',
    3,
  ],
  [
    'Barra visitantes / contenido (no texto)',
    '--mat-sys-tertiary',
    '--mat-sys-surface-container-low',
    3,
  ],
  ...['general', 'hogar', 'operacion', 'comunidad', 'administracion', 'finanzas', 'control'].map(
    (g) =>
      [
        'Grupo ' + g + ': ícono / pastilla',
        '--tc-grupo-' + g + '-tinta',
        '--tc-grupo-' + g + '-fondo',
        3,
      ] as [string, string, string, number],
  ),
];

for (const esquema of ['dark', 'light'] as const) {
  test(`los colores del tema ${esquema === 'dark' ? 'oscuro' : 'claro'} cumplen el contraste WCAG AA`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme: esquema });
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/push/cobertura', () => ({ total: 1, conPush: 1 }));
    await e.iniciar('/inicio');
    await page.locator('.tc-barra').waitFor();
    const filas = await page.evaluate((pares) => {
      const barra = document.querySelector('.tc-barra')!;
      const leer = (token: string): number[] => {
        const p = document.createElement('span');
        p.style.color = 'var(' + token + ')';
        (token.startsWith('--tc-barra') ? barra : document.body).append(p);
        const c = getComputedStyle(p).color;
        p.remove();
        const cv = document.createElement('canvas').getContext('2d')!;
        cv.fillStyle = c;
        cv.fillRect(0, 0, 1, 1);
        return Array.from(cv.getImageData(0, 0, 1, 1).data);
      };
      const lum = ([r, g, b]: number[]) => {
        const f = (v: number) => {
          v /= 255;
          return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
      };
      return pares.map(([nombre, a, b, min]) => {
        const la = lum(leer(a)),
          lb = lum(leer(b));
        const r = (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
        return { nombre, razon: Math.round(r * 100) / 100, minimo: min, ok: r >= min };
      });
    }, PARES);
    expect(filas.filter((f) => !f.ok)).toEqual([]);

    // Verifica el contraste real pintado en el lienzo de contenido, el menú lateral oscuro y la
    // barra superior: evita regresiones si cambia el fondo heredado de algún contenedor.
    const superficies = await page.evaluate(() => {
      const aRgb = (c: string): number[] => {
        const cv = document.createElement('canvas').getContext('2d')!;
        cv.fillStyle = c;
        cv.fillRect(0, 0, 1, 1);
        return Array.from(cv.getImageData(0, 0, 1, 1).data);
      };
      const lum = ([r, g, b]: number[]) => {
        const f = (v: number) => {
          v /= 255;
          return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
      };
      const medir = (nombre: string, fgColor: string, bgColor: string) => {
        const la = lum(aRgb(fgColor)),
          lb = lum(aRgb(bgColor));
        const razon = Math.round(((Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05)) * 100) / 100;
        return { nombre, fgColor, bgColor, razon, ok: razon >= 4.5 };
      };
      const contenido = document.querySelector('mat-sidenav-content')!;
      const h1 = document.querySelector('main h1');
      const menuItem = document.querySelector('.mat-drawer a[mat-list-item] .mdc-list-item__primary-text');
      const drawer = document.querySelector('.mat-drawer')!;
      const salida = [
        medir('Lienzo contenido', getComputedStyle(contenido).color, getComputedStyle(contenido).backgroundColor),
      ];
      if (h1) {
        // Si el h1 está dentro de .tc-bienvenida usa su propio fondo; si no, el del lienzo.
        const contenedorTitulo = h1.closest('.tc-bienvenida') ?? contenido;
        const bgTitulo = getComputedStyle(contenedorTitulo).backgroundColor;
        if (bgTitulo && bgTitulo !== 'rgba(0, 0, 0, 0)') {
          salida.push(medir('Título principal', getComputedStyle(h1).color, bgTitulo));
        }
      }
      if (menuItem) {
        salida.push(
          medir('Ítem menú lateral', getComputedStyle(menuItem).color, getComputedStyle(drawer).backgroundColor),
        );
      }
      return salida;
    });
    expect(superficies.filter((s) => !s.ok)).toEqual([]);
  });
}
