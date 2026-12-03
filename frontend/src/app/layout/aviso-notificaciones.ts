import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { NotificacionesPushService, PushNoDisponible } from '../core/push/notificaciones-push.service';
import { mensajeDeError } from '../shared/errores';

const CLAVE_DESCARTE = 'tucasa.avisoNotificaciones.descartado';

function leerDescarte(): boolean {
  try {
    return localStorage.getItem(CLAVE_DESCARTE) === '1';
  } catch {
    return false;
  }
}

/**
 * Invitación a activar las notificaciones (y a instalar la app en iPhone) que aparece desde el primer
 * ingreso hasta que el usuario las activa o la descarta en este dispositivo.
 */
@Component({
  selector: 'tc-aviso-notificaciones',
  imports: [MatButtonModule, MatIconModule, RouterLink],
  template: `
    @if (visible()) {
      <aside class="tc-aviso mb-4 flex flex-wrap items-center gap-3" aria-label="Notificaciones">
        <mat-icon aria-hidden="true">notifications_active</mat-icon>
        <p class="m-0 flex-1">
          @if (push.debeInstalarEnIos()) {
            Para recibir avisos de portería en tu iPhone, agrega tuCasa a la pantalla de inicio.
          } @else {
            Activa las notificaciones para enterarte al instante de visitas, llamadas y correspondencia.
          }
          @if (error()) {
            <br /><span class="tc-error">{{ error() }}</span>
          }
        </p>
        @if (push.debeInstalarEnIos()) {
          <a mat-flat-button routerLink="/cuenta/notificaciones">Ver cómo</a>
        } @else {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="activar()">Activar</button>
        }
        <button mat-button type="button" (click)="descartar()">Ahora no</button>
      </aside>
    }
  `,
})
export class AvisoNotificaciones {
  protected readonly push = inject(NotificacionesPushService);
  private readonly descartado = signal(leerDescarte());
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly visible = computed(
    () => !this.descartado() && this.push.soportado && (this.push.puedeActivar() || this.push.debeInstalarEnIos()),
  );

  constructor() {
    // Si el dispositivo ya tenía una suscripción, se vuelve a asociar a quien ingresó.
    void this.push.sincronizar().catch(() => undefined);
  }

  protected async activar(): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.push.activar();
    } catch (error) {
      this.error.set(error instanceof PushNoDisponible ? error.message : mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected descartar(): void {
    this.descartado.set(true);
    try {
      localStorage.setItem(CLAVE_DESCARTE, '1');
    } catch {
      // Sin almacenamiento: el aviso vuelve a aparecer en el próximo ingreso.
    }
  }
}
