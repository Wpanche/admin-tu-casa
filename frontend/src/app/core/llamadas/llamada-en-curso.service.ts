import { Injectable } from '@angular/core';
import type { ConexionLlamada } from '../api/tipos';

/** Entrega la conexión recién creada por portería a la pantalla de la llamada. */
@Injectable({ providedIn: 'root' })
export class LlamadaEnCursoService {
  private pendiente: ConexionLlamada | null = null;

  dejar(conexion: ConexionLlamada): void {
    this.pendiente = conexion;
  }

  /** Devuelve (una sola vez) la conexión de la llamada indicada, si la hay. */
  tomar(llamadaId: string): ConexionLlamada | null {
    const conexion = this.pendiente?.llamada.id === llamadaId ? this.pendiente : null;
    this.pendiente = null;
    return conexion;
  }
}
