import { expect, type Page, type Request, test } from '@playwright/test';
import type {
  FranjaOcupadaExterna,
  OfertaExterna,
  VitrinaPublica,
} from '../../projects/landing/src/app/tipos';
import { PUERTO_LANDING } from '../../playwright.config';
import { fechaEn } from '../soporte/escenario';

/**
 * Reserva de zonas comunes y parqueaderos para externos desde la página pública del conjunto
 * («/c/<dirección>/reservas»). La API se responde dentro de la prueba.
 */
test.use({ baseURL: `http://localhost:${PUERTO_LANDING}` });

const DIRECCION = 'conjunto-de-prueba';
const PORTAL = 'https://portal.pruebas.example.com';
const BASE = `**/api/v1/publico/conjuntos/${DIRECCION}`;
const ZONA = '00000000-0000-4000-8000-00000000e201';
const CELDA = '00000000-0000-4000-8000-00000000e301';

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

const OFERTA: OfertaExterna = {
  zonas: [
    {
      id: ZONA,
      nombre: 'Salón registrado en la prueba',
      descripcion: null,
      capacidad: 40,
      valor: 200_000,
      horarioApertura: '08:00:00',
      horarioCierre: '22:00:00',
      maxHoras: 4,
      anticipacionDias: 30,
    },
  ],
  celdas: [{ id: CELDA, codigo: 'V-01', zona: 'Sótano', tipoVehiculo: 'CARRO' }],
  valorDiaCelda: 20_000,
  maxDiasCelda: 3,
  wompi: true,
  breb: true,
};

async function abrir(
  page: Page,
  oferta: OfertaExterna,
  ocupadas: FranjaOcupadaExterna[] = [],
): Promise<Request[]> {
  const enviados: Request[] = [];
  await page.route('**/config.json', (r) => r.fulfill({ json: { portalUrl: PORTAL } }));
  await page.route(BASE, (r) => r.fulfill({ json: VITRINA }));
  await page.route(`${BASE}/reservas-externas`, (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: oferta });
    enviados.push(r.request());
    return r.fulfill({
      status: 201,
      json: { token: 'token-recien-creado-0123456789abcdef', estado: 'SOLICITADA' },
    });
  });
  await page.route(/\/reservas-externas\/ocupacion\?/, (r) => r.fulfill({ json: ocupadas }));
  return enviados;
}

async function datosPersonales(page: Page): Promise<void> {
  await page.getByLabel('Nombre completo o razón social').fill('Laura Gómez');
  await page.getByLabel('Número de documento').fill('1020304050');
  await page.getByLabel('Correo').fill('laura@correo.example.com');
  await page.getByLabel('Teléfono').fill('3109876543');
}

test('la página del conjunto invita a reservar y la solicitud de una zona llega completa', async ({
  page,
}) => {
  const dia = fechaEn(5);
  const enviados = await abrir(page, OFERTA, [
    { desde: `${dia}T16:00:00-05:00`, hasta: `${dia}T18:00:00-05:00` },
  ]);
  await page.goto(`/c/${DIRECCION}`);
  await expect(page.getByRole('heading', { name: 'Reserva nuestros espacios' })).toBeVisible();
  await expect(page.getByText('Salón registrado en la prueba · $200.000')).toBeVisible();
  await page.getByRole('link', { name: 'Ver disponibilidad y reservar' }).click();

  await expect(
    page.getByRole('heading', { level: 1, name: 'Reserva en zonas comunes y parqueaderos' }),
  ).toBeVisible();
  await expect(page).toHaveTitle(`Reservas · ${VITRINA.nombre}`);
  await page.getByRole('combobox', { name: 'Espacio' }).click();
  await page.getByRole('option', { name: /Salón registrado en la prueba/ }).click();
  await expect(page.getByText('Abre de 08:00 a 22:00, hasta 4 horas')).toBeVisible();
  await page.getByLabel('Fecha').fill(dia);
  await expect(page.getByText('Ya reservado en esas fechas:')).toBeVisible();
  await page.getByLabel('Desde').fill('10:00');
  await page.getByLabel('Hasta').fill('14:00');
  await page.getByLabel('Personas').fill('20');
  await expect(page.getByText('Valor: $200.000')).toBeVisible();
  await datosPersonales(page);

  const enviar = page.getByRole('button', { name: 'Enviar solicitud' });
  await expect(enviar).toBeDisabled();
  await page.getByText('Acepto el reglamento de uso').click();
  await page.getByText(/Autorizo a .* a tratar estos datos/).click();
  await enviar.click();

  await expect(page.getByRole('heading', { name: 'Recibimos tu solicitud' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Ver mi reserva' })).toHaveAttribute(
    'href',
    `${PORTAL}/reserva-externa/token-recien-creado-0123456789abcdef`,
  );
  expect(enviados).toHaveLength(1);
  expect(enviados[0].postDataJSON()).toEqual({
    recurso: 'ZONA',
    recursoId: ZONA,
    fecha: dia,
    horaInicio: '10:00',
    horaFin: '14:00',
    asistentes: 20,
    dias: null,
    placa: null,
    nombre: 'Laura Gómez',
    tipoDocumento: 'CC',
    documento: '1020304050',
    correo: 'laura@correo.example.com',
    telefono: '3109876543',
    observaciones: null,
    aceptaReglamento: true,
    autorizaDatos: true,
  });
});

test('una celda se pide por días con la placa', async ({ page }) => {
  const enviados = await abrir(page, OFERTA);
  await page.goto(`/c/${DIRECCION}/reservas`);
  await page.getByRole('combobox', { name: 'Espacio' }).click();
  await page.getByRole('option', { name: /Parqueadero V-01/ }).click();
  const dia = fechaEn(2);
  await page.getByLabel('Desde el día').fill(dia);
  await page.getByLabel('Días').fill('2');
  await page.getByLabel('Placa del vehículo').fill('ABC123');
  await expect(page.getByText('Libre en esas fechas.')).toBeVisible();
  await expect(page.getByText('Valor: $40.000')).toBeVisible();
  await datosPersonales(page);
  await page.getByText('Acepto el reglamento de uso').click();
  await page.getByText(/Autorizo a .* a tratar estos datos/).click();
  await page.getByRole('button', { name: 'Enviar solicitud' }).click();

  await expect(page.getByRole('heading', { name: 'Recibimos tu solicitud' })).toBeVisible();
  expect(enviados[0].postDataJSON()).toMatchObject({
    recurso: 'PARQUEADERO',
    recursoId: CELDA,
    fecha: dia,
    dias: 2,
    placa: 'ABC123',
    horaInicio: null,
    asistentes: null,
  });
});

test('sin espacios ofrecidos la página lo dice y el conjunto no muestra la invitación', async ({
  page,
}) => {
  await abrir(page, { ...OFERTA, zonas: [], celdas: [] });
  await page.goto(`/c/${DIRECCION}`);
  await expect(page.getByRole('heading', { level: 1, name: VITRINA.nombre })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Reserva nuestros espacios' })).toHaveCount(0);
  await page.goto(`/c/${DIRECCION}/reservas`);
  await expect(page.getByText('no ofrece por ahora sus espacios')).toBeVisible();
});
