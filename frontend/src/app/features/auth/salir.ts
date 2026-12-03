import { Component, inject, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { AutenticacionService } from '../../core/auth/autenticacion.service';
import { NotificacionesPushService } from '../../core/push/notificaciones-push.service';
import { SesionService } from '../../core/sesion/sesion.service';
import { MarcoAuth } from './marco-auth';

/** Cierra la sesión (revoca el refresh token) y vuelve al ingreso. */
@Component({
  selector: 'tc-salir',
  imports: [MarcoAuth],
  template: `<tc-marco-auth titulo="Cerrando sesión…" [cargando]="true" />`,
})
export class Salir implements OnInit {
  private readonly auth = inject(AutenticacionService);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly push = inject(NotificacionesPushService);

  async ngOnInit(): Promise<void> {
    try {
      // Un dispositivo compartido (la tableta de portería) no debe seguir recibiendo los avisos.
      await this.push.desactivar().catch(() => undefined);
      await this.auth.cerrarSesion();
    } finally {
      this.sesion.limpiar();
      await this.router.navigate(['/auth/login']);
    }
  }
}
