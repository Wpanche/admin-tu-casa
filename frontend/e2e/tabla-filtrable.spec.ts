import { expect, test } from '@playwright/test';
import type { Unidad } from '../src/app/core/api/tipos';
import { Escenario, perfil } from './soporte/escenario';

/** Búsqueda, filtros por columna y orden compartidos por las tablas (aquí, la de unidades). */

const ID = (n: number) => `00000000-0000-4000-8000-0000000061${String(n).padStart(2, '0')}`;

const UNIDADES: Unidad[] = [
  { id: ID(1), torreBloque: 'Torre 1', numero: '101', tipo: 'APARTAMENTO', coeficiente: '2.5000', activa: true },
  { id: ID(2), torreBloque: 'Torre 1', numero: '102', tipo: 'APARTAMENTO', coeficiente: '2.2500', activa: true },
  { id: ID(3), torreBloque: 'Torre 2', numero: '101', tipo: 'APARTAMENTO', coeficiente: '10.0000', activa: true },
  { id: ID(4), torreBloque: 'Locales', numero: 'L1', tipo: 'LOCAL', coeficiente: '2.5000', activa: true },
];

test('la tabla de unidades se busca, se filtra por columna y se ordena', async ({ page }) => {
  await new Escenario(page, perfil('Admin', ['ADMIN']))
    .en('GET', '/unidades', () => UNIDADES)
    .iniciar('/unidades');
  const filas = page.locator('tr[mat-row]');
  await expect(filas).toHaveCount(4);
  await expect(page.getByRole('status').filter({ hasText: '4 filas' })).toBeVisible();

  // Búsqueda por palabras en todas las columnas.
  await page.getByLabel('Buscar unidad').fill('torre');
  await expect(filas).toHaveCount(3);
  await expect(page.getByText('3 de 4 filas')).toBeVisible();
  await page.getByRole('button', { name: 'Borrar la búsqueda' }).click();
  await expect(filas).toHaveCount(4);

  // Filtro por valores de la columna Tipo, como en Excel.
  await page.getByRole('button', { name: 'Filtrar Tipo' }).click();
  await expect(page.getByRole('checkbox', { name: 'Apartamento (3)' })).toBeChecked();
  await expect(page.getByRole('checkbox', { name: '(Todas)' })).toBeChecked();
  await page.getByRole('checkbox', { name: 'Apartamento (3)' }).uncheck();
  await page.getByRole('button', { name: 'Aplicar' }).click();
  await expect(filas).toHaveCount(1);
  await expect(filas.first()).toContainText('L1');
  const chip = page.getByRole('button', { name: 'Quitar filtro Tipo: Local' });
  await expect(chip).toBeVisible();
  await expect(page.getByRole('button', { name: 'Filtrar Tipo (filtro activo)' })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('filtro-tipo.png') });
  await chip.click();
  await expect(filas).toHaveCount(4);

  // Filtro de texto en Número.
  await page.getByRole('button', { name: 'Filtrar Número' }).click();
  await page.getByLabel('Número contiene').fill('101');
  await page.getByLabel('Número contiene').press('Enter');
  await expect(filas).toHaveCount(2);
  await page.getByRole('button', { name: 'Limpiar filtros' }).click();
  await expect(filas).toHaveCount(4);

  // Orden numérico del coeficiente (10 va después de 2,5) con aria-sort en el encabezado.
  const coeficiente = page.getByRole('columnheader', { name: /Coeficiente/ });
  await coeficiente.getByRole('button', { name: 'Ordenar por Coeficiente' }).click();
  await expect(coeficiente).toHaveAttribute('aria-sort', 'ascending');
  await expect(filas.last()).toContainText('10,00 %');
  await coeficiente.getByRole('button', { name: 'Ordenar por Coeficiente' }).click();
  await expect(coeficiente).toHaveAttribute('aria-sort', 'descending');
  await expect(filas.first()).toContainText('10,00 %');

  // Sin coincidencias: aviso y la tabla vacía.
  await page.getByLabel('Buscar unidad').fill('torre 9');
  await expect(page.getByText('Ninguna fila coincide con la búsqueda o los filtros.')).toBeVisible();
});

test('con muchas filas se desplaza solo la tabla, no la página', async ({ page }) => {
  const muchas: Unidad[] = Array.from({ length: 60 }, (_, i) => ({
    id: `00000000-0000-4000-8000-${String(620000000000 + i)}`,
    torreBloque: `Torre ${1 + Math.floor(i / 20)}`,
    numero: String(101 + i),
    tipo: 'APARTAMENTO',
    coeficiente: '1.0000',
    activa: true,
  }));
  for (const alto of [720, 1100]) {
    await page.setViewportSize({ width: 1280, height: alto });
    await new Escenario(page, perfil('Admin', ['ADMIN'])).en('GET', '/unidades', () => muchas).iniciar('/unidades');
    await expect(page.locator('tr[mat-row]')).toHaveCount(60);
    await expect
      .poll(() =>
        page.evaluate(() => {
          const pagina = document.querySelector('mat-sidenav-content')!;
          const tabla = document.querySelector('.tc-tabla-contenedor')!;
          return {
            paginaSeDesplaza: pagina.scrollHeight > pagina.clientHeight + 1,
            tablaSeDesplaza: tabla.scrollHeight > tabla.clientHeight + 1,
          };
        }),
      )
      .toEqual({ paginaSeDesplaza: false, tablaSeDesplaza: true });
  }
});
