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
  });
}
