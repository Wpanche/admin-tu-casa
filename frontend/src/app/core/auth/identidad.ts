import { InjectionToken } from '@angular/core';

/** Siguiente paso del inicio de sesión según el reto que devuelve el proveedor de identidad. */
export type PasoIngreso =
  | { readonly tipo: 'LISTO' }
  | { readonly tipo: 'NUEVA_CONTRASENA' }
  | { readonly tipo: 'CONFIGURAR_MFA'; readonly totp: ConfiguracionTotp }
  | { readonly tipo: 'VERIFICAR_MFA' }
  | { readonly tipo: 'RESTABLECER_CONTRASENA' };

export interface ConfiguracionTotp {
  /** URI otpauth:// para el código QR. */
  readonly uri: string;
  /** Clave para ingresarla a mano en la app autenticadora. */
  readonly secreto: string;
}

export type ResultadoCambioEmail = 'CONFIRMAR_CODIGO' | 'LISTO';

/** Motivo de un error del proveedor de identidad, independiente de su SDK. */
export type MotivoErrorIdentidad =
  | 'CREDENCIALES_INVALIDAS'
  | 'INVITACION_VENCIDA'
  | 'CODIGO_INVALIDO'
  | 'CODIGO_VENCIDO'
  | 'CONTRASENA_DEBIL'
  | 'DEMASIADOS_INTENTOS'
  | 'SESION_VENCIDA'
  | 'DESCONOCIDO';

export class ErrorIdentidad extends Error {
  constructor(
    readonly motivo: MotivoErrorIdentidad,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

/**
 * Puerto hacia el proveedor de identidad (Cognito). Las pantallas y los servicios
 * dependen de esta abstracción, no del SDK.
 */
export interface ClienteIdentidad {
  iniciarSesion(email: string, contrasena: string): Promise<PasoIngreso>;
  responderReto(respuesta: string): Promise<PasoIngreso>;
  haySesion(): Promise<boolean>;
  tokenAcceso(): Promise<string | null>;
  cerrarSesion(global: boolean): Promise<void>;
  solicitarRecuperacion(email: string): Promise<void>;
  confirmarRecuperacion(email: string, codigo: string, contrasena: string): Promise<void>;
  cambiarContrasena(actual: string, nueva: string): Promise<void>;
  prepararTotp(email: string): Promise<ConfiguracionTotp>;
  activarTotp(codigo: string): Promise<void>;
  desactivarTotp(): Promise<void>;
  totpActivo(): Promise<boolean>;
  cambiarEmail(email: string): Promise<ResultadoCambioEmail>;
  confirmarEmail(codigo: string): Promise<void>;
}

export const CLIENTE_IDENTIDAD = new InjectionToken<ClienteIdentidad>('CLIENTE_IDENTIDAD');
