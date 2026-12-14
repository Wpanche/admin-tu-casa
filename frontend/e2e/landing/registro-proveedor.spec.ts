import { expect, type Page, type Request, test } from '@playwright/test';
import type { VitrinaPublica } from '../../projects/landing/src/app/tipos';
import { PUERTO_LANDING } from '../../playwright.config';

/**
 * Registro de proveedores desde la página pública del conjunto («/c/<dirección>/proveedores»).
 * La API se responde dentro de la prueba.
 */
test.use({ baseURL: `http://localhost:${PUERTO_LANDING}` });

const DIRECCION = 'conjunto-de-prueba';

const VITRINA: VitrinaPublica = {
  nombre: 'Conjunto registrado en la prueba',
  ciudad: 'Ciudad registrada',
  direccion: null,
  descripcion: 'Descripción registrada en la prueba para la página pública del conjunto.',
  servicios: [],
  correoContacto: null,
  telefonoContacto: null,
  fotos: [],
  vacantes: [],
  licitaciones: [],
  anuncios: [],
  logoVersion: null,
  horarioAtencion: [],
  sector: '',
  documentos: [],
  colorPrincipal: null,
  bannerVersion: null,
};

/** Campos de texto del multipart enviado (los archivos se reportan por nombre). */
function campos(peticion: Request): Record<string, string> {
  const datos = peticion.postDataBuffer()?.toString('utf8') ?? '';
  const resultado: Record<string, string> = {};
  for (const parte of datos.split(/-{2,}[^\r\n]+\r\n/)) {
    const nombre = /name="([^"]+)"/.exec(parte)?.[1];
    if (!nombre) continue;
    const archivo = /filename="([^"]*)"/.exec(parte)?.[1];
    resultado[nombre] =
      archivo ?? parte.split('\r\n\r\n').slice(1).join('\r\n\r\n').replace(/\r\n$/, '');
  }
  return resultado;
}

async function abrir(page: Page, respuesta: { status: number; json: unknown }): Promise<Request[]> {
  const enviados: Request[] = [];
  await page.route('**/config.json', (r) =>
    r.fulfill({ json: { portalUrl: 'https://portal.pruebas.example.com' } }),
  );
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}`, (r) => r.fulfill({ json: VITRINA }));
  await page.route(`**/api/v1/publico/conjuntos/${DIRECCION}/proveedores`, (r) => {
    enviados.push(r.request());
    return r.fulfill(respuesta);
  });
  await page.goto(`/c/${DIRECCION}/proveedores`);
  return enviados;
}

async function llenar(page: Page): Promise<void> {
  await page.getByLabel('Razón social o nombre').fill('Jardines del Valle S.A.S.');
  await page.getByLabel('NIT').fill('900444555-1');
  await page.getByLabel('Persona de contacto').fill('Laura Contacto');
  await page.getByLabel('Teléfono').fill('3005550000');
  await page.getByLabel('Correo').fill('laura@jardines.example.com');
  await page
    .getByLabel('Servicios que ofreces')
    .fill('Mantenimiento de zonas verdes y poda de árboles.');
}

test('un proveedor se registra con su RUT', async ({ page }) => {
  const enviados = await abrir(page, {
    status: 201,
    json: { recibidoEn: '2026-12-09T10:00:00-05:00' },
  });
  await expect(
    page.getByRole('heading', { level: 1, name: `Regístrate como proveedor de ${VITRINA.nombre}` }),
  ).toBeVisible();
  await expect(page).toHaveTitle(`Registro de proveedores · ${VITRINA.nombre}`);

  await llenar(page);
  const enviar = page.getByRole('button', { name: 'Enviar registro' });
  // Sin RUT ni autorización no se puede enviar.
  await expect(enviar).toBeDisabled();
  await page.getByLabel('RUT (PDF)').setInputFiles({
    name: 'rut.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 rut'),
  });
  await expect(enviar).toBeDisabled();
  await page.getByRole('checkbox', { name: /Autorizo a/ }).check();
  await enviar.click();

  await expect(page.getByRole('heading', { name: 'Recibimos tu registro' })).toBeVisible();
  expect(enviados).toHaveLength(1);
  expect(campos(enviados[0])).toEqual({
    nombre: 'Jardines del Valle S.A.S.',
    nit: '900444555-1',
    contactoNombre: 'Laura Contacto',
    correo: 'laura@jardines.example.com',
    telefono: '3005550000',
    servicios: 'Mantenimiento de zonas verdes y poda de árboles.',
    autoriza: 'true',
    rut: 'rut.pdf',
  });
  await expect(page.getByRole('link', { name: 'Volver a la página del conjunto' })).toHaveAttribute(
    'href',
    `/c/${DIRECCION}`,
  );
});

test('muestra el error de la API sin perder lo escrito', async ({ page }) => {
  await abrir(page, {
    status: 409,
    json: {
      codigo: 'REGISTRO_PENDIENTE',
      mensaje: 'Ya hay un registro con este NIT esperando la revisión de la administración',
    },
  });
  await llenar(page);
  await page.getByLabel('RUT (PDF)').setInputFiles({
    name: 'rut.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4 rut'),
  });
  await page.getByRole('checkbox', { name: /Autorizo a/ }).check();
  await page.getByRole('button', { name: 'Enviar registro' }).click();
  await expect(page.getByRole('alert')).toHaveText(
    'Ya hay un registro con este NIT esperando la revisión de la administración',
  );
  await expect(page.getByLabel('NIT')).toHaveValue('900444555-1');
});

for (const ancho of [1280, 375]) {
  test(`el formulario de registro queda alineado y sin desborde a ${ancho} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: ancho, height: 900 });
    await abrir(page, { status: 201, json: {} });
    await expect(page.getByRole('button', { name: 'Enviar registro' })).toBeVisible();
    const problemas = await page.evaluate(() => {
      const fallas: string[] = [];
      if (document.documentElement.scrollWidth > window.innerWidth) {
        fallas.push('desborde horizontal');
      }
      // El título, los campos y el botón empiezan y terminan en el mismo borde del formulario.
      const formulario = document.querySelector('form')!.getBoundingClientRect();
      const titulo = document.querySelector('h1')!.getBoundingClientRect();
      if (Math.abs(titulo.left - formulario.left) > 1) fallas.push('título desalineado');
      for (const campo of Array.from(document.querySelectorAll('mat-form-field'))) {
        const caja = campo.getBoundingClientRect();
        if (caja.left < formulario.left - 1 || caja.right > formulario.right + 1) {
          fallas.push('campo fuera del formulario');
        }
      }
      // Los campos de una misma fila miden lo mismo de alto.
      const filas = new Map<number, number[]>();
      for (const campo of Array.from(document.querySelectorAll('.tc-rp-fila > mat-form-field'))) {
        const caja = campo.getBoundingClientRect();
        const fila = Math.round(caja.top);
        filas.set(fila, [...(filas.get(fila) ?? []), Math.round(caja.height)]);
      }
      for (const altos of filas.values()) {
        if (Math.max(...altos) - Math.min(...altos) > 1) fallas.push('fila de distinta altura');
      }
      const boton = Array.from(document.querySelectorAll('button')).find((b) =>
        b.textContent?.includes('Enviar registro'),
      )!;
      if (Math.abs(boton.getBoundingClientRect().right - formulario.right) > 1) {
        fallas.push('botón desalineado');
      }
      return fallas;
    });
    expect(problemas).toEqual([]);
  });
}
