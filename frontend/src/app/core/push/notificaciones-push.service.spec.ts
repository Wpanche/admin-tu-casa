import { TestBed } from '@angular/core/testing';
import { SwPush } from '@angular/service-worker';
import { BehaviorSubject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PushApi } from '../api/push-api';
import { NotificacionesPushService, PushNoDisponible } from './notificaciones-push.service';

const SUSCRIPCION = {
  endpoint: 'https://push.pruebas.example.com/abc',
  toJSON: () => ({ endpoint: 'https://push.pruebas.example.com/abc', keys: { p256dh: 'p', auth: 'a' } }),
} as unknown as PushSubscription;

describe('NotificacionesPushService', () => {
  let api: Record<'llavePublica' | 'suscribir' | 'darDeBaja' | 'cobertura', ReturnType<typeof vi.fn>>;
  let sw: { isEnabled: boolean; subscription: BehaviorSubject<PushSubscription | null>; requestSubscription: ReturnType<typeof vi.fn>; unsubscribe: ReturnType<typeof vi.fn> };
  let permiso: NotificationPermission;

  function crear(): NotificacionesPushService {
    TestBed.configureTestingModule({
      providers: [
        { provide: PushApi, useValue: api },
        { provide: SwPush, useValue: sw },
      ],
    });
    return TestBed.inject(NotificacionesPushService);
  }

  beforeEach(() => {
    permiso = 'default';
    vi.stubGlobal('Notification', {
      get permission() {
        return permiso;
      },
    });
    vi.stubGlobal('PushManager', class {});
    api = { llavePublica: vi.fn(), suscribir: vi.fn(), darDeBaja: vi.fn(), cobertura: vi.fn() };
    sw = {
      isEnabled: true,
      subscription: new BehaviorSubject<PushSubscription | null>(null),
      requestSubscription: vi.fn(),
      unsubscribe: vi.fn(),
    };
  });

  afterEach(() => vi.unstubAllGlobals());

  it('activa: suscribe el navegador con la llave del servidor y registra la suscripción', async () => {
    api.llavePublica.mockResolvedValue('LLAVE');
    sw.requestSubscription.mockImplementation(async () => {
      permiso = 'granted';
      return SUSCRIPCION;
    });
    const servicio = crear();

    await servicio.activar();

    expect(sw.requestSubscription).toHaveBeenCalledWith({ serverPublicKey: 'LLAVE' });
    expect(api.suscribir).toHaveBeenCalledWith(SUSCRIPCION.toJSON());
    expect(servicio.suscrito()).toBe(true);
    expect(servicio.permiso()).toBe('granted');
  });

  it('sin llave configurada en el servidor no pide permiso', async () => {
    api.llavePublica.mockResolvedValue('');
    const servicio = crear();

    await expect(servicio.activar()).rejects.toBeInstanceOf(PushNoDisponible);
    expect(sw.requestSubscription).not.toHaveBeenCalled();
  });

  it('si el usuario bloquea el permiso lo informa y no registra nada', async () => {
    api.llavePublica.mockResolvedValue('LLAVE');
    sw.requestSubscription.mockImplementation(async () => {
      permiso = 'denied';
      throw new DOMException('denegado', 'NotAllowedError');
    });
    const servicio = crear();

    await expect(servicio.activar()).rejects.toThrow(/Bloqueaste/);
    expect(api.suscribir).not.toHaveBeenCalled();
    expect(servicio.puedeActivar()).toBe(false);
  });

  it('desactiva: da de baja en el servidor y en el navegador', async () => {
    sw.subscription.next(SUSCRIPCION);
    const servicio = crear();
    expect(servicio.suscrito()).toBe(true);

    await servicio.desactivar();

    expect(api.darDeBaja).toHaveBeenCalledWith(SUSCRIPCION.endpoint);
    expect(sw.unsubscribe).toHaveBeenCalled();
    expect(servicio.suscrito()).toBe(false);
  });

  it('sincroniza la suscripción existente del dispositivo tras ingresar', async () => {
    sw.subscription.next(SUSCRIPCION);
    const servicio = crear();

    await servicio.sincronizar();

    expect(api.suscribir).toHaveBeenCalledWith(SUSCRIPCION.toJSON());
  });
});
