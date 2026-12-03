import { inject, Injectable, signal } from '@angular/core';
import { CLIENTE_IDENTIDAD, type ConfiguracionTotp, type PasoIngreso } from './identidad';

/**
 * Orquesta el inicio de sesión por pasos (contraseña, retos de Cognito) y
 * recuerda el estado entre pantallas.
 */
@Injectable({ providedIn: 'root' })
export class AutenticacionService {
  private readonly cliente = inject(CLIENTE_IDENTIDAD);

  /** Reto pendiente del inicio de sesión en curso. */
  readonly paso = signal<PasoIngreso | null>(null);
  /** Correo del flujo en curso (inicio de sesión o recuperación). */
  readonly email = signal('');

  get totpPendiente(): ConfiguracionTotp | null {
    const paso = this.paso();
    return paso?.tipo === 'CONFIGURAR_MFA' ? paso.totp : null;
  }

  async iniciarSesion(email: string, contrasena: string): Promise<PasoIngreso> {
    this.email.set(email);
    return this.registrar(await this.cliente.iniciarSesion(email, contrasena));
  }

  async responderReto(respuesta: string): Promise<PasoIngreso> {
    return this.registrar(await this.cliente.responderReto(respuesta));
  }

  private registrar(paso: PasoIngreso): PasoIngreso {
    this.paso.set(paso.tipo === 'LISTO' ? null : paso);
    return paso;
  }

  haySesion(): Promise<boolean> {
    return this.cliente.haySesion();
  }

  tokenAcceso(): Promise<string | null> {
    return this.cliente.tokenAcceso();
  }

  async cerrarSesion(global = false): Promise<void> {
    this.paso.set(null);
    await this.cliente.cerrarSesion(global);
  }

  async solicitarRecuperacion(email: string): Promise<void> {
    this.email.set(email);
    await this.cliente.solicitarRecuperacion(email);
  }

  confirmarRecuperacion(codigo: string, contrasena: string): Promise<void> {
    return this.cliente.confirmarRecuperacion(this.email(), codigo, contrasena);
  }
}

/** Ruta de la pantalla que atiende cada paso del inicio de sesión. */
export function rutaDelPaso(paso: PasoIngreso): string {
  switch (paso.tipo) {
    case 'LISTO':
      return '/';
    case 'NUEVA_CONTRASENA':
      return '/auth/nueva-contrasena';
    case 'CONFIGURAR_MFA':
      return '/auth/configurar-mfa';
    case 'VERIFICAR_MFA':
      return '/auth/verificar-mfa';
    case 'RESTABLECER_CONTRASENA':
      return '/auth/recuperar';
  }
}
