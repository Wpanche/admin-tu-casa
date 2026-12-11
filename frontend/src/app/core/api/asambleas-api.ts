import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Asamblea,
  AsistenciaAsamblea,
  ConvocatoriaAsamblea,
  Descarga,
  DetalleAsamblea,
  PoderAsamblea,
  PoderEntrada,
  PostulacionConsejo,
  ReglamentoAsambleas,
  Representacion,
  VotacionAsamblea,
  VotacionEntrada,
} from './tipos';

/** Poder firmado en papel que registra la administración con su copia escaneada. */
export interface PoderEnPapel {
  readonly unidadId: string;
  readonly apoderadoNombre: string;
  readonly apoderadoDocumento: string;
  readonly apoderadoCorreo?: string;
  readonly documento: File;
}

/** Asambleas de copropietarios: convocatoria, poderes, asistencia y votaciones. */
@Injectable({ providedIn: 'root' })
export class AsambleasApi {
  private readonly http = inject(HttpClient);
  private readonly api = `${inject(CONFIGURACION).apiUrl}/asambleas`;

  listar(): Promise<Asamblea[]> {
    return firstValueFrom(this.http.get<Asamblea[]>(this.api));
  }

  /** Valores del reglamento con que arranca la convocatoria (solo la administración). */
  reglamento(): Promise<ReglamentoAsambleas> {
    return firstValueFrom(this.http.get<ReglamentoAsambleas>(`${this.api}/reglamento`));
  }

  convocar(datos: ConvocatoriaAsamblea): Promise<Asamblea> {
    return firstValueFrom(this.http.post<Asamblea>(this.api, datos));
  }

  detalle(id: string): Promise<DetalleAsamblea> {
    return firstValueFrom(this.http.get<DetalleAsamblea>(`${this.api}/${id}`));
  }

  private accion(id: string, accion: string, cuerpo: object = {}): Promise<Asamblea> {
    return firstValueFrom(this.http.post<Asamblea>(`${this.api}/${id}/${accion}`, cuerpo));
  }

  iniciar(id: string): Promise<Asamblea> {
    return this.accion(id, 'inicio');
  }

  cerrar(id: string): Promise<Asamblea> {
    return this.accion(id, 'cierre');
  }

  declararSinQuorum(id: string): Promise<Asamblea> {
    return this.accion(id, 'sin-quorum');
  }

  cancelar(id: string, motivo: string): Promise<Asamblea> {
    return this.accion(id, 'cancelacion', { motivo });
  }

  adjuntarActa(id: string, acta: File): Promise<Asamblea> {
    const cuerpo = new FormData();
    cuerpo.append('acta', acta);
    return firstValueFrom(this.http.post<Asamblea>(`${this.api}/${id}/acta`, cuerpo));
  }

  acta(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(`${this.api}/${id}/acta`));
  }

  // -- poderes ----------------------------------------------------------------------------

  otorgarPoder(id: string, datos: PoderEntrada): Promise<PoderAsamblea> {
    return firstValueFrom(this.http.post<PoderAsamblea>(`${this.api}/${id}/poderes`, datos));
  }

  registrarPoderEnPapel(id: string, datos: PoderEnPapel): Promise<PoderAsamblea> {
    const cuerpo = new FormData();
    cuerpo.append('unidadId', datos.unidadId);
    cuerpo.append('apoderadoNombre', datos.apoderadoNombre.trim());
    cuerpo.append('apoderadoDocumento', datos.apoderadoDocumento.trim());
    if (datos.apoderadoCorreo?.trim())
      cuerpo.append('apoderadoCorreo', datos.apoderadoCorreo.trim());
    cuerpo.append('documento', datos.documento);
    return firstValueFrom(
      this.http.post<PoderAsamblea>(`${this.api}/${id}/poderes-en-papel`, cuerpo),
    );
  }

  revocarPoder(id: string, poderId: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.api}/${id}/poderes/${poderId}`));
  }

  documentoPoder(id: string, poderId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/${id}/poderes/${poderId}/documento`),
    );
  }

  // -- asistencia -------------------------------------------------------------------------

  registrarMiAsistencia(id: string): Promise<AsistenciaAsamblea[]> {
    return firstValueFrom(
      this.http.post<AsistenciaAsamblea[]>(`${this.api}/${id}/mi-asistencia`, {}),
    );
  }

  retirarme(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.api}/${id}/mi-asistencia`));
  }

  /** La mesa registra a quien llega al salón (con su documento en segunda convocatoria). */
  registrarAsistencia(
    id: string,
    unidadId: string,
    representacion: Representacion,
    asistenteDocumento?: string,
  ): Promise<AsistenciaAsamblea> {
    return firstValueFrom(
      this.http.post<AsistenciaAsamblea>(`${this.api}/${id}/asistencias`, {
        unidadId,
        representacion,
        asistenteDocumento: asistenteDocumento?.trim() || null,
      }),
    );
  }

  /** La mesa registra un retiro; el de una asistencia hecha desde la app lleva motivo. */
  retirarAsistencia(id: string, unidadId: string, motivo?: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/${id}/asistencias/${unidadId}/retiro`, {
        motivo: motivo?.trim() || null,
      }),
    );
  }

  // -- votaciones -------------------------------------------------------------------------

  crearVotacion(id: string, datos: VotacionEntrada): Promise<VotacionAsamblea> {
    return firstValueFrom(this.http.post<VotacionAsamblea>(`${this.api}/${id}/votaciones`, datos));
  }

  abrirVotacion(id: string, votacionId: string): Promise<VotacionAsamblea> {
    return firstValueFrom(
      this.http.post<VotacionAsamblea>(`${this.api}/${id}/votaciones/${votacionId}/apertura`, {}),
    );
  }

  cerrarVotacion(id: string, votacionId: string): Promise<VotacionAsamblea> {
    return firstValueFrom(
      this.http.post<VotacionAsamblea>(`${this.api}/${id}/votaciones/${votacionId}/cierre`, {}),
    );
  }

  /** Vota por las unidades presentes que representa (todas, o las indicadas). */
  votar(
    id: string,
    votacionId: string,
    opcion: number,
    unidadIds?: string[],
  ): Promise<{ votos: number }> {
    return firstValueFrom(
      this.http.post<{ votos: number }>(`${this.api}/${id}/votaciones/${votacionId}/votos`, {
        opcion,
        unidadIds: unidadIds ?? null,
      }),
    );
  }

  registrarVotoMesa(
    id: string,
    votacionId: string,
    unidadId: string,
    opcion: number,
  ): Promise<{ votos: number }> {
    return firstValueFrom(
      this.http.post<{ votos: number }>(`${this.api}/${id}/votaciones/${votacionId}/votos-mesa`, {
        unidadId,
        opcion,
      }),
    );
  }

  // -- elección del consejo ---------------------------------------------------------------

  /** La asamblea elige consejo: abre las postulaciones de los propietarios. */
  anunciarEleccion(id: string): Promise<Asamblea> {
    return this.accion(id, 'eleccion-consejo');
  }

  postularme(id: string, presentacion: string | null): Promise<PostulacionConsejo> {
    return firstValueFrom(
      this.http.post<PostulacionConsejo>(`${this.api}/${id}/postulaciones`, { presentacion }),
    );
  }

  /** La mesa postula a un propietario que se lo pide. */
  postular(id: string, usuarioId: string): Promise<PostulacionConsejo> {
    return firstValueFrom(
      this.http.post<PostulacionConsejo>(`${this.api}/${id}/postulaciones-mesa`, { usuarioId }),
    );
  }

  retirarPostulacion(id: string, postulacionId: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(`${this.api}/${id}/postulaciones/${postulacionId}`),
    );
  }

  /** Cierra las postulaciones y deja lista la elección para abrirla en la reunión. */
  prepararEleccion(id: string, puestos: number): Promise<VotacionAsamblea> {
    return firstValueFrom(
      this.http.post<VotacionAsamblea>(`${this.api}/${id}/eleccion-consejo/votacion`, {
        puestos,
      }),
    );
  }

  /** En la elección cada unidad marca hasta tantos postulantes como puestos. */
  votarEleccion(
    id: string,
    votacionId: string,
    opciones: number[],
    unidadIds?: string[],
  ): Promise<{ votos: number }> {
    return firstValueFrom(
      this.http.post<{ votos: number }>(`${this.api}/${id}/votaciones/${votacionId}/votos`, {
        opciones,
        unidadIds: unidadIds ?? null,
      }),
    );
  }

  registrarVotoEleccionMesa(
    id: string,
    votacionId: string,
    unidadId: string,
    opciones: number[],
  ): Promise<{ votos: number }> {
    return firstValueFrom(
      this.http.post<{ votos: number }>(`${this.api}/${id}/votaciones/${votacionId}/votos-mesa`, {
        unidadId,
        opciones,
      }),
    );
  }
}
