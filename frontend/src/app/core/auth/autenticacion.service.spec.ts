import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AutenticacionService, rutaDelPaso } from './autenticacion.service';
import { CLIENTE_IDENTIDAD, type ClienteIdentidad, type PasoIngreso } from './identidad';

function clienteDoble(): { [K in keyof ClienteIdentidad]: ReturnType<typeof vi.fn> } {
  return {
    iniciarSesion: vi.fn(),
    responderReto: vi.fn(),
    haySesion: vi.fn(),
    tokenAcceso: vi.fn(),
    cerrarSesion: vi.fn(),
    solicitarRecuperacion: vi.fn(),
    confirmarRecuperacion: vi.fn(),
    cambiarContrasena: vi.fn(),
    prepararTotp: vi.fn(),
    activarTotp: vi.fn(),
    desactivarTotp: vi.fn(),
    totpActivo: vi.fn(),
    cambiarEmail: vi.fn(),
    confirmarEmail: vi.fn(),
  };
}

describe('AutenticacionService', () => {
  let cliente: ReturnType<typeof clienteDoble>;
  let servicio: AutenticacionService;

  beforeEach(() => {
    cliente = clienteDoble();
    TestBed.configureTestingModule({ providers: [{ provide: CLIENTE_IDENTIDAD, useValue: cliente }] });
    servicio = TestBed.inject(AutenticacionService);
  });

  it('recuerda el reto pendiente y lo limpia al terminar', async () => {
    const reto: PasoIngreso = { tipo: 'CONFIGURAR_MFA', totp: { uri: 'otpauth://totp/x', secreto: 'S' } };
    cliente.iniciarSesion.mockResolvedValue(reto);
    cliente.responderReto.mockResolvedValue({ tipo: 'LISTO' });

    await servicio.iniciarSesion('persona@pruebas.example.com', 'Clave12345');
    expect(servicio.paso()).toEqual(reto);
    expect(servicio.totpPendiente).toEqual(reto.totp);

    await servicio.responderReto('123456');
    expect(servicio.paso()).toBeNull();
  });

  it('usa el correo del flujo de recuperación', async () => {
    await servicio.solicitarRecuperacion('persona@pruebas.example.com');
    await servicio.confirmarRecuperacion('123456', 'Nueva12345');
    expect(cliente.confirmarRecuperacion).toHaveBeenCalledWith(
      'persona@pruebas.example.com',
      '123456',
      'Nueva12345',
    );
  });
});

describe('rutaDelPaso', () => {
  it('lleva cada reto a su pantalla', () => {
    expect(rutaDelPaso({ tipo: 'NUEVA_CONTRASENA' })).toBe('/auth/nueva-contrasena');
    expect(rutaDelPaso({ tipo: 'VERIFICAR_MFA' })).toBe('/auth/verificar-mfa');
    expect(rutaDelPaso({ tipo: 'LISTO' })).toBe('/');
  });
});
