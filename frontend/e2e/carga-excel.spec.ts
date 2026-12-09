import { expect, test } from '@playwright/test';
import { API, Escenario, perfil } from './soporte/escenario';
import { abrirSeccion } from './soporte/configuracion';
import { configuracionConvivencia } from './soporte/datos';

const TIPO_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
// Un .xlsx empieza con la firma de un ZIP; el servidor de pruebas no lo abre.
const LIBRO = Buffer.from('PK\u0003\u0004 libro de pruebas');

function configuracionConParqueaderos() {
  const base = configuracionConvivencia();
  return {
    ...base,
    secciones: [
      ...base.secciones,
      {
        seccion: 'PARQUEADEROS' as const,
        parametros: [
          {
            parametro: 'parqueaderos.modalidad',
            etiqueta: 'Modalidad de parqueaderos',
            valor: 'COMUNAL',
            pendiente: false,
          },
        ],
      },
    ],
  };
}

test('las unidades se cargan con la plantilla de Excel', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', () => configuracionConParqueaderos())
    .en('GET', '/unidades', () => [])
    .en('GET', '/torres', () => [])
    .en('POST', '/unidades/importacion/vista-previa', () => ({
      valido: true,
      erroresGenerales: [],
      sumaActual: '0.0000',
      sumaProyectada: '100.0000',
      filas: [
        {
          linea: 2,
          torre: 'A',
          numero: '101',
          tipo: 'APARTAMENTO',
          coeficiente: '100',
          accion: 'CREAR',
          errores: [],
          unidadId: null,
        },
      ],
    }));
  await e.iniciar('/admin/configuracion?seccion=coeficientes');
  await page.route(`${API}/unidades/importacion/plantilla`, (route) =>
    route.fulfill({ status: 200, contentType: TIPO_XLSX, body: LIBRO }),
  );

  const pasos = page.locator('tc-importacion-unidades .tc-carga-pasos > li');
  await expect(pasos).toHaveCount(3);
  await expect(pasos.nth(0)).toContainText('Descarga la plantilla de Excel');

  const descarga = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar plantilla' }).click();
  expect((await descarga).suggestedFilename()).toBe('plantilla-unidades.xlsx');

  const campo = page.locator('tc-campo-archivo').filter({ hasText: 'Plantilla de unidades' });
  await expect(campo).toContainText('Formato: Excel o CSV');
  await page.getByLabel('Plantilla de unidades').setInputFiles({
    name: 'unidades.xlsx',
    mimeType: TIPO_XLSX,
    buffer: LIBRO,
  });
  await expect(page.getByText('Suma actual 0.0000 % → con el archivo 100.0000 %.')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'Nueva' })).toBeVisible();
  expect(e.llamadas.some((l) => l.ruta === '/unidades/importacion/vista-previa')).toBe(true);
});

test('las celdas se cargan con la plantilla de Excel de la modalidad', async ({ page }) => {
  const e = new Escenario(page, perfil('Admin', ['ADMIN']));
  e.en('GET', '/configuracion', () => configuracionConParqueaderos())
    .en('GET', '/unidades', () => [])
    .en('POST', '/parqueaderos/celdas/lectura', () => ({
      filas: [
        ['codigo', 'zona', 'tipo_vehiculo', 'categoria', 'unidad_privada'],
        ['s1-001', 'Sótano 1', 'CARRO', 'COMUNAL', ''],
        ['s1-002', 'Sótano 1', 'MOTO', 'PRIVADO', ''],
      ],
    }));
  await e.iniciar('/admin/configuracion');
  let modalidad: string | null = null;
  await page.route(`${API}/parqueaderos/celdas/plantilla?*`, (route) => {
    modalidad = new URL(route.request().url()).searchParams.get('modalidad');
    return route.fulfill({ status: 200, contentType: TIPO_XLSX, body: LIBRO });
  });
  await abrirSeccion(page, 'Parqueaderos');

  const descarga = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Descargar plantilla' }).click();
  expect((await descarga).suggestedFilename()).toBe('plantilla-celdas.xlsx');
  expect(modalidad).toBe('COMUNAL');

  await page.getByLabel('Plantilla de celdas').setInputFiles({
    name: 'celdas.xlsx',
    mimeType: TIPO_XLSX,
    buffer: LIBRO,
  });
  await expect(page.getByRole('status').filter({ hasText: '2 filas' })).toContainText(
    '1 con errores',
  );
  await expect(page.getByRole('cell', { name: /no admite celdas PRIVADO/ })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Agregar 2 celdas al borrador' })).toBeDisabled();
});
