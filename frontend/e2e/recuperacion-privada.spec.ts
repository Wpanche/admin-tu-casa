import { expect, test, type Page } from '@playwright/test';
import { CognitoSimulado, ErrorCognito } from './soporte/cognito';
import { Escenario, perfil } from './soporte/escenario';

/** Criterio 34: la recuperación de contraseña no revela si un correo está registrado. */
const REGISTRADO = 'ana.residente@e2e.local';
const DESCONOCIDO = 'nadie@e2e.local';

interface Estado {
  readonly url: string;
  readonly pantalla: string;
  readonly alertas: number;
}

/** Pide el código para un correo y devuelve lo que la persona ve después. */
async function solicitar(page: Page, email: string): Promise<Estado> {
  await page.goto('/auth/recuperar');
  await page.getByLabel('Correo electrónico').fill(email);
  await page.getByRole('button', { name: 'Enviar código' }).click();
  await expect(page.getByRole('heading', { name: 'Nueva contraseña' })).toBeVisible();
  await expect(page.locator('mat-progress-bar')).toHaveCount(0);
  return {
    url: new URL(page.url()).pathname,
    pantalla: await page.locator('tc-marco-auth').innerText(),
    alertas: await page.getByRole('alert').count(),
  };
}

test('la recuperación responde igual para un correo registrado y uno desconocido', async ({
  page,
}) => {
  const cognito = new CognitoSimulado(page).en('ForgotPassword', (cuerpo) =>
    cuerpo['Username'] === REGISTRADO
      ? {
          CodeDeliveryDetails: {
            Destination: 'a***@e***',
            DeliveryMedium: 'EMAIL',
            AttributeName: 'email',
          },
        }
      : new ErrorCognito('UserNotFoundException', 'Username/client id combination not found.'),
  );
  await cognito.instalar();
  await new Escenario(page, perfil('Sin sesión', [])).iniciarSinSesion('/auth/login');

  const registrado = await solicitar(page, REGISTRADO);
  const desconocido = await solicitar(page, DESCONOCIDO);

  expect(cognito.enviadas('ForgotPassword').map((c) => c['Username'])).toEqual([
    REGISTRADO,
    DESCONOCIDO,
  ]);
  expect(registrado).toEqual({
    url: '/auth/recuperar/confirmar',
    pantalla: expect.stringContaining('Si el correo está registrado, te enviamos un código.'),
    alertas: 0,
  });
  expect(desconocido).toEqual(registrado);
});
