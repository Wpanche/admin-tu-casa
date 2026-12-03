import { computed, DestroyRef, inject, Injectable, signal } from '@angular/core';
import { SwPush } from '@angular/service-worker';
import { firstValueFrom } from 'rxjs';
import { PushApi } from '../api/push-api';
import type { SuscripcionPush } from '../api/tipos';

/** Evento `beforeinstallprompt` (Chrome/Edge en Android y escritorio); no está en lib.dom. */
interface EventoInstalacion extends Event {
  prompt(): Promise<void>;
  readonly userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

export type Plataforma = 'IOS' | 'ANDROID' | 'OTRA';

export class PushNoDisponible extends Error {}

function detectarPlataforma(agente: string): Plataforma {
  if (/iPhone|iPad|iPod/i.test(agente)) return 'IOS';
  if (/Android/i.test(agente)) return 'ANDROID';
  return 'OTRA';
}

function enModoApp(): boolean {
  const ios = (navigator as Navigator & { standalone?: boolean }).standalone === true;
  return ios || (window.matchMedia?.('(display-mode: standalone)').matches ?? false);
}

/**
 * Notificaciones Web Push del dispositivo e instalación de la app (PWA).
 * En iPhone el push solo funciona con la app agregada a la pantalla de inicio (iOS 16.4+).
 */
@Injectable({ providedIn: 'root' })
export class NotificacionesPushService {
  private readonly sw = inject(SwPush);
  private readonly api = inject(PushApi);

  readonly plataforma = detectarPlataforma(navigator.userAgent);
  readonly instalada = signal(enModoApp());
  /** El navegador soporta push y el service worker está activo. */
  readonly soportado = this.sw.isEnabled && 'Notification' in window && 'PushManager' in window;
  readonly permiso = signal<NotificationPermission>('Notification' in window ? Notification.permission : 'denied');
  readonly suscrito = signal(false);
  private readonly eventoInstalacion = signal<EventoInstalacion | null>(null);

  /** Android/escritorio: el navegador ofrece instalar la app con un botón. */
  readonly puedeInstalar = computed(() => this.eventoInstalacion() !== null && !this.instalada());
  /** iPhone sin instalar: hay que agregarla a la pantalla de inicio antes de activar el push. */
  readonly debeInstalarEnIos = computed(() => this.plataforma === 'IOS' && !this.instalada());
  readonly puedeActivar = computed(
    () => this.soportado && !this.debeInstalarEnIos() && this.permiso() !== 'denied' && !this.suscrito(),
  );

  constructor() {
    const alOfrecer = (e: Event): void => {
      e.preventDefault();
      this.eventoInstalacion.set(e as EventoInstalacion);
    };
    const alInstalar = (): void => {
      this.instalada.set(true);
      this.eventoInstalacion.set(null);
    };
    window.addEventListener('beforeinstallprompt', alOfrecer);
    window.addEventListener('appinstalled', alInstalar);
    inject(DestroyRef).onDestroy(() => {
      window.removeEventListener('beforeinstallprompt', alOfrecer);
      window.removeEventListener('appinstalled', alInstalar);
    });
    if (this.sw.isEnabled) {
      this.sw.subscription.subscribe((s) => this.suscrito.set(s !== null));
    }
  }

  async instalar(): Promise<void> {
    const evento = this.eventoInstalacion();
    if (!evento) return;
    await evento.prompt();
    const { outcome } = await evento.userChoice;
    this.eventoInstalacion.set(null);
    if (outcome === 'accepted') this.instalada.set(true);
  }

  /** Pide permiso, crea la suscripción en el navegador y la registra en el servidor. */
  async activar(): Promise<void> {
    if (!this.soportado) throw new PushNoDisponible('Este navegador no admite notificaciones.');
    const llave = await this.api.llavePublica();
    if (!llave) throw new PushNoDisponible('Las notificaciones no están habilitadas en este ambiente.');
    let suscripcion: PushSubscription;
    try {
      suscripcion = await this.sw.requestSubscription({ serverPublicKey: llave });
    } catch (error) {
      this.permiso.set(Notification.permission);
      if (this.permiso() === 'denied') {
        throw new PushNoDisponible('Bloqueaste las notificaciones; habilítalas en los ajustes del navegador.');
      }
      throw new PushNoDisponible('No se pudieron activar las notificaciones en este dispositivo.', { cause: error });
    }
    this.permiso.set(Notification.permission);
    await this.api.suscribir(suscripcion.toJSON() as SuscripcionPush);
    this.suscrito.set(true);
  }

  /** Vuelve a registrar en el servidor la suscripción que el dispositivo ya tiene (tras ingresar). */
  async sincronizar(): Promise<void> {
    if (!this.sw.isEnabled) return;
    const actual = await firstValueFrom(this.sw.subscription);
    if (actual) await this.api.suscribir(actual.toJSON() as SuscripcionPush);
  }

  /** Deja de recibir avisos en este dispositivo (al cerrar sesión o por decisión del usuario). */
  async desactivar(): Promise<void> {
    if (!this.sw.isEnabled) return;
    const actual = await firstValueFrom(this.sw.subscription);
    if (!actual) return;
    try {
      await this.api.darDeBaja(actual.endpoint);
    } finally {
      await this.sw.unsubscribe();
      this.suscrito.set(false);
    }
  }
}
