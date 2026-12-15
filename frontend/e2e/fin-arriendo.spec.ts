import { expect, test } from '@playwright/test';
import type { MisDatos, Ocupante, Perfil, Trasteo } from '../src/app/core/api/tipos';
import { PROPIETARIO, fichaConResidencia } from './soporte/datos';
import { CONJUNTO_ID, Escenario, UNIDAD_ID, fechaEn, perfil } from './soporte/escenario';

const ARRENDATARIA: Ocupante = {
  ...PROPIETARIO,
  membresiaId: '00000000-0000-4000-8000-000000000731',
  usuarioId: '00000000-0000-4000-8000-000000000732',
  nombreCompleto: 'Ana Arrendataria',
  email: 'ana@e2e.local',
  tipoResidente: 'ARRENDATARIO',
  resideEnUnidad: true,
  fechaInicio: fechaEn(-300),
  fechaFin: fechaEn(10),
};

/** Arrendataria cuyo arriendo empieza en diez días: aún no tiene acceso. */
const POR_LLEGAR: Ocupante = {
  ...ARRENDATARIA,
  membresiaId: '00000000-0000-4000-8000-000000000733',
  usuarioId: '00000000-0000-4000-8000-000000000734',
  nombreCompleto: 'Laura Llegada',
  email: 'laura@e2e.local',
  fechaInicio: fechaEn(10),
  fechaFin: fechaEn(375),
};

function trasteoAgendado(): Trasteo {
  return {
    id: '00000000-0000-4000-8000-000000000741',
    unidadId: UNIDAD_ID,
    unidadEtiqueta: 'Torre 1 101',
    solicitadoPorNombre: POR_LLEGAR.nombreCompleto,
    tipo: 'ENTRADA',
    fecha: fechaEn(5),
    horaInicio: '09:00:00',
    horaFin: '12:00:00',
    placaVehiculo: 'TRS123',
    empresa: null,
    personal: [{ nombre: 'Mario Mudanzas', documento: '80123456' }],
    estado: 'APROBADO',
    motivoRechazo: null,
    iniciadoEn: null,
    terminadoEn: null,
    observacionesPorteria: null,
    novedadesDanos: null,
    tieneFotoNovedad: false,
    creadoEn: new Date().toISOString(),
  };
}

test.describe('Fin del arriendo', () => {
  test('la administración prorroga el arriendo desde la ficha de la unidad', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Admin', ['ADMIN'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA]);
    e.en('PUT', `/ocupantes/${ARRENDATARIA.membresiaId}/fin-arriendo`, () => ({
      ...ARRENDATARIA,
      fechaFin: fechaEn(375),
    }));
    await e.iniciar(`/unidades/${UNIDAD_ID}`);

    await page.getByRole('button', { name: 'Prorrogar arriendo' }).click();
    const dialogo = page.getByRole('dialog', { name: 'Prorrogar arriendo' });
    await expect(dialogo).toContainText('Ana Arrendataria, arrendatario desde el');
    await dialogo.getByLabel('Nueva fecha de fin').fill(fechaEn(375));
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await expect(dialogo).toBeHidden();
    expect(
      e.enviadas('PUT', `/ocupantes/${ARRENDATARIA.membresiaId}/fin-arriendo`)[0]?.cuerpo,
    ).toEqual({
      fechaFin: fechaEn(375),
    });
    await expect(page.getByText('Fecha de fin del arriendo actualizada.')).toBeVisible();
  });

  test('el arrendatario no ve «Prorrogar arriendo»', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Ana Arrendataria', ['RESIDENT'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA]);
    await e.iniciar(`/unidades/${UNIDAD_ID}`);
    await page.getByRole('heading', { name: 'Ocupantes' }).waitFor();
    await expect(page.getByRole('button', { name: 'Prorrogar arriendo' })).toHaveCount(0);
  });

  test('el ex arrendatario llega a «Mis datos» sin entrar al conjunto', async ({ page }) => {
    const exArrendataria: Perfil = {
      ...perfil('Ana Arrendataria', []),
      arriendoTerminadoEl: fechaEn(-3),
    };
    const e = new Escenario(page, exArrendataria);
    const datos: MisDatos = {
      ambitos: [{ conjuntoId: CONJUNTO_ID, nombre: 'Conjunto de pruebas E2E', vigente: false }],
      copias: [],
      solicitudes: [],
      diasRetencionCopia: 7,
    };
    e.en('GET', '/me/datos', () => datos);
    await e.iniciar('/');

    await expect(page.getByRole('heading', { name: 'Tu arriendo terminó' })).toBeVisible();
    await page.getByRole('link', { name: 'Mis datos' }).click();
    await expect(page).toHaveURL(/\/sin-acceso\/mis-datos$/);
    await expect(page.getByRole('heading', { name: 'Mis datos', level: 1 })).toBeVisible();
    await expect(page.getByText('Copia de tus datos')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Salir' })).toBeVisible();
  });

  test('la administración agenda el trasteo de entrada del arrendatario que aún no llega', async ({
    page,
  }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Admin', ['ADMIN'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA, POR_LLEGAR]);
    e.en('POST', '/trasteos', () => trasteoAgendado());
    await e.iniciar(`/unidades/${UNIDAD_ID}`);

    // Solo junto al arrendatario cuyo arriendo no ha empezado.
    const agendar = page.getByRole('button', { name: 'Agendar trasteo de entrada' });
    await expect(agendar).toHaveCount(1);
    await expect(page.getByRole('row', { name: /Laura Llegada/ })).toContainText(
      'Agendar trasteo de entrada',
    );
    await agendar.click();
    const dialogo = page.getByRole('dialog', { name: 'Agendar trasteo de entrada' });
    await expect(dialogo).toContainText('Torre 1 101, a nombre de Laura Llegada');
    const [anio, mes, dia] = fechaEn(3).split('-');
    const [anioFin, mesFin, diaFin] = fechaEn(375).split('-');
    await expect(dialogo).toContainText(
      `Puede ser desde el ${dia}/${mes}/${anio} y hasta el ${diaFin}/${mesFin}/${anioFin}`,
    );
    // La unidad y el tipo vienen dados.
    await expect(dialogo.getByLabel('Unidad')).toHaveCount(0);
    await expect(dialogo.getByRole('radiogroup', { name: 'Tipo de trasteo' })).toHaveCount(0);

    await dialogo.getByLabel('Fecha').fill(fechaEn(5));
    await dialogo.getByLabel('Desde').fill('09:00');
    await dialogo.getByLabel('Hasta').fill('12:00');
    await dialogo.getByLabel('Placa del vehículo').fill('trs-123');
    await dialogo.getByLabel('Nombre').fill('Mario Mudanzas');
    await dialogo.getByLabel('Documento').fill('80.123.456');
    await dialogo.getByRole('button', { name: 'Agendar' }).click();

    await expect(dialogo).toBeHidden();
    expect(e.enviadas('POST', '/trasteos')[0]?.cuerpo).toMatchObject({
      unidadId: UNIDAD_ID,
      tipo: 'ENTRADA',
      fecha: fechaEn(5),
      placaVehiculo: 'TRS123',
      empresa: null,
      personal: [{ nombre: 'Mario Mudanzas', documento: '80123456' }],
    });
    await expect(
      page.getByText('Trasteo de entrada agendado a nombre de Laura Llegada.'),
    ).toBeVisible();
  });

  test('el propietario de la unidad también ve «Agendar trasteo de entrada»', async ({ page }) => {
    const propio: Ocupante = { ...PROPIETARIO, usuarioId: '00000000-0000-4000-8000-000000000301' };
    const e = fichaConResidencia(new Escenario(page, perfil('Pedro Propietario', ['RESIDENT'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [propio, POR_LLEGAR]);
    await e.iniciar(`/unidades/${UNIDAD_ID}`);
    await expect(page.getByRole('button', { name: 'Agendar trasteo de entrada' })).toBeVisible();
  });

  test('otro residente no ve «Agendar trasteo de entrada»', async ({ page }) => {
    const e = fichaConResidencia(new Escenario(page, perfil('Ana Arrendataria', ['RESIDENT'])));
    e.en('GET', `/unidades/${UNIDAD_ID}/ocupantes`, () => [PROPIETARIO, ARRENDATARIA, POR_LLEGAR]);
    await e.iniciar(`/unidades/${UNIDAD_ID}`);
    await page.getByRole('heading', { name: 'Ocupantes' }).waitFor();
    await expect(page.getByRole('button', { name: 'Agendar trasteo de entrada' })).toHaveCount(0);
  });
});
