import { expect, test, type Page } from '@playwright/test';
import {
  autenticado,
  CognitoSimulado,
  ErrorCognito,
  navegaciones,
  reto,
  retoContrasena,
} from './soporte/cognito';
import { Escenario, perfil } from './soporte/escenario';

/**
 * Criterio 33: ingreso, primer ingreso, MFA, recuperación y cambio de contraseña funcionan de
 * punta a punta solo con pantallas de tuCasa. Cognito se reemplaza por un doble de su API; la
 * app nunca debe abrir la interfaz alojada de AWS.
 */
const EMAIL = 'gloria.guarda@e2e.local';
const USUARIO = 'usuario-e2e';
const CONTRASENA = 'Temporal-2026x';
const NUEVA = 'MiCasaSegura2026';
const SECRETO_TOTP = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';

function guarda(page: Page): Escenario {
  return new Escenario(page, perfil('Gloria Guarda', ['GUARD']))
    .en('GET', '/porteria/accesos', () => [])
    .en('GET', '/porteria/trasteos', () => []);
}

/** Toda navegación del marco principal ocurre en la app, nunca en un dominio de AWS. */
function soloRutasDeLaApp(page: Page, urls: string[]): void {
  const origen = new URL(page.url()).origin;
  expect(urls.length).toBeGreaterThan(0);
  for (const url of urls) {
    expect(new URL(url).origin).toBe(origen);
    expect(url).not.toMatch(/amazoncognito\.com|amazonaws\.com/);
  }
}

async function ingresar(page: Page, contrasena = CONTRASENA): Promise<void> {
  await page.getByLabel('Correo electrónico').fill(EMAIL);
  await page.getByLabel('Contraseña').fill(contrasena);
  await page.getByRole('button', { name: 'Ingresar' }).click();
}

function retoRespondido(cognito: CognitoSimulado, nombre: string): Record<string, unknown> {
  const respuesta = cognito
    .enviadas('RespondToAuthChallenge')
    .find((c) => c['ChallengeName'] === nombre);
  expect(respuesta, `RespondToAuthChallenge ${nombre}`).toBeDefined();
  return respuesta!;
}

test.describe('Identidad con pantallas propias de tuCasa', () => {
  test('ingresa con correo y contraseña', async ({ page }) => {
    const urls = navegaciones(page);
    const cognito = new CognitoSimulado(page)
      .en('InitiateAuth', () => retoContrasena(USUARIO))
      .en('RespondToAuthChallenge', () => autenticado(USUARIO));
    await cognito.instalar();
    // Sin sesión, la raíz es la página de venta; de ahí se entra con «Ingresar».
    await guarda(page)
      .en('GET', '/publico/tarifa', () => ({ plan: null, contacto: null }))
      .iniciarSinSesion('/');
    await page.getByRole('link', { name: 'Ingresar', exact: true }).click();

    await expect(page).toHaveURL(/\/auth\/login$/);
    await expect(page.getByRole('heading', { name: 'Ingresar a tuCasa' })).toBeVisible();
    await ingresar(page);

    await expect(page.getByRole('heading', { name: 'Portería' })).toBeVisible();
    await expect(page).toHaveURL(/\/porteria$/);
    expect(cognito.enviadas('InitiateAuth')[0]).toMatchObject({
      AuthFlow: 'USER_SRP_AUTH',
      AuthParameters: { USERNAME: EMAIL },
    });
    expect(retoRespondido(cognito, 'PASSWORD_VERIFIER')).toMatchObject({
      ChallengeResponses: { USERNAME: USUARIO },
    });
    soloRutasDeLaApp(page, urls);
  });

  test('una contraseña incorrecta se informa en la misma pantalla', async ({ page }) => {
    const urls = navegaciones(page);
    const cognito = new CognitoSimulado(page)
      .en('InitiateAuth', () => retoContrasena(USUARIO))
      .en(
        'RespondToAuthChallenge',
        () => new ErrorCognito('NotAuthorizedException', 'Incorrect username or password.'),
      );
    await cognito.instalar();
    await guarda(page).iniciarSinSesion('/auth/login');

    await ingresar(page, 'NoEsLaClave1');
    await expect(page.getByRole('alert')).toHaveText('Correo o contraseña incorrectos.');
    await expect(page).toHaveURL(/\/auth\/login$/);
    soloRutasDeLaApp(page, urls);
  });

  test('ingresa con el código de la app autenticadora', async ({ page }) => {
    const urls = navegaciones(page);
    const cognito = new CognitoSimulado(page)
      .en('InitiateAuth', () => retoContrasena(USUARIO))
      .en('RespondToAuthChallenge', (c) =>
        c['ChallengeName'] === 'PASSWORD_VERIFIER'
          ? reto('SOFTWARE_TOKEN_MFA')
          : autenticado(USUARIO),
      );
    await cognito.instalar();
    await guarda(page).iniciarSinSesion('/auth/login');

    await ingresar(page);
    await expect(page).toHaveURL(/\/auth\/verificar-mfa$/);
    await expect(page.getByText('Ingresa el código de tu app autenticadora.')).toBeVisible();
    await page.getByLabel('Código de 6 dígitos').fill('123456');
    await page.getByRole('button', { name: 'Verificar' }).click();

    await expect(page.getByRole('heading', { name: 'Portería' })).toBeVisible();
    expect(retoRespondido(cognito, 'SOFTWARE_TOKEN_MFA')).toMatchObject({
      Session: 'sesion-SOFTWARE_TOKEN_MFA',
      ChallengeResponses: { SOFTWARE_TOKEN_MFA_CODE: '123456' },
    });
    soloRutasDeLaApp(page, urls);
  });

  test('primer ingreso: reemplaza la contraseña temporal y configura la app autenticadora', async ({
    page,
  }) => {
    const urls = navegaciones(page);
    const cognito = new CognitoSimulado(page)
      .en('InitiateAuth', () => retoContrasena(USUARIO))
      .en('RespondToAuthChallenge', (c) => {
        switch (c['ChallengeName']) {
          case 'PASSWORD_VERIFIER':
            return reto('NEW_PASSWORD_REQUIRED', {
              USER_ID_FOR_SRP: USUARIO,
              requiredAttributes: '[]',
              userAttributes: JSON.stringify({ email: EMAIL }),
            });
          case 'NEW_PASSWORD_REQUIRED':
            return reto('MFA_SETUP', { MFAS_CAN_SETUP: '["SOFTWARE_TOKEN_MFA"]' });
          default:
            return autenticado(USUARIO);
        }
      })
      .en('AssociateSoftwareToken', () => ({
        SecretCode: SECRETO_TOTP,
        Session: 'sesion-asociada',
      }))
      .en('VerifySoftwareToken', () => ({ Status: 'SUCCESS', Session: 'sesion-verificada' }));
    await cognito.instalar();
    await guarda(page).iniciarSinSesion('/auth/login');

    await ingresar(page);
    await expect(page).toHaveURL(/\/auth\/nueva-contrasena$/);
    await expect(page.getByText('Es tu primer ingreso a tuCasa.')).toBeVisible();
    await page.getByLabel('Nueva contraseña').fill(NUEVA);
    await page.getByLabel('Confirma la contraseña').fill(NUEVA);
    await page.getByRole('button', { name: 'Guardar y continuar' }).click();

    await expect(page).toHaveURL(/\/auth\/configurar-mfa$/);
    await expect(page.getByText(SECRETO_TOTP)).toBeVisible();
    await page.getByLabel('Código de 6 dígitos').fill('654321');
    await page.getByRole('button', { name: 'Activar' }).click();

    await expect(page.getByRole('heading', { name: 'Portería' })).toBeVisible();
    expect(retoRespondido(cognito, 'NEW_PASSWORD_REQUIRED')).toMatchObject({
      ChallengeResponses: { NEW_PASSWORD: NUEVA },
    });
    expect(cognito.enviadas('AssociateSoftwareToken')[0]).toMatchObject({
      Session: 'sesion-MFA_SETUP',
    });
    expect(cognito.enviadas('VerifySoftwareToken')[0]).toMatchObject({
      UserCode: '654321',
      Session: 'sesion-asociada',
    });
    expect(retoRespondido(cognito, 'MFA_SETUP')).toMatchObject({ Session: 'sesion-verificada' });
    soloRutasDeLaApp(page, urls);
  });

  test('recupera la contraseña con el código enviado al correo', async ({ page }) => {
    const urls = navegaciones(page);
    const cognito = new CognitoSimulado(page)
      .en('ForgotPassword', () => ({
        CodeDeliveryDetails: {
          Destination: 'g***@e***',
          DeliveryMedium: 'EMAIL',
          AttributeName: 'email',
        },
      }))
      .en('ConfirmForgotPassword', () => ({}));
    await cognito.instalar();
    await guarda(page).iniciarSinSesion('/auth/login');

    await page.getByRole('link', { name: '¿Olvidaste tu contraseña?' }).click();
    await expect(page).toHaveURL(/\/auth\/recuperar$/);
    await page.getByLabel('Correo electrónico').fill(EMAIL);
    await page.getByRole('button', { name: 'Enviar código' }).click();

    await expect(page).toHaveURL(/\/auth\/recuperar\/confirmar$/);
    await page.getByLabel('Código recibido').fill('246810');
    await page.getByLabel('Nueva contraseña').fill(NUEVA);
    await page.getByLabel('Confirma la contraseña').fill(NUEVA);
    await page.getByRole('button', { name: 'Cambiar contraseña' }).click();

    await expect(page).toHaveURL(/\/auth\/login$/);
    await expect(page.getByText('Contraseña actualizada. Ya puedes ingresar.')).toBeVisible();
    expect(cognito.enviadas('ForgotPassword')[0]).toMatchObject({ Username: EMAIL });
    expect(cognito.enviadas('ConfirmForgotPassword')[0]).toMatchObject({
      Username: EMAIL,
      ConfirmationCode: '246810',
      Password: NUEVA,
    });
    soloRutasDeLaApp(page, urls);
  });

  test('con la sesión iniciada cambia la contraseña y activa la app autenticadora', async ({
    page,
  }) => {
    const urls = navegaciones(page);
    let mfaActivo = false;
    const cognito = new CognitoSimulado(page)
      .en('GetUser', () => ({
        Username: USUARIO,
        UserAttributes: [{ Name: 'email', Value: EMAIL }],
        ...(mfaActivo
          ? {
              UserMFASettingList: ['SOFTWARE_TOKEN_MFA'],
              PreferredMfaSetting: 'SOFTWARE_TOKEN_MFA',
            }
          : {}),
      }))
      .en('ChangePassword', () => ({}))
      .en('AssociateSoftwareToken', () => ({ SecretCode: SECRETO_TOTP }))
      .en('VerifySoftwareToken', () => ({ Status: 'SUCCESS' }))
      .en('SetUserMFASettings', () => ({}))
      .en('SetUserMFAPreference', () => {
        mfaActivo = true;
        return {};
      });
    await cognito.instalar();
    await guarda(page).iniciar('/cuenta/seguridad');

    await expect(page.getByRole('heading', { name: 'Seguridad' })).toBeVisible();
    await expect(page.getByText('Inactiva')).toBeVisible();
    await page.getByLabel('Contraseña actual').fill(CONTRASENA);
    await page.getByLabel('Nueva contraseña', { exact: true }).fill(NUEVA);
    await page.getByLabel('Confirma la nueva contraseña').fill(NUEVA);
    await page.getByRole('button', { name: 'Cambiar contraseña' }).click();
    await expect(page.getByText('Contraseña actualizada.')).toBeVisible();
    expect(cognito.enviadas('ChangePassword')[0]).toMatchObject({
      PreviousPassword: CONTRASENA,
      ProposedPassword: NUEVA,
    });

    await page.getByRole('link', { name: 'Activar app autenticadora' }).click();
    await expect(page).toHaveURL(/\/auth\/configurar-mfa$/);
    await expect(page.getByText(SECRETO_TOTP)).toBeVisible();
    await page.getByLabel('Código de 6 dígitos').fill('112233');
    await page.getByRole('button', { name: 'Activar' }).click();

    await expect(page.getByRole('heading', { name: 'Portería' })).toBeVisible();
    expect(cognito.enviadas('VerifySoftwareToken')[0]).toMatchObject({ UserCode: '112233' });
    expect(cognito.enviadas('SetUserMFAPreference')[0]).toMatchObject({
      SoftwareTokenMfaSettings: { Enabled: true, PreferredMfa: true },
    });
    soloRutasDeLaApp(page, urls);
  });

  test('un SUPER_ADMIN sin la app autenticadora ingresa y pasa a configurarla', async ({
    page,
  }) => {
    // El guard de MFA consulta Cognito después de cargar el perfil: no debe romper la navegación.
    const cognito = new CognitoSimulado(page)
      .en('InitiateAuth', () => retoContrasena(USUARIO))
      .en('RespondToAuthChallenge', () => autenticado(USUARIO))
      .en('GetUser', () => ({ Username: USUARIO, UserAttributes: [], UserMFASettingList: [] }))
      .en('AssociateSoftwareToken', () => ({ SecretCode: SECRETO_TOTP }));
    await cognito.instalar();
    const plataforma = { ...perfil('Plataforma', []), superAdmin: true, mfaRequerido: true };
    await new Escenario(page, plataforma).iniciarSinSesion('/auth/login');

    await ingresar(page);

    await expect(page).toHaveURL(/\/auth\/configurar-mfa$/);
    await expect(page.getByText(SECRETO_TOTP)).toBeVisible();
    await expect(page.getByRole('alert')).toHaveCount(0);
    expect(cognito.enviadas('GetUser')).toHaveLength(1);
  });
});
