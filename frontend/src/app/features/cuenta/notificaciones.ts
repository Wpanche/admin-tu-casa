import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import {
  NotificacionesPushService,
  PushNoDisponible,
} from '../../core/push/notificaciones-push.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';

/** Guía para instalar la app y activar las notificaciones en el dispositivo. */
@Component({
  selector: 'tc-notificaciones',
  imports: [MatButtonModule, MatCardModule, MatIconModule],
  template: `
    <h1 class="text-2xl">Notificaciones e instalación</h1>
    <div class="flex max-w-2xl flex-col gap-4">
      <mat-card appearance="outlined">
        <mat-card-header>
          <mat-icon mat-card-avatar>notifications</mat-icon>
          <mat-card-title>Notificaciones en este dispositivo</mat-card-title>
          <mat-card-subtitle>
            @if (push.suscrito()) {
              Activas
            } @else if (push.permiso() === 'denied') {
              Bloqueadas en el navegador
            } @else {
              Inactivas
            }
          </mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-2">
          <p>
            Con las notificaciones activas te avisamos al instante cuando un visitante te espera en
            portería, cuando portería te llama o cuando llega correspondencia. Sin ellas, los avisos
            que admiten espera llegan a tu correo; los urgentes (visitas y llamadas) solo los verás
            con la app abierta.
          </p>
          @if (!push.soportado) {
            <p class="tc-error">
              Este navegador no admite notificaciones. Usa Chrome en Android o Safari en iPhone (iOS
              16.4 o superior).
            </p>
          }
          @if (push.permiso() === 'denied') {
            <p class="tc-error">
              Bloqueaste las notificaciones para tuCasa. Habilítalas en los ajustes del sitio de tu
              navegador y vuelve a esta pantalla.
            </p>
          }
        </mat-card-content>
        <mat-card-actions>
          @if (push.suscrito()) {
            <button mat-button type="button" [disabled]="ocupado()" (click)="desactivar()">
              Desactivar
            </button>
          } @else {
            <button
              mat-flat-button
              type="button"
              [disabled]="!push.puedeActivar() || ocupado()"
              (click)="activar()"
            >
              Activar notificaciones
            </button>
          }
        </mat-card-actions>
      </mat-card>

      <mat-card appearance="outlined">
        <mat-card-header>
          <mat-icon mat-card-avatar>install_mobile</mat-icon>
          <mat-card-title>Instalar tuCasa</mat-card-title>
          <mat-card-subtitle>{{
            push.instalada() ? 'Instalada en este dispositivo' : 'Sin instalar'
          }}</mat-card-subtitle>
        </mat-card-header>
        <mat-card-content class="!pt-2">
          @if (push.plataforma === 'IOS') {
            <p>
              En iPhone las notificaciones solo funcionan con la app agregada a la pantalla de
              inicio:
            </p>
            <ol>
              <li>Abre tuCasa en <strong>Safari</strong>.</li>
              <li>
                Toca el botón <strong>Compartir</strong> (el cuadrado con la flecha hacia arriba).
              </li>
              <li>
                Elige <strong>Agregar a pantalla de inicio</strong> y confirma con
                <strong>Agregar</strong>.
              </li>
              <li>
                Abre tuCasa desde el ícono nuevo, ingresa y toca
                <strong>Activar notificaciones</strong>.
              </li>
            </ol>
          } @else {
            <p>
              Instalar la app la deja a un toque desde tu pantalla de inicio y abre los avisos más
              rápido:
            </p>
            <ol>
              <li>Abre tuCasa en <strong>Chrome</strong>.</li>
              <li>
                Toca <strong>Instalar</strong> aquí abajo, o el menú <strong>⋮</strong> y luego
                <strong>Instalar app</strong>.
              </li>
              <li>Activa las notificaciones y acepta el permiso que pide el navegador.</li>
            </ol>
          }
        </mat-card-content>
        @if (push.puedeInstalar()) {
          <mat-card-actions>
            <button mat-flat-button type="button" (click)="push.instalar()">Instalar</button>
          </mat-card-actions>
        }
      </mat-card>
    </div>
  `,
})
export class Notificaciones {
  protected readonly push = inject(NotificacionesPushService);
  private readonly avisos = inject(MatSnackBar);
  protected readonly ocupado = signal(false);

  protected async activar(): Promise<void> {
    await this.ejecutar(() => this.push.activar(), 'Notificaciones activadas.');
  }

  protected async desactivar(): Promise<void> {
    await this.ejecutar(
      () => this.push.desactivar(),
      'Notificaciones desactivadas en este dispositivo.',
    );
  }

  private async ejecutar(accion: () => Promise<void>, exito: string): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      this.avisos.open(exito, 'Cerrar', { duration: 4000 });
    } catch (error) {
      const mensaje = error instanceof PushNoDisponible ? error.message : mensajeDeError(error);
      this.avisos.open(mensaje, 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
