import { expect, test } from '@playwright/test';
import type { Anuncio, MisAnuncios, Vitrina } from '../src/app/core/api/tipos';
import { Escenario, membresia, perfil, UNIDAD_ID } from './soporte/escenario';

const ID = '00000000-0000-4000-8000-00000000a001';
const FOTO = '00000000-0000-4000-8000-00000000af01';

function anuncio(cambios: Partial<Anuncio> = {}): Anuncio {
  const ahora = new Date().toISOString();
  return {
    id: ID,
    tipo: 'ARRIENDO',
    tipoUnidad: 'APARTAMENTO',
    titulo: 'Apartamento con vista a la montaña',
    descripcion: 'Tres habitaciones, dos baños, cocina abierta y balcón con buena luz.',
    precio: 2_300_000,
    areaM2: 78.5,
    habitaciones: 3,
    banos: 2,
    parqueaderos: 1,
    contactoNombre: 'Laura Gómez',
    telefono: '3001234567',
    correo: null,
    fotos: [],
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    publicadoPorNombre: 'Laura Gómez',
    estado: 'PENDIENTE',
    motivoRechazo: null,
    motivoRetiro: null,
    revisadoEn: null,
    venceEn: null,
    retiradoEn: null,
    creadoEn: ahora,
    actualizadoEn: ahora,
    ...cambios,
  };
}

function mios(anuncios: Anuncio[] = []): MisAnuncios {
  return {
    anuncios,
    unidades: [{ id: UNIDAD_ID, torreBloque: 'Torre 1', numero: '101', tipo: 'APARTAMENTO' }],
  };
}

function vitrina(puedeEditar: boolean): Vitrina {
  return {
    nombreConjunto: 'Conjunto de pruebas E2E',
    direccionConjunto: 'Calle 1 # 2-3',
    ciudad: 'Bogotá',
    direccionWeb: 'conjunto-de-pruebas-e2e',
    publicada: true,
    guardada: true,
    descripcion: 'Conjunto de prueba con zonas verdes, piscina y portería las 24 horas.',
    servicios: [],
    mostrarDireccion: true,
    correoContacto: null,
    telefonoContacto: null,
    actualizadaEn: new Date().toISOString(),
    fotos: [],
    vacantes: [],
    horarioAtencion: [],
    sector: '',
    documentosPublicos: [],
    colorPrincipal: null,
    bannerVersion: null,
    documentosPublicables: [],
    puedeEditar,
    mostrarTotalUnidades: false,
    usarColorEnPortal: false,
  };
}

test.describe('Arriendos y ventas', () => {
  test('el propietario publica su unidad y queda por revisar', async ({ page }) => {
    const e = new Escenario(page, perfil('Laura', ['RESIDENT']));
    e.en('GET', '/anuncios/mios', () => mios()).en('POST', '/anuncios', () => anuncio());
    await e.iniciar('/inicio');
    await page.getByRole('link', { name: 'Arrendar o vender' }).click();

    await expect(page.getByRole('heading', { name: 'Arrendar o vender' })).toBeVisible();
    await expect(page.getByText('Aún no has publicado anuncios.')).toBeVisible();
    await page.getByRole('button', { name: 'Nuevo anuncio' }).click();
    const formulario = page.getByRole('region', { name: 'Nuevo anuncio' });
    // Con una sola unidad, queda elegida.
    await expect(formulario.getByRole('combobox', { name: 'Unidad' })).toContainText('101');
    await formulario.getByLabel('Título').fill('Apartamento con vista a la montaña');
    await formulario
      .getByLabel('Descripción')
      .fill('Tres habitaciones, dos baños, cocina abierta y balcón con buena luz.');
    await formulario.getByLabel('Canon mensual').fill('2300000');
    await formulario.getByLabel('Área (m²)').fill('78.5');
    await formulario.getByLabel('Habitaciones').fill('3');
    await formulario.getByLabel('Nombre de contacto').fill('Laura Gómez');

    // Sin teléfono ni correo no se envía.
    await formulario.getByRole('button', { name: 'Enviar a revisión' }).click();
    await expect(formulario.getByText('Escribe un teléfono o un correo.')).toBeVisible();
    expect(e.enviadas('POST', '/anuncios')).toHaveLength(0);

    await formulario.getByLabel('Teléfono').fill('3001234567');
    await formulario.getByRole('button', { name: 'Enviar a revisión' }).click();
    await expect(page.getByText('Anuncio enviado a revisión.')).toBeVisible();
    expect(e.enviadas('POST', '/anuncios')[0].cuerpo).toEqual({
      unidadId: UNIDAD_ID,
      tipo: 'ARRIENDO',
      titulo: 'Apartamento con vista a la montaña',
      descripcion: 'Tres habitaciones, dos baños, cocina abierta y balcón con buena luz.',
      precio: 2_300_000,
      areaM2: 78.5,
      habitaciones: 3,
      banos: null,
      parqueaderos: null,
      contactoNombre: 'Laura Gómez',
      telefono: '3001234567',
      correo: null,
    });
    const tarjeta = page.getByRole('listitem').filter({ hasText: 'Arriendo · Apartamento' });
    await expect(tarjeta.getByText('Por revisar')).toBeVisible();
    await expect(tarjeta.getByText('$2.300.000 al mes')).toBeVisible();
  });

  test('corrige un anuncio rechazado y lo retira', async ({ page }) => {
    const rechazado = anuncio({
      estado: 'RECHAZADO',
      motivoRechazo: 'Falta una foto de la fachada',
    });
    const e = new Escenario(page, perfil('Laura', ['RESIDENT']));
    e.en('GET', '/anuncios/mios', () => mios([rechazado]))
      .en('PUT', `/anuncios/${ID}`, () => anuncio({ precio: 2_100_000 }))
      .en('POST', `/anuncios/${ID}/retiro`, () =>
        anuncio({ estado: 'RETIRADO', retiradoEn: new Date().toISOString() }),
      );
    await e.iniciar('/mis-anuncios');

    await expect(
      page.getByText('Lo que pide la administración: Falta una foto de la fachada'),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Editar' }).click();
    await page.getByLabel('Canon mensual').fill('2100000');
    await page.getByRole('button', { name: 'Guardar y enviar a revisión' }).click();
    await expect(page.getByText('Cambios enviados a revisión.')).toBeVisible();
    expect(e.enviadas('PUT', `/anuncios/${ID}`)[0].cuerpo).toMatchObject({ precio: 2_100_000 });
    await expect(page.getByText('Por revisar')).toBeVisible();

    await page.getByRole('button', { name: 'Retirar' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Retirar' }).click();
    await expect(page.getByText('Anuncio retirado.')).toBeVisible();
    expect(e.enviadas('POST', `/anuncios/${ID}/retiro`)[0].cuerpo).toEqual({ motivo: null });
    await expect(page.getByText('Retirado', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Editar' })).toHaveCount(0);
  });

  test('quien no es propietario no ve la opción', async ({ page }) => {
    const usuario = perfil('Arrendatario', []);
    usuario.membresias.push({ ...membresia('RESIDENT'), tipoResidente: 'ARRENDATARIO' });
    const e = new Escenario(page, usuario);
    e.en('GET', '/anuncios/mios', () => ({ anuncios: [], unidades: [] }));
    await e.iniciar('/inicio');
    await expect(page.getByRole('link', { name: 'Inicio' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Arrendar o vender' })).toHaveCount(0);
    await page.goto('/mis-anuncios');
    await expect(
      page.getByText('Solo el propietario de una unidad puede anunciarla.', { exact: false }),
    ).toBeVisible();
  });

  test('la administración aprueba y rechaza desde la página pública', async ({ page }) => {
    const otro = '00000000-0000-4000-8000-00000000a002';
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    e.en('GET', '/vitrina', () => vitrina(true))
      .en('GET', '/anuncios', () => [
        anuncio({ fotos: [{ id: FOTO, descripcion: 'Sala comedor' }] }),
        anuncio({
          id: otro,
          tipo: 'VENTA',
          titulo: 'Casa esquinera con patio',
          precio: 650_000_000,
        }),
      ])
      .en('POST', `/anuncios/${ID}/aprobacion`, () =>
        anuncio({ estado: 'APROBADO', venceEn: '2099-03-01T12:00:00Z' }),
      )
      .en('POST', `/anuncios/${otro}/rechazo`, () =>
        anuncio({
          id: otro,
          tipo: 'VENTA',
          titulo: 'Casa esquinera con patio',
          estado: 'RECHAZADO',
          motivoRechazo: 'Las fotos muestran a otros residentes',
        }),
      );
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Arriendos y ventas' }).click();
    await expect(page.getByText('2 por revisar.')).toBeVisible();

    const primero = page.getByRole('listitem').filter({ hasText: 'Arriendo · Apartamento' });
    await expect(primero.getByText('Torre 1 101 · Laura Gómez')).toBeVisible();
    await primero.getByRole('button', { name: 'Aprobar' }).click();
    await expect(page.getByText('Anuncio publicado por 90 días')).toBeVisible();
    await expect(primero.getByText('Publicado', { exact: true })).toBeVisible();
    await expect(primero.getByText('Publicado hasta el 01/03/2099.')).toBeVisible();

    const segundo = page.getByRole('listitem').filter({ hasText: 'Venta · Casa esquinera' });
    await segundo.getByRole('button', { name: 'Rechazar' }).click();
    const dialogo = page.getByRole('dialog');
    await dialogo.getByLabel('Qué debe corregir').fill('Las fotos muestran a otros residentes');
    await dialogo.getByRole('button', { name: 'Rechazar' }).click();
    await expect(
      page.getByText('Anuncio rechazado; el propietario recibió el motivo.'),
    ).toBeVisible();
    expect(e.enviadas('POST', `/anuncios/${otro}/rechazo`)[0].cuerpo).toEqual({
      motivo: 'Las fotos muestran a otros residentes',
    });
    await expect(page.getByText('1 por revisar.')).toHaveCount(0);
  });

  test('el consejo consulta los anuncios sin decidir', async ({ page }) => {
    const e = new Escenario(page, perfil('Consejera', ['CONSEJO']));
    e.en('GET', '/vitrina', () => vitrina(false)).en('GET', '/anuncios', () => [anuncio()]);
    await e.iniciar('/pagina-publica');
    await page.getByRole('tab', { name: 'Arriendos y ventas' }).click();
    await expect(page.getByText('Arriendo · Apartamento con vista a la montaña')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Aprobar' })).toHaveCount(0);
  });
});
