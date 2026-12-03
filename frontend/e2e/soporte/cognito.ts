import type { Page, Route } from '@playwright/test';
import { REGION_COGNITO, token } from './escenario';

/** Endpoint del API de Cognito al que llama `aws-amplify/auth` (no la interfaz alojada). */
const ENDPOINT = `https://cognito-idp.${REGION_COGNITO}.amazonaws.com/`;

export interface LlamadaCognito {
  readonly operacion: string;
  readonly cuerpo: Record<string, unknown>;
}

/** Error con el formato del API de Cognito (`__type` + `message`). */
export class ErrorCognito {
  constructor(
    readonly tipo: string,
    readonly mensaje: string,
  ) {}
}

type ManejadorCognito = (cuerpo: Record<string, unknown>) => unknown;

/** Reto SRP inicial: la app calcula la firma con estos valores; el doble no la verifica. */
export function retoContrasena(usuario: string): unknown {
  return {
    ChallengeName: 'PASSWORD_VERIFIER',
    ChallengeParameters: {
      SALT: 'a1b2c3d4e5f60718',
      SECRET_BLOCK: Buffer.from('bloque-secreto-e2e').toString('base64'),
      SRP_B: 'f'.repeat(64),
      USERNAME: usuario,
      USER_ID_FOR_SRP: usuario,
    },
  };
}

/** Reto intermedio del inicio de sesión. */
export function reto(nombre: string, parametros: Record<string, string> = {}): unknown {
  return { ChallengeName: nombre, Session: `sesion-${nombre}`, ChallengeParameters: parametros };
}

/** Fin del inicio de sesión: tokens que la app guarda y usa contra el API. */
export function autenticado(usuario: string): unknown {
  return {
    ChallengeParameters: {},
    AuthenticationResult: {
      AccessToken: token(usuario, 'access'),
      IdToken: token(usuario, 'id'),
      RefreshToken: 'refresh-e2e',
      ExpiresIn: 3600,
      TokenType: 'Bearer',
    },
  };
}

/**
 * Doble del API de Cognito: responde cada operación según el encabezado `X-Amz-Target`
 * (`AWSCognitoIdentityProviderService.<Operacion>`) y registra lo que la app envió.
 */
export class CognitoSimulado {
  readonly llamadas: LlamadaCognito[] = [];
  private readonly operaciones = new Map<string, ManejadorCognito>();

  constructor(private readonly page: Page) {}

  en(operacion: string, manejador: ManejadorCognito): this {
    this.operaciones.set(operacion, manejador);
    return this;
  }

  enviadas(operacion: string): Record<string, unknown>[] {
    return this.llamadas.filter((l) => l.operacion === operacion).map((l) => l.cuerpo);
  }

  async instalar(): Promise<void> {
    await this.page.route(`${ENDPOINT}**`, (route) => this.responder(route));
  }

  private async responder(route: Route): Promise<void> {
    const peticion = route.request();
    const objetivo = (await peticion.headerValue('x-amz-target')) ?? '';
    const operacion = objetivo.split('.').pop() ?? '';
    const cuerpo = (peticion.postDataJSON() ?? {}) as Record<string, unknown>;
    this.llamadas.push({ operacion, cuerpo });
    const manejador = this.operaciones.get(operacion);
    const resultado = manejador
      ? manejador(cuerpo)
      : new ErrorCognito('InternalErrorException', `Sin respuesta definida para ${operacion}`);
    if (resultado instanceof ErrorCognito) {
      await route.fulfill({
        status: 400,
        headers: {
          'x-amzn-errortype': `${resultado.tipo}:`,
          'content-type': 'application/x-amz-json-1.1',
        },
        body: JSON.stringify({ __type: resultado.tipo, message: resultado.mensaje }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      headers: { 'content-type': 'application/x-amz-json-1.1' },
      body: JSON.stringify(resultado ?? {}),
    });
  }
}

/**
 * Registra cada URL que carga el marco principal, para verificar que el flujo nunca sale de
 * la app (p. ej. hacia la interfaz alojada de Cognito en `*.amazoncognito.com`).
 */
export function navegaciones(page: Page): string[] {
  const urls: string[] = [];
  page.on('framenavigated', (marco) => {
    if (marco === page.mainFrame()) urls.push(marco.url());
  });
  return urls;
}
