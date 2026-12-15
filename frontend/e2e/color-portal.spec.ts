import { expect, test } from '@playwright/test';
import { CONJUNTO_ID, Escenario, perfil } from './soporte/escenario';

/** El color de la página pública como acento del portal, si la administración lo activó. */

function conjunto(colorPrincipal: string | null, usarColorEnPortal: boolean): object {
  return {
    id: CONJUNTO_ID,
    nombre: 'Conjunto de pruebas E2E',
    nit: '900000000',
    direccion: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    telefono: null,
    emailAdministracion: null,
    etapa: 'EN_OPERACION',
    activo: true,
    colorPrincipal,
    usarColorEnPortal,
  };
}

test('el portal del residente toma el color del conjunto, ajustado para que se lea', async ({
  page,
}) => {
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  // Un amarillo vivo no se lee sobre blanco: el portal usa un tono más oscuro del mismo color.
  e.en('GET', '/conjunto', () => conjunto('#ffeb3b', true));
  await e.iniciar('/inicio');
  const raiz = page.locator('html');
  await expect(raiz).toHaveAttribute('data-color-conjunto', '#ffeb3b');
  const primario = await page.evaluate(() => {
    const prueba = document.createElement('span');
    prueba.style.color = 'var(--mat-sys-primary)';
    document.body.append(prueba);
    const color = getComputedStyle(prueba).color;
    prueba.remove();
    return color;
  });
  expect(primario).not.toBe('rgb(255, 235, 59)');
  // Luminancia relativa baja: contraste AA con el blanco.
  const [r, g, b] = (primario.match(/\d+/g) ?? []).slice(0, 3).map((c) => {
    const v = Number(c) / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  const luminancia = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  expect(1.05 / (luminancia + 0.05)).toBeGreaterThanOrEqual(4.5);
});

test('sin activarlo, el portal conserva el verde de tuCasa', async ({ page }) => {
  const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
  e.en('GET', '/conjunto', () => conjunto('#1565c0', false));
  await e.iniciar('/inicio');
  await expect(page.getByRole('heading', { name: 'Novedades del conjunto' })).toBeVisible();
  const raiz = page.locator('html');
  await expect(raiz).not.toHaveAttribute('data-color-conjunto', /.*/);
  expect(await raiz.evaluate((h) => h.style.getPropertyValue('--mat-sys-primary'))).toBe('');
});
