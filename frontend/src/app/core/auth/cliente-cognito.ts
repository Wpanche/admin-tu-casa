import type { SignInOutput } from 'aws-amplify/auth';
import type { ConfiguracionApp } from '../config/configuracion';
import {
  ErrorIdentidad,
  type ClienteIdentidad,
  type ConfiguracionTotp,
  type MotivoErrorIdentidad,
  type PasoIngreso,
  type ResultadoCambioEmail,
} from './identidad';

/** Nombre con el que la cuenta aparece en la app autenticadora. */
const EMISOR_TOTP = 'tuCasa';

type AuthAmplify = typeof import('./amplify');

let configuracion: ConfiguracionApp | null = null;
let carga: Promise<AuthAmplify> | null = null;

/**
 * Amplify pesa cerca de 180 kB: se descarga aparte, no en el paquete inicial. La descarga empieza
 * en `configurarCognito` (antes del arranque de Angular), así llega casi a la par con la app.
 */
function auth(): Promise<AuthAmplify> {
  carga ??= import('./amplify')
    .then((modulo) => {
      if (!configuracion) throw new Error('Cognito sin configurar');
      modulo.Amplify.configure({
        Auth: {
          Cognito: {
            userPoolId: configuracion.cognito.userPoolId,
            userPoolClientId: configuracion.cognito.clientId,
            loginWith: { email: true },
          },
        },
      });
      return modulo;
    })
    .catch((error: unknown) => {
      // Sin red, por ejemplo: el siguiente intento vuelve a descargarlo.
      carga = null;
      throw error;
    });
  return carga;
}

export function configurarCognito(config: ConfiguracionApp): void {
  configuracion = config;
  auth().catch(() => undefined);
}

const MENSAJES: Record<MotivoErrorIdentidad, string> = {
  CREDENCIALES_INVALIDAS: 'Correo o contraseña incorrectos.',
  INVITACION_VENCIDA: 'Tu invitación venció. Pide al administrador que la reenvíe.',
  CODIGO_INVALIDO: 'El código no es correcto.',
  CODIGO_VENCIDO: 'El código venció. Solicita uno nuevo.',
  CONTRASENA_DEBIL: 'La contraseña no cumple la política de seguridad.',
  DEMASIADOS_INTENTOS: 'Demasiados intentos. Espera unos minutos y vuelve a intentarlo.',
  SESION_VENCIDA: 'La sesión de inicio venció. Vuelve a ingresar.',
  DESCONOCIDO: 'No pudimos completar la operación. Intenta de nuevo.',
};

function motivoDe(error: unknown): MotivoErrorIdentidad {
  const nombre = error instanceof Error ? error.name : '';
  const mensaje = error instanceof Error ? error.message : '';
  switch (nombre) {
    case 'NotAuthorizedException':
      if (/temporary password has expired/i.test(mensaje)) return 'INVITACION_VENCIDA';
      if (/session is expired|invalid session/i.test(mensaje)) return 'SESION_VENCIDA';
      return 'CREDENCIALES_INVALIDAS';
    case 'UserNotFoundException':
      return 'CREDENCIALES_INVALIDAS';
    case 'CodeMismatchException':
    case 'EnableSoftwareTokenMFAException':
      return 'CODIGO_INVALIDO';
    case 'ExpiredCodeException':
      return 'CODIGO_VENCIDO';
    case 'InvalidPasswordException':
      return 'CONTRASENA_DEBIL';
    case 'LimitExceededException':
    case 'TooManyRequestsException':
    case 'TooManyFailedAttemptsException':
      return 'DEMASIADOS_INTENTOS';
    default:
      return 'DESCONOCIDO';
  }
}

/**
 * Errores de `ForgotPassword` que delatan si el correo existe (cuenta inexistente, sin correo
 * verificado o con la invitación sin usar). El User Pool ya los oculta; la app tampoco los muestra.
 */
const ERRORES_QUE_REVELAN_CUENTA = new Set([
  'UserNotFoundException',
  'InvalidParameterException',
  'NotAuthorizedException',
]);

async function traducir<T>(operacion: () => Promise<T>): Promise<T> {
  try {
    return await operacion();
  } catch (error) {
    if (error instanceof ErrorIdentidad) throw error;
    const motivo = motivoDe(error);
    throw new ErrorIdentidad(motivo, MENSAJES[motivo]);
  }
}

/** Implementación del puerto de identidad con `aws-amplify/auth` (Cognito, SRP). */
export class ClienteCognito implements ClienteIdentidad {
  private emailEnCurso = '';

  iniciarSesion(email: string, contrasena: string): Promise<PasoIngreso> {
    return traducir(async () => {
      const { signIn, signOut } = await auth();
      if (await this.haySesion()) await signOut();
      this.emailEnCurso = email;
      return this.paso(await signIn({ username: email, password: contrasena }));
    });
  }

  responderReto(respuesta: string): Promise<PasoIngreso> {
    return traducir(async () => {
      const { confirmSignIn } = await auth();
      return this.paso(await confirmSignIn({ challengeResponse: respuesta }));
    });
  }

  private async paso(salida: SignInOutput): Promise<PasoIngreso> {
    const siguiente = salida.nextStep;
    switch (siguiente.signInStep) {
      case 'DONE':
        return { tipo: 'LISTO' };
      case 'CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED':
        return { tipo: 'NUEVA_CONTRASENA' };
      case 'CONTINUE_SIGN_IN_WITH_TOTP_SETUP':
        return {
          tipo: 'CONFIGURAR_MFA',
          totp: {
            uri: siguiente.totpSetupDetails.getSetupUri(EMISOR_TOTP, this.emailEnCurso).toString(),
            secreto: siguiente.totpSetupDetails.sharedSecret,
          },
        };
      case 'CONTINUE_SIGN_IN_WITH_MFA_SELECTION':
      case 'CONTINUE_SIGN_IN_WITH_MFA_SETUP_SELECTION': {
        // tuCasa solo usa app autenticadora (TOTP).
        const { confirmSignIn } = await auth();
        return this.paso(await confirmSignIn({ challengeResponse: 'TOTP' }));
      }
      case 'CONFIRM_SIGN_IN_WITH_TOTP_CODE':
        return { tipo: 'VERIFICAR_MFA' };
      case 'RESET_PASSWORD':
        return { tipo: 'RESTABLECER_CONTRASENA' };
      default:
        throw new ErrorIdentidad('DESCONOCIDO', 'Paso de inicio de sesión no soportado.');
    }
  }

  async haySesion(): Promise<boolean> {
    return (await this.tokenAcceso()) !== null;
  }

  async tokenAcceso(): Promise<string | null> {
    try {
      const { fetchAuthSession } = await auth();
      const sesion = await fetchAuthSession();
      return sesion.tokens?.accessToken.toString() ?? null;
    } catch {
      return null;
    }
  }

  cerrarSesion(global: boolean): Promise<void> {
    return traducir(async () => (await auth()).signOut({ global }));
  }

  solicitarRecuperacion(email: string): Promise<void> {
    return traducir(async () => {
      const { resetPassword } = await auth();
      try {
        await resetPassword({ username: email });
      } catch (error) {
        // Igual exista o no la cuenta: la recuperación no revela qué correos están registrados.
        if (!(error instanceof Error && ERRORES_QUE_REVELAN_CUENTA.has(error.name))) throw error;
      }
    });
  }

  confirmarRecuperacion(email: string, codigo: string, contrasena: string): Promise<void> {
    return traducir(async () => {
      const { confirmResetPassword } = await auth();
      await confirmResetPassword({ username: email, confirmationCode: codigo, newPassword: contrasena });
    });
  }

  cambiarContrasena(actual: string, nueva: string): Promise<void> {
    return traducir(async () => (await auth()).updatePassword({ oldPassword: actual, newPassword: nueva }));
  }

  prepararTotp(email: string): Promise<ConfiguracionTotp> {
    return traducir(async () => {
      const detalles = await (await auth()).setUpTOTP();
      return { uri: detalles.getSetupUri(EMISOR_TOTP, email).toString(), secreto: detalles.sharedSecret };
    });
  }

  activarTotp(codigo: string): Promise<void> {
    return traducir(async () => {
      const { verifyTOTPSetup, updateMFAPreference } = await auth();
      await verifyTOTPSetup({ code: codigo });
      await updateMFAPreference({ totp: 'PREFERRED' });
    });
  }

  desactivarTotp(): Promise<void> {
    return traducir(async () => (await auth()).updateMFAPreference({ totp: 'DISABLED' }));
  }

  totpActivo(): Promise<boolean> {
    return traducir(async () => {
      const { fetchMFAPreference } = await auth();
      return (await fetchMFAPreference()).enabled?.includes('TOTP') ?? false;
    });
  }

  cambiarEmail(email: string): Promise<ResultadoCambioEmail> {
    return traducir(async () => {
      const { updateUserAttribute } = await auth();
      const salida = await updateUserAttribute({ userAttribute: { attributeKey: 'email', value: email } });
      return salida.nextStep.updateAttributeStep === 'CONFIRM_ATTRIBUTE_WITH_CODE'
        ? 'CONFIRMAR_CODIGO'
        : 'LISTO';
    });
  }

  confirmarEmail(codigo: string): Promise<void> {
    return traducir(async () => {
      const { confirmUserAttribute } = await auth();
      await confirmUserAttribute({ userAttributeKey: 'email', confirmationCode: codigo });
    });
  }
}
