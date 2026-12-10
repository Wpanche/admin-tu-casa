import { expect, test } from '@playwright/test';
import type {
  CopiaDatos,
  DetalleSolicitudTitular,
  MisDatos,
  SolicitudTitular,
} from '../src/app/core/api/tipos';
import { CONJUNTO_ID, Escenario, fechaEn, perfil } from './soporte/escenario';

const SOLICITUD_ID = '00000000-0000-4000-8000-000000000d01';
const COPIA_ID = '00000000-0000-4000-8000-000000000d11';

function solicitud(cambios: Partial<SolicitudTitular> = {}): SolicitudTitular {
  return {
    id: SOLICITUD_ID,
    radicado: `HD-${new Date().getFullYear()}-0001`,
    conjuntoId: CONJUNTO_ID,
    conjuntoNombre: 'Conjunto de pruebas E2E',
    titularNombre: 'Ana Titular',
    titularEmail: 'ana@e2e.local',
    tipo: 'SUPRESION',
    descripcion: 'Quiero que borren mis datos del conjunto.',
    estado: 'RADICADA',
    radicadaEn: new Date().toISOString(),
    venceEl: fechaEn(2),
    prorrogadaEn: null,
    motivoProrroga: null,
    respuesta: null,
    respondidaPor: null,
    resueltaEn: null,
    conservado: [],
    supresionAplicadaEn: null,
    ...cambios,
  };
}

function copia(cambios: Partial<CopiaDatos> = {}): CopiaDatos {
  return {
    id: COPIA_ID,
    estado: 'PENDIENTE',
    solicitadaEn: new Date().toISOString(),
    listaEn: null,
    expiraEn: null,
    tamanoBytes: null,
    ...cambios,
  };
}

test.describe('Mis datos (Ley 1581)', () => {
  test('el titular pide una copia, la descarga y radica una supresión', async ({ page }) => {
    const e = new Escenario(page, perfil('Ana Titular', ['RESIDENT']));
    let datos: MisDatos = {
      ambitos: [{ conjuntoId: CONJUNTO_ID, nombre: 'Conjunto de pruebas E2E', vigente: true }],
      copias: [],
      solicitudes: [],
      diasRetencionCopia: 7,
    };
    e.en('GET', '/me/datos', () => datos)
      .en('POST', '/me/datos/copias', () => {
        datos = { ...datos, copias: [copia()] };
        return datos.copias[0];
      })
      .en('POST', '/me/datos/solicitudes', () => {
        datos = { ...datos, solicitudes: [solicitud()] };
        return datos.solicitudes[0];
      });

    await e.iniciar('/cuenta/perfil');
    await page.getByRole('link', { name: 'Ir a Mis datos' }).click();
    await expect(page.getByRole('heading', { name: 'Mis datos', level: 1 })).toBeVisible();
    await expect(page.getByText('durante 7 días')).toBeVisible();

    await page.getByRole('button', { name: 'Preparar una copia' }).click();
    await expect(page.getByRole('button', { name: 'Preparando tu copia…' })).toBeDisabled();
    expect(e.enviadas('POST', '/me/datos/copias')).toHaveLength(1);

    await page.getByRole('combobox', { name: 'Tipo de solicitud' }).click();
    await page.getByRole('option', { name: 'Supresión' }).click();
    await expect(page.getByText('Se conserva solo lo que la ley obliga')).toBeVisible();
    await page.getByLabel('Descripción').fill('Quiero que borren mis datos del conjunto.');
    await page.getByRole('button', { name: 'Radicar' }).click();
    await expect(page.getByText(/Solicitud radicada con el número HD-/)).toBeVisible();
    expect(e.enviadas('POST', '/me/datos/solicitudes')[0].cuerpo).toEqual({
      conjuntoId: CONJUNTO_ID,
      tipo: 'SUPRESION',
      descripcion: 'Quiero que borren mis datos del conjunto.',
    });
    await expect(page.getByText('Respuesta a más tardar el')).toBeVisible();

    // Cuando la copia está lista se descarga con un enlace firmado.
    datos = {
      ...datos,
      copias: [copia({ estado: 'LISTA', expiraEn: new Date().toISOString(), tamanoBytes: 2048 })],
    };
    e.en('GET', `/me/datos/copias/${COPIA_ID}/descarga`, () => ({
      url: `${new URL(page.url()).origin}/copia-e2e.zip`,
    }));
    await page.reload();
    await expect(page.getByText('Lista para descargar')).toBeVisible();
    const pestana = page.waitForEvent('popup');
    await page.getByRole('button', { name: 'Descargar' }).click();
    await (await pestana).close();
    expect(e.enviadas('GET', `/me/datos/copias/${COPIA_ID}/descarga`)).toHaveLength(1);
  });

  test('la administración ve la alerta de vencimiento y aplica la supresión', async ({ page }) => {
    const e = new Escenario(page, perfil('Admin', ['ADMIN']));
    let detalle: DetalleSolicitudTitular = {
      solicitud: solicitud(),
      alcance: {
        obligaciones: ['Torre 1 101: propietario inscrito (registro de propietarios, Ley 675)'],
        familiares: ['Beto Familiar'],
        rolesVigentes: [],
      },
      diasHabilesRestantes: 1,
      porVencer: true,
    };
    e.en('GET', '/solicitudes-titular', () => [{ ...detalle, alcance: null }]).en(
      'GET',
      `/solicitudes-titular/${SOLICITUD_ID}`,
      () => detalle,
    );
    e.en('POST', `/solicitudes-titular/${SOLICITUD_ID}/respuesta`, () => {
      detalle = {
        ...detalle,
        alcance: null,
        porVencer: false,
        solicitud: solicitud({
          estado: 'RESUELTA',
          respuesta: 'Suprimimos tus datos salvo el registro de propietarios.',
          respondidaPor: 'Admin',
          resueltaEn: new Date().toISOString(),
          conservado: ['Registro de propietarios (Ley 675 de 2001)'],
          supresionAplicadaEn: new Date().toISOString(),
        }),
      };
      return detalle;
    });

    await e.iniciar('/solicitudes-titular');
    await expect(page.getByRole('status').filter({ hasText: 'Solicitudes por vencer' })).toContainText('Solicitudes por vencer o vencidas: 1');
    await expect(page.getByText('Vence en 1 día hábil')).toBeVisible();
    await page.getByRole('link', { name: /HD-/ }).click();

    await expect(page.getByRole('heading', { name: 'Alcance de la supresión' })).toBeVisible();
    await expect(page.getByText('La supresión será parcial')).toBeVisible();
    await expect(page.getByText(/Beto Familiar/)).toBeVisible();
    await page
      .getByLabel('Respuesta al titular')
      .fill('Suprimimos tus datos salvo el registro de propietarios.');
    await page.getByRole('button', { name: 'Procede: aplicar la supresión' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Aplicar' }).click();

    await expect(page.getByRole('heading', { name: 'Lo que se conserva y por qué' })).toBeVisible();
    expect(e.enviadas('POST', `/solicitudes-titular/${SOLICITUD_ID}/respuesta`)[0].cuerpo).toEqual({
      procede: true,
      respuesta: 'Suprimimos tus datos salvo el registro de propietarios.',
    });
  });

  test('tuCasa atiende las solicitudes de la plataforma', async ({ page }) => {
    const e = new Escenario(page, { ...perfil('Plataforma', []), superAdmin: true });
    const vencida: DetalleSolicitudTitular = {
      solicitud: solicitud({
        conjuntoId: null,
        conjuntoNombre: null,
        tipo: 'CONSULTA',
        radicado: `HDP-${new Date().getFullYear()}-0001`,
        venceEl: fechaEn(-3),
      }),
      alcance: null,
      diasHabilesRestantes: -2,
      porVencer: true,
    };
    e.en('GET', '/plataforma/solicitudes-titular', () => [vencida]).en(
      'GET',
      `/plataforma/solicitudes-titular/${SOLICITUD_ID}`,
      () => vencida,
    );
    await e.iniciar('/plataforma/solicitudes-titular');
    await expect(page.getByText('Vencida hace 2 días hábiles')).toBeVisible();
    await expect(page.getByRole('cell', { name: 'Toda la plataforma' })).toBeVisible();
    await page.getByRole('link', { name: /HDP-/ }).click();
    await expect(page).toHaveURL(new RegExp(`/plataforma/solicitudes-titular/${SOLICITUD_ID}$`));
    // Vencida: ya no se puede prorrogar.
    await expect(page.getByRole('button', { name: 'Resolver' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Prorrogar plazo' })).toHaveCount(0);
  });
});
