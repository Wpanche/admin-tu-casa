import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import { ErrorApi } from './tipos';
import type {
  FilasHoja,
  ModalidadParqueadero,
  CambioResidencia,
  Conjunto,
  EstadoCuenta,
  FinArriendo,
  Importacion,
  ImportacionAplicada,
  InvitacionGuarda,
  InvitacionResidente,
  TraspasoPropiedad,
  Miembro,
  Ocupante,
  ResidenciaUnidad,
  Torre,
  Unidad,
  UnidadEdicion,
} from './tipos';

/** Operaciones sobre el conjunto activo (el interceptor agrega `X-Conjunto-Id`). */
@Injectable({ providedIn: 'root' })
export class ConjuntoApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  conjunto(): Promise<Conjunto> {
    return firstValueFrom(this.http.get<Conjunto>(`${this.base}/conjunto`));
  }

  /** Logo del conjunto activo, o `null` si no tiene. */
  async logo(): Promise<Blob | null> {
    try {
      return await firstValueFrom(
        this.http.get(`${this.base}/conjunto/logo`, { responseType: 'blob' }),
      );
    } catch (error) {
      if (error instanceof ErrorApi && error.estado === 404) return null;
      throw error;
    }
  }

  cambiarLogo(archivo: File): Promise<void> {
    const cuerpo = new FormData();
    cuerpo.append('logo', archivo, archivo.name);
    return firstValueFrom(this.http.put<void>(`${this.base}/conjunto/logo`, cuerpo));
  }

  quitarLogo(): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/conjunto/logo`));
  }

  unidades(): Promise<Unidad[]> {
    return firstValueFrom(this.http.get<Unidad[]>(`${this.base}/unidades`));
  }

  unidad(unidadId: string): Promise<Unidad> {
    return firstValueFrom(
      this.http.get<Unidad>(`${this.base}/unidades/${encodeURIComponent(unidadId)}`),
    );
  }

  miembros(): Promise<Miembro[]> {
    return firstValueFrom(this.http.get<Miembro[]>(`${this.base}/usuarios`));
  }

  actualizarUnidad(unidadId: string, entrada: UnidadEdicion): Promise<Unidad> {
    return firstValueFrom(
      this.http.put<Unidad>(`${this.base}/unidades/${encodeURIComponent(unidadId)}`, entrada),
    );
  }

  torres(): Promise<Torre[]> {
    return firstValueFrom(this.http.get<Torre[]>(`${this.base}/torres`));
  }

  renombrarTorre(actual: string, nueva: string): Promise<{ unidades: number }> {
    return firstValueFrom(
      this.http.post<{ unidades: number }>(`${this.base}/torres/renombrar`, { actual, nueva }),
    );
  }

  /** Plantilla de Excel con las unidades ya registradas, lista para completar. */
  plantillaImportacion(): Promise<Blob> {
    return firstValueFrom(
      this.http.get(`${this.base}/unidades/importacion/plantilla`, { responseType: 'blob' }),
    );
  }

  /** Plantilla de Excel para cargar celdas con las categorías que admite la modalidad. */
  plantillaCeldas(modalidad: ModalidadParqueadero): Promise<Blob> {
    return firstValueFrom(
      this.http.get(`${this.base}/parqueaderos/celdas/plantilla`, {
        params: { modalidad },
        responseType: 'blob',
      }),
    );
  }

  /** Filas de texto de un Excel o CSV de celdas, para la vista previa. */
  async leerHojaCeldas(archivo: File): Promise<string[][]> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    const hoja = await firstValueFrom(
      this.http.post<FilasHoja>(`${this.base}/parqueaderos/celdas/lectura`, datos),
    );
    return hoja.filas;
  }

  vistaPreviaImportacion(archivo: File): Promise<Importacion> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    return firstValueFrom(
      this.http.post<Importacion>(`${this.base}/unidades/importacion/vista-previa`, datos),
    );
  }

  confirmarImportacion(archivo: File, motivo: string): Promise<ImportacionAplicada> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    datos.append('motivo', motivo);
    return firstValueFrom(
      this.http.post<ImportacionAplicada>(`${this.base}/unidades/importacion`, datos),
    );
  }

  ocupantes(unidadId: string): Promise<Ocupante[]> {
    return firstValueFrom(
      this.http.get<Ocupante[]>(`${this.base}/unidades/${encodeURIComponent(unidadId)}/ocupantes`),
    );
  }

  invitarOcupante(unidadId: string, entrada: InvitacionResidente): Promise<Ocupante> {
    return firstValueFrom(
      this.http.post<Ocupante>(
        `${this.base}/unidades/${encodeURIComponent(unidadId)}/ocupantes`,
        entrada,
      ),
    );
  }

  /** Venta de la unidad: entran los nuevos propietarios y salen los que venden, con su hogar. */
  traspasarPropiedad(unidadId: string, entrada: TraspasoPropiedad): Promise<Ocupante[]> {
    return firstValueFrom(
      this.http.post<Ocupante[]>(
        `${this.base}/unidades/${encodeURIComponent(unidadId)}/traspaso`,
        entrada,
      ),
    );
  }

  terminarOcupante(membresiaId: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(
        `${this.base}/ocupantes/${encodeURIComponent(membresiaId)}/terminar`,
        null,
      ),
    );
  }

  /** Prorroga (o acorta) el arriendo: el propietario de la unidad o la administración. */
  cambiarFinArriendo(membresiaId: string, entrada: FinArriendo): Promise<Ocupante> {
    return firstValueFrom(
      this.http.put<Ocupante>(
        `${this.base}/ocupantes/${encodeURIComponent(membresiaId)}/fin-arriendo`,
        entrada,
      ),
    );
  }

  /** Quién vive hoy en la unidad, qué está por confirmar y el historial de residencia. */
  residencia(unidadId: string): Promise<ResidenciaUnidad> {
    return firstValueFrom(
      this.http.get<ResidenciaUnidad>(
        `${this.base}/unidades/${encodeURIComponent(unidadId)}/residencia`,
      ),
    );
  }

  /** «Cambiar residencia» del propietario (solo la administración). */
  cambiarResidencia(membresiaId: string, entrada: CambioResidencia): Promise<void> {
    return firstValueFrom(
      this.http.put<void>(
        `${this.base}/ocupantes/${encodeURIComponent(membresiaId)}/residencia`,
        entrada,
      ),
    );
  }

  cambiarVeFinanzas(membresiaId: string, veFinanzas: boolean): Promise<void> {
    return firstValueFrom(
      this.http.put<void>(`${this.base}/ocupantes/${encodeURIComponent(membresiaId)}/ve-finanzas`, {
        veFinanzas,
      }),
    );
  }

  invitarGuarda(entrada: InvitacionGuarda): Promise<Miembro> {
    return firstValueFrom(this.http.post<Miembro>(`${this.base}/usuarios/guardas`, entrada));
  }

  estadoCuenta(membresiaId: string): Promise<EstadoCuenta> {
    return firstValueFrom(
      this.http.get<EstadoCuenta>(
        `${this.base}/usuarios/${encodeURIComponent(membresiaId)}/cuenta`,
      ),
    );
  }

  accionSobreMembresia(membresiaId: string, accion: AccionMembresia): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(
        `${this.base}/usuarios/${encodeURIComponent(membresiaId)}/${accion}`,
        null,
      ),
    );
  }
}

export type AccionMembresia =
  | 'reenviar-invitacion'
  | 'restablecer-contrasena'
  | 'restablecer-mfa'
  | 'quitar-supresion-correo'
  | 'desactivar'
  | 'reactivar';
