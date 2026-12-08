import { expect, test } from '@playwright/test';
import { Escenario, perfil } from './soporte/escenario';

for (const ancho of [1280, 375]) {
  test(`la marca de agua con la versión se ve abajo sin tapar clics ni desbordar a ${ancho} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: ancho, height: 800 });
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/push/cobertura', () => ({ total: 0, conPush: 0 }));
    await e.iniciar('/inicio');
    const marca = page.getByTitle('Versión del portal');
    // En `ng serve` no hay versión compilada.
    await expect(marca).toHaveText('tuCasa local');
    const caja = (await marca.boundingBox())!;
    expect(caja.y + caja.height).toBeLessThanOrEqual(800);
    expect(caja.x + caja.width).toBeLessThanOrEqual(ancho);
    expect(await marca.evaluate((m) => getComputedStyle(m).pointerEvents)).toBe('none');
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
  });
}
