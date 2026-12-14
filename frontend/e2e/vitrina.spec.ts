import { expect, test } from '@playwright/test';
import type { Vacante, Vitrina } from '../src/app/core/api/tipos';
import { Escenario, errorApi, fechaEn, perfil } from './soporte/escenario';

const REGLAMENTO = '00000000-0000-4000-8000-0000000000d1';

/** PNG de 1×1 para la portada. */
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=',
  'base64',
);

/** Borrador que entrega la API cuando el conjunto aún no guarda su página. */
function borrador(puedeEditar: boolean): Vitrina {
  return {
    nombreConjunto: 'Conjunto de pruebas E2E',
    direccionConjunto: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    direccionWeb: 'conjunto-de-pruebas-e2e',
    publicada: false,
    guardada: false,
    descripcion: '',
    servicios: [],
    mostrarDireccion: true,
    correoContacto: 'administracion@pruebas.example.com',
    telefonoContacto: null,
    actualizadaEn: null,
    fotos: [],
    vacantes: [],
    horarioAtencion: [],
    sector: '',
    documentosPublicos: [],
    colorPrincipal: null,
    bannerVersion: null,
    documentosPublicables: [
      { id: REGLAMENTO, titulo: 'Reglamento de propiedad horizontal', categoria: 'REGLAMENTO_PH' },
    ],
    puedeEditar,
    mostrarTotalUnidades: false,
    usarColorEnPortal: false,
  };
}

const VACANTE: Vacante = {
  id: '00000000-0000-4000-8000-000000000a01',
  cargo: 'Auxiliar de mantenimiento',
  descripcion: 'Mantenimiento de zonas comunes. Experiencia de un año.',
  tipoContrato: 'TERMINO_FIJO',
  salario: 1_800_000,
  comoPostular: 'Hoja de vida al correo de la administración',
  cierra: fechaEn(20),
  cerradaEn: null,
  creadaEn: '2026-12-01T10:00:00-05:00',
};

const DESCRIPCION =
  'Conjunto con zonas verdes, piscina y portería todo el día, cerca de colegios y del transporte.';

test.describe('Página pública del conjunto', () => {
  test('la administración completa la ficha y la publica', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => borrador(true)).en('PUT', '/vitrina', (r) => ({
      ...borrador(true),
      ...(r.postDataJSON() as object),
      guardada: true,
    }));
    await e.iniciar('/pagina-publica');

    await expect(page.getByRole('heading', { name: 'Página pública del conjunto' })).toBeVisible();
    await expect(page.getByText('Aún no la has creado')).toBeVisible();
    await expect(page.getByLabel('Dirección web')).toHaveValue('conjunto-de-pruebas-e2e');

    // Para publicar, la descripción debe decir algo del conjunto.
    await page.getByRole('switch', { name: 'Publicar la página' }).click();
    await page.getByLabel('Descripción', { exact: true }).fill('Muy corta');
    await page.getByRole('button', { name: 'Guardar' }).click();
    expect(e.enviadas('PUT', '/vitrina')).toHaveLength(0);

    await page.getByLabel('Descripción', { exact: true }).fill(DESCRIPCION);
    await page
      .getByLabel('Servicios y zonas comunes (uno por línea)')
      .fill('Piscina\n\n Gimnasio \nPortería 24 horas');
    await page.getByLabel('Teléfono de contacto').fill('6015550000');
    await page.getByRole('checkbox', { name: /Mostrar la dirección/ }).uncheck();
    await page
      .getByLabel('Horario de atención de la administración (uno por línea)')
      .fill('Lunes a viernes: 8:00 a. m. a 5:00 p. m.\n\nSábados: 9:00 a. m. a 12:00 m.');
    await page.getByLabel('Cómo es el sector').fill('  Cerca del parque y del transporte.  ');
    await page.getByRole('checkbox', { name: 'Reglamento de propiedad horizontal' }).check();
    await page.getByRole('radio', { name: 'Azul' }).click();
    await expect(page.getByRole('radio', { name: 'Azul' })).toHaveAttribute('aria-checked', 'true');
    await page.getByRole('button', { name: 'Guardar' }).click();

    await expect(page.getByText('Página publicada.')).toBeVisible();
    await expect(page.getByText('Publicada en /c/conjunto-de-pruebas-e2e')).toBeVisible();
    expect(e.enviadas('PUT', '/vitrina')[0].cuerpo).toEqual({
      direccionWeb: 'conjunto-de-pruebas-e2e',
      publicada: true,
      descripcion: DESCRIPCION,
      servicios: ['Piscina', 'Gimnasio', 'Portería 24 horas'],
      mostrarDireccion: false,
      correoContacto: 'administracion@pruebas.example.com',
      telefonoContacto: '6015550000',
      horarioAtencion: [
        'Lunes a viernes: 8:00 a. m. a 5:00 p. m.',
        'Sábados: 9:00 a. m. a 12:00 m.',
      ],
      sector: 'Cerca del parque y del transporte.',
      documentosPublicos: [REGLAMENTO],
      colorPrincipal: '#1565c0',
    });
  });

  test('una dirección web ocupada se informa sin perder lo escrito', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => borrador(true)).en('PUT', '/vitrina', () =>
      errorApi(409, 'DIRECCION_WEB_OCUPADA', 'Otro conjunto ya usa esa dirección web'),
    );
    await e.iniciar('/pagina-publica');
    await page.getByLabel('Dirección web').fill('los-pinos');
    await page.getByRole('button', { name: 'Guardar' }).click();
    await expect(page.getByText('Otro conjunto ya usa esa dirección web')).toBeVisible();
    await expect(page.getByLabel('Dirección web')).toHaveValue('los-pinos');
  });

  test('el consejo la consulta sin poder cambiarla', async ({ page }) => {
    const e = new Escenario(page, perfil('Consejera', ['CONSEJO']));
    e.en('GET', '/vitrina', () => ({
      ...borrador(false),
      guardada: true,
      publicada: true,
      descripcion: DESCRIPCION,
      vacantes: [VACANTE],
    }));
    e.configuracion = { paginaPublicaUrl: 'https://publica.example.com' };
    await e.iniciar('/pagina-publica');
    // Publicada: un botón abre la página en otra pestaña.
    await expect(page.getByRole('link', { name: 'Abrir la página pública' })).toHaveAttribute(
      'href',
      'https://publica.example.com/c/conjunto-de-pruebas-e2e',
    );
    await expect(page.getByLabel('Dirección web')).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Guardar' })).toHaveCount(0);
    await page.getByRole('tab', { name: 'Empleos' }).click();
    const tabla = page.getByRole('region', { name: 'Vacantes' });
    await expect(tabla.getByText('Auxiliar de mantenimiento')).toBeVisible();
    await expect(tabla.getByText('Abierta')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Publicar vacante' })).toHaveCount(0);
    await expect(tabla.getByRole('button', { name: 'Cerrar' })).toHaveCount(0);
  });

  test('la administración sube la portada y la quita', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const guardada = { ...borrador(true), guardada: true };
    e.en('GET', '/vitrina', () => guardada)
      .en('PUT', '/vitrina/banner', () => ({ ...guardada, bannerVersion: 'a1b2c3d4e5f6a7b8' }))
      .en('DELETE', '/vitrina/banner', () => guardada);
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Portada y fotos' }).click();

    await expect(page.getByText('Sin imagen de portada')).toBeVisible();
    await page.getByLabel('Elegir imagen de portada').setInputFiles({
      name: 'portada.png',
      mimeType: 'image/png',
      buffer: PNG,
    });
    await expect(page.getByRole('button', { name: 'Cambiar portada' })).toBeVisible();
    expect(e.enviadas('PUT', '/vitrina/banner')[0].cuerpo).toEqual({ imagen: 'portada.png' });

    await page.getByRole('button', { name: 'Quitar portada' }).click();
    await expect(page.getByRole('button', { name: 'Subir portada' })).toBeVisible();
    expect(e.enviadas('DELETE', '/vitrina/banner')).toHaveLength(1);
  });

  test('sin guardar la ficha no se puede subir la portada', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => borrador(true));
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Portada y fotos' }).click();
    await expect(
      page.getByText('Guarda primero la ficha de la página para subir la portada.'),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Subir portada' })).toHaveCount(0);
  });

  test('la administración publica una vacante y la cierra', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let vacantes: Vacante[] = [];
    const vitrina = (): Vitrina => ({ ...borrador(true), guardada: true, vacantes });
    e.en('GET', '/vitrina', vitrina)
      .en('POST', '/vitrina/vacantes', (r) => {
        vacantes = [{ ...VACANTE, ...(r.postDataJSON() as object) }];
        return vitrina();
      })
      .en('POST', `/vitrina/vacantes/${VACANTE.id}/cierre`, () => {
        vacantes = [{ ...vacantes[0], cerradaEn: '2026-12-09T10:00:00-05:00' }];
        return vitrina();
      });
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Empleos' }).click();

    await page.getByRole('textbox', { name: 'Cargo' }).fill(VACANTE.cargo);
    await page.getByRole('combobox', { name: 'Tipo de contrato' }).click();
    await page.getByRole('option', { name: 'Término fijo' }).click();
    await page.getByLabel('Salario mensual (opcional)').fill('1800000');
    await page.getByLabel('Recibe hojas de vida hasta').fill(VACANTE.cierra);
    await page.getByLabel('Descripción y requisitos').fill(VACANTE.descripcion);
    await page.getByLabel('Cómo postularse').fill(VACANTE.comoPostular);
    await page.getByRole('button', { name: 'Publicar vacante' }).click();

    const tabla = page.getByRole('region', { name: 'Vacantes' });
    await expect(tabla.getByText('Abierta')).toBeVisible();
    expect(e.enviadas('POST', '/vitrina/vacantes')[0].cuerpo).toEqual({
      cargo: VACANTE.cargo,
      descripcion: VACANTE.descripcion,
      tipoContrato: 'TERMINO_FIJO',
      salario: 1_800_000,
      comoPostular: VACANTE.comoPostular,
      cierra: VACANTE.cierra,
    });

    await tabla.getByRole('button', { name: 'Cerrar' }).click();
    await expect(tabla.getByText('Cerrada')).toBeVisible();
    await expect(tabla.getByRole('button', { name: 'Editar' })).toHaveCount(0);
  });

  test('el residente no ve la opción en el menú', async ({ page }) => {
    const e = new Escenario(page, perfil('Residente', ['RESIDENT']));
    await e.iniciar('/');
    await expect(page.getByRole('link', { name: 'Página pública' })).toHaveCount(0);
  });
});
