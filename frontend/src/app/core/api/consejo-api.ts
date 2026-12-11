import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CambioConsejo,
  Descarga,
  EstadoCambioConsejo,
  VistaConsejo,
  VotoCambioConsejo,
} from './tipos';

export interface PropuestaConsejo {
  readonly fechaAsamblea: string;
  readonly periodoHasta: string;
  /** Usuarios propietarios que entran. */
  readonly entrantes: readonly string[];
  /** Membresías de consejeros que salen. */
  readonly salientes: readonly string[];
  readonly acta: File;
  /** Elección de la asamblea hecha en tuCasa de la que sale el cambio. */
  readonly eleccionId?: string | null;
}

/**
 * Consejo de administración: la administración registra el cambio que eligió la asamblea, el
 * consejo vigente lo aprueba por mayoría y tuCasa valida el primero.
 */
@Injectable({ providedIn: 'root' })
export class ConsejoApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  consultar(): Promise<VistaConsejo> {
    return firstValueFrom(this.http.get<VistaConsejo>(`${this.api}/consejo`));
  }

  proponer(datos: PropuestaConsejo): Promise<CambioConsejo> {
    const cuerpo = new FormData();
    cuerpo.append('fechaAsamblea', datos.fechaAsamblea);
    cuerpo.append('periodoHasta', datos.periodoHasta);
    for (const id of datos.entrantes) cuerpo.append('entrantes', id);
    for (const id of datos.salientes) cuerpo.append('salientes', id);
    if (datos.eleccionId) cuerpo.append('eleccionId', datos.eleccionId);
    cuerpo.append('acta', datos.acta);
    return firstValueFrom(this.http.post<CambioConsejo>(`${this.api}/consejo/cambios`, cuerpo));
  }

  cancelar(cambioId: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/consejo/cambios/${cambioId}/cancelar`, {}),
    );
  }

  votar(
    cambioId: string,
    voto: VotoCambioConsejo,
    comentario: string | null,
  ): Promise<{ estado: EstadoCambioConsejo }> {
    return firstValueFrom(
      this.http.post<{ estado: EstadoCambioConsejo }>(
        `${this.api}/consejo/cambios/${cambioId}/votos`,
        { voto, comentario },
      ),
    );
  }

  acta(cambioId: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(`${this.api}/consejo/cambios/${cambioId}/acta`));
  }

  pendientesPlataforma(): Promise<CambioConsejo[]> {
    return firstValueFrom(this.http.get<CambioConsejo[]>(`${this.api}/plataforma/cambios-consejo`));
  }

  resolverPlataforma(cambioId: string, aprobar: boolean, motivo: string | null): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/plataforma/cambios-consejo/${cambioId}/resolver`, {
        aprobar,
        motivo,
      }),
    );
  }

  actaPlataforma(cambioId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/plataforma/cambios-consejo/${cambioId}/acta`),
    );
  }
}
