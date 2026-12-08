import { DOCUMENT, inject, Injectable } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { SwUpdate } from '@angular/service-worker';
import { CONFIGURACION } from '../config/configuracion';

/** Cada cuánto se pregunta al servidor si hay una versión nueva mientras la pestaña está abierta. */
const MINUTOS_ENTRE_REVISIONES = 30;

/**
 * Aplica las versiones nuevas del portal. El service worker sigue mostrando la versión que tiene en
 * caché hasta que se le pide cambiar; sin esto, un despliegue solo se ve después de cerrar todas
 * las pestañas del portal.
 *
 * - En desarrollo (`actualizacionAutomatica`) recarga en cuanto la versión nueva está descargada.
 * - En producción ofrece «Actualizar» con un aviso, para no perder lo que el usuario esté escribiendo.
 */
@Injectable({ providedIn: 'root' })
export class ActualizacionService {
  private readonly sw = inject(SwUpdate);
  private readonly avisos = inject(MatSnackBar);
  private readonly documento = inject(DOCUMENT);
  private readonly automatica = inject(CONFIGURACION).actualizacionAutomatica;

  constructor() {
    if (!this.sw.isEnabled) return;
    this.sw.versionUpdates.subscribe((evento) => {
      if (evento.type === 'VERSION_READY') this.versionLista();
    });
    // El caché quedó inservible (por ejemplo, borraron archivos viejos): solo sirve recargar.
    this.sw.unrecoverable.subscribe(() => this.recargar());
    this.documento.addEventListener('visibilitychange', () => {
      if (this.documento.visibilityState === 'visible') this.revisar();
    });
    setInterval(() => this.revisar(), MINUTOS_ENTRE_REVISIONES * 60_000);
  }

  private revisar(): void {
    this.sw.checkForUpdate().catch(() => undefined);
  }

  private versionLista(): void {
    if (this.automatica) {
      void this.aplicar();
      return;
    }
    this.avisos
      .open('Hay una versión nueva del portal.', 'Actualizar')
      .onAction()
      .subscribe(() => void this.aplicar());
  }

  private async aplicar(): Promise<void> {
    await this.sw.activateUpdate().catch(() => false);
    this.recargar();
  }

  private recargar(): void {
    this.documento.location.reload();
  }
}
