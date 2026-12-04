import { expect, type Page, test } from '@playwright/test';
import { Escenario, perfil } from './soporte/escenario';

/**
 * En cada fila (flex) que tiene un campo de Material como hijo directo, los botones, casillas
 * y grupos de botones de la misma línea deben quedar centrados con la caja del campo (no con
 * el campo más su espacio de ayuda). Devuelve los controles desalineados más de 1 px.
 */
async function desalineados(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const filas = Array.from(document.querySelectorAll<HTMLElement>('main *')).filter((el) => {
      const estilo = getComputedStyle(el);
      return (
        estilo.display.endsWith('flex') &&
        !estilo.flexDirection.startsWith('column') &&
        Array.from(el.children).some((h) => h.classList.contains('mat-mdc-form-field'))
      );
    });
    const problemas: string[] = [];
    for (const fila of filas) {
      const cajas = Array.from(fila.children)
        .filter((h) => h.classList.contains('mat-mdc-form-field'))
        .map((c) => c.querySelector('.mat-mdc-text-field-wrapper')!.getBoundingClientRect());
      const controles = Array.from(fila.children).filter((h) =>
        h.matches(
          '.mat-mdc-button-base, .mat-mdc-checkbox, .mat-mdc-slide-toggle, .mat-button-toggle-group',
        ),
      );
      for (const control of controles) {
        const r = control.getBoundingClientRect();
        if (r.height === 0) continue;
        // La caja de campo de la misma línea (las filas pueden partirse en el celular).
        const caja = cajas.find((c) => r.top < c.bottom && r.bottom > c.top);
        if (!caja) continue;
        const diferencia = Math.abs(r.top + r.height / 2 - (caja.top + caja.height / 2));
        if (diferencia > 1) {
          problemas.push(
            `${(control.textContent ?? '').trim().slice(0, 30)}: ${diferencia.toFixed(1)} px`,
          );
        }
      }
    }
    return problemas;
  });
}

test.describe('Alineación de filas con campos', () => {
  for (const ancho of [1280, 375]) {
    test(`portería, PQRS, mantenimientos y reporte de parqueaderos a ${ancho} px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN', 'GUARD', 'RESIDENT']));
      e.en('GET', '/porteria/accesos', () => [])
        .en('GET', '/porteria/trasteos', () => [])
        .en('GET', '/pqrs', () => [])
        .en('GET', '/mantenimientos/activos', () => [])
        .en('GET', '/mantenimientos/planes', () => [])
        .en('GET', '/proveedores', () => [])
        .en('GET', '/polizas', () => [])
        .en('GET', '/contratos', () => [])
        .en('GET', '/parqueaderos/reportes/ocupacion', () => ({
          desde: '2026-11-05',
          hasta: '2026-12-04',
          usoPorHora: [],
          celdasMasUsadas: [],
          excesos: [],
        }));

      await e.iniciar('/porteria');
      await page.getByRole('button', { name: /Escanear QR/ }).waitFor();
      expect(await desalineados(page)).toEqual([]);

      for (const ruta of ['/pqrs', '/mantenimientos']) {
        await page.evaluate((r) => history.pushState({}, '', r), ruta);
        await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
        await page.locator('main .mat-mdc-form-field').first().waitFor();
        expect(await desalineados(page), ruta).toEqual([]);
      }

      await page.evaluate(() => history.pushState({}, '', '/admin/parqueaderos'));
      await page.evaluate(() => dispatchEvent(new PopStateEvent('popstate')));
      await page.getByRole('tab', { name: 'Reporte de ocupación' }).click();
      await page.getByRole('button', { name: 'Consultar' }).waitFor();
      expect(await desalineados(page), 'reporte de ocupación').toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`otros ingresos del presupuesto a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const anio = new Date().getFullYear();
      const ingresos = [{ nombre: 'Parqueadero de visitantes', valor: 2_400_000 }];
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', `/presupuestos/${anio}`, () => ({
        anio,
        borrador: {
          gastos: [],
          ingresos,
          totalGastos: 0,
          totalIngresos: 2_400_000,
          aRepartir: 0,
          cuotaMensual: 0,
          porcentajeFondo: '1.00',
          fondoMensual: 0,
        },
        borradorDifiere: true,
        versiones: [],
        cuotaVigente: 0,
      })).en('GET', `/presupuestos/${anio}/cuotas`, () => ({
        anio,
        cuotaMensual: 0,
        fondoMensual: 0,
        sumaCoeficientes: '100.0000',
        cuotas: [],
      }));
      await e.iniciar('/presupuesto');
      await page.getByRole('tab', { name: 'Borrador y aprobación' }).click();
      await page.getByLabel('Concepto').waitFor();
      expect(await desalineados(page)).toEqual([]);
    });
  }

  for (const ancho of [1280, 375]) {
    test(`enlaces de radicación de proveedores a ${ancho} px`, async ({ page }) => {
      await page.setViewportSize({ width: ancho, height: 900 });
      const e = new Escenario(page, perfil('Admin', ['ADMIN']));
      e.en('GET', '/radicados', () => [])
        .en('GET', '/proveedores', () => [])
        .en('GET', '/egresos/categorias', () => [])
        .en('GET', '/radicacion/enlaces', () => []);
      await e.iniciar('/radicacion');
      await page.getByRole('tab', { name: 'Enlaces de proveedores' }).click();
      await page.getByLabel('Días de vigencia').waitFor();
      expect(await desalineados(page)).toEqual([]);
    });
  }
});
