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
      lema: null,
      whatsappContacto: null,
      anioConstruccion: null,
      mostrarTotalUnidades: false,
      usarColorEnPortal: false,
    });
    // La foto de portada se elige en la galería: la ficha no la envía (la API la conserva).
    expect(e.enviadas('PUT', '/vitrina')[0].cuerpo).not.toHaveProperty('fotoPortadaId');
  });

  test('la administración agrega lema, WhatsApp, año y el color en el portal', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const guardada: Vitrina = { ...borrador(true), guardada: true, colorPrincipal: '#1565c0' };
    let conjunto = { colorPrincipal: '#1565c0', usarColorEnPortal: false };
    e.en('GET', '/vitrina', () => guardada)
      .en('GET', '/conjunto', () => ({
        id: '00000000-0000-4000-8000-000000000001',
        nombre: 'Conjunto de pruebas E2E',
        nit: '900000000',
        direccion: 'Calle 1 # 2-3',
        ciudad: 'Bogotá',
        telefono: null,
        emailAdministracion: null,
        etapa: 'EN_OPERACION',
        activo: true,
        ...conjunto,
      }))
      .en('PUT', '/vitrina', (r) => {
        const cuerpo = r.postDataJSON() as Partial<Vitrina>;
        conjunto = { colorPrincipal: '#1565c0', usarColorEnPortal: !!cuerpo.usarColorEnPortal };
        // La API guarda el WhatsApp en solo dígitos con indicativo.
        return { ...guardada, ...cuerpo, whatsappContacto: '573001234567' };
      });
    await e.iniciar('/pagina-publica');
    const raiz = page.locator('html');
    await expect(raiz).not.toHaveAttribute('data-color-conjunto', /.*/);

    await page.getByLabel('Lema (opcional)').fill('  Vivir cerca de la montaña ');
    await page.getByLabel('WhatsApp de contacto').fill('300 123 4567');
    const anio = page.getByLabel('Año de construcción (opcional)');
    await anio.fill('1850');
    await anio.blur();
    await expect(anio).toHaveAttribute('aria-invalid', 'true');
    await anio.fill('2008');
    await page.getByRole('checkbox', { name: 'Mostrar el total de viviendas' }).check();
    await page
      .getByRole('checkbox', { name: 'Usar el color del conjunto en el portal de residentes' })
      .check();
    await page.getByRole('button', { name: 'Guardar' }).click();

    await expect(page.getByText('Cambios guardados.')).toBeVisible();
    expect(e.enviadas('PUT', '/vitrina')[0].cuerpo).toMatchObject({
      lema: 'Vivir cerca de la montaña',
      whatsappContacto: '300 123 4567',
      anioConstruccion: 2008,
      mostrarTotalUnidades: true,
      usarColorEnPortal: true,
    });
    // El campo muestra el número que guardó la API, legible.
    await expect(page.getByLabel('WhatsApp de contacto')).toHaveValue('+57 300 123 4567');
    // El portal toma el color del conjunto en el acto, ajustado para que se lea.
    await expect(raiz).toHaveAttribute('data-color-conjunto', '#1565c0');
    const primario = await raiz.evaluate((h) => h.style.getPropertyValue('--mat-sys-primary'));
    expect(primario).toMatch(/^light-dark\(#[0-9a-f]{6}, #[0-9a-f]{6}\)$/);
  });

  test('el error del WhatsApp que da la API se muestra en el campo', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => ({ ...borrador(true), guardada: true })).en(
      'PUT',
      '/vitrina',
      () =>
        errorApi(
          422,
          'WHATSAPP_INVALIDO',
          'Después del + va el indicativo del país: +57 300 123 4567',
        ),
    );
    await e.iniciar('/pagina-publica');
    const campo = page.getByLabel('WhatsApp de contacto');
    await campo.fill('+300 123 4567');
    await page.getByRole('button', { name: 'Guardar' }).click();
    await expect(campo).toHaveAttribute('aria-invalid', 'true');
    await expect(
      page.locator('mat-error').filter({ hasText: 'Después del + va el indicativo del país' }),
    ).toBeVisible();
    await expect(campo).toHaveValue('+300 123 4567');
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

  test('la administración sube la imagen de fondo y la quita', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const guardada = { ...borrador(true), guardada: true };
    e.en('GET', '/vitrina', () => guardada)
      .en('PUT', '/vitrina/banner', () => ({ ...guardada, bannerVersion: 'a1b2c3d4e5f6a7b8' }))
      .en('DELETE', '/vitrina/banner', () => guardada);
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Portada y fotos' }).click();

    await expect(page.getByText('Sin imagen de fondo')).toBeVisible();
    await page.getByLabel('Elegir imagen de fondo').setInputFiles({
      name: 'portada.png',
      mimeType: 'image/png',
      buffer: PNG,
    });
    await expect(page.getByRole('button', { name: 'Cambiar imagen de fondo' })).toBeVisible();
    expect(e.enviadas('PUT', '/vitrina/banner')[0].cuerpo).toEqual({ imagen: 'portada.png' });

    await page.getByRole('button', { name: 'Quitar imagen de fondo' }).click();
    await expect(page.getByRole('button', { name: 'Subir imagen de fondo' })).toBeVisible();
    expect(e.enviadas('DELETE', '/vitrina/banner')).toHaveLength(1);
  });

  test('sin guardar la ficha no se puede subir la imagen de fondo', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => borrador(true));
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Portada y fotos' }).click();
    await expect(
      page.getByText('Guarda primero la ficha de la página para subir la imagen de fondo.'),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Subir imagen de fondo' })).toHaveCount(0);
  });

  test('la administración elige la foto de portada de la galería y la quita', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    const fotos = [
      { id: '00000000-0000-4000-8000-0000000000f1', descripcion: 'Fachada principal' },
      { id: '00000000-0000-4000-8000-0000000000f2', descripcion: 'Piscina' },
    ];
    let vitrina: Vitrina = {
      ...borrador(true),
      guardada: true,
      publicada: true,
      descripcion: DESCRIPCION,
      lema: 'Lema guardado',
      fotos,
      fotoPortadaId: null,
    };
    e.en('GET', '/vitrina', () => vitrina)
      .en('GET', `/vitrina/fotos/${fotos[0].id}`, () => null)
      .en('GET', `/vitrina/fotos/${fotos[1].id}`, () => null)
      .en('PUT', '/vitrina', (r) => {
        vitrina = { ...vitrina, ...(r.postDataJSON() as Partial<Vitrina>) };
        return vitrina;
      });
    await e.iniciar('/pagina-publica');
    // Lo que se escribe en la ficha sin guardar no viaja al elegir la portada.
    await page.getByLabel('Descripción', { exact: true }).fill(`${DESCRIPCION} Sin guardar.`);
    await page.getByRole('tab', { name: 'Portada y fotos' }).click();

    const galeria = page.getByRole('list', { name: 'Fotos publicadas' });
    const primera = galeria.getByRole('listitem').filter({ hasText: 'Fachada principal' });
    await expect(primera.getByText('Portada', { exact: true })).toBeVisible();
    await expect(primera.getByText('Va de portada por ser la primera.')).toBeVisible();

    await galeria.getByRole('button', { name: 'Usar de portada: Piscina' }).click();
    const segunda = galeria.getByRole('listitem').filter({ hasText: 'Piscina' });
    await expect(segunda.getByText('Portada', { exact: true })).toBeVisible();
    await expect(primera.getByText('Portada', { exact: true })).toHaveCount(0);
    const enviado = e.enviadas('PUT', '/vitrina')[0].cuerpo;
    expect(enviado).toMatchObject({
      fotoPortadaId: fotos[1].id,
      descripcion: DESCRIPCION,
      direccionWeb: 'conjunto-de-pruebas-e2e',
      publicada: true,
    });
    // Los campos que no cambian no se envían: la API conserva el lema guardado.
    expect(enviado).not.toHaveProperty('lema');

    await galeria.getByRole('button', { name: 'Quitar de portada: Piscina' }).click();
    await expect(primera.getByText('Portada', { exact: true })).toBeVisible();
    expect(e.enviadas('PUT', '/vitrina')[1].cuerpo).toMatchObject({ fotoPortadaId: null });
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
