import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { VacanteEntrada, Vitrina, VitrinaEntrada } from './tipos';

/** Página pública del conjunto: ficha, fotos y vacantes que la administración publica. */
@Injectable({ providedIn: 'root' })
export class VitrinaApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private ruta(sufijo = ''): string {
    return `${this.api}/vitrina${sufijo}`;
  }

  consultar(): Promise<Vitrina> {
    return firstValueFrom(this.http.get<Vitrina>(this.ruta()));
  }

  guardar(entrada: VitrinaEntrada): Promise<Vitrina> {
    return firstValueFrom(this.http.put<Vitrina>(this.ruta(), entrada));
  }

  agregarFoto(descripcion: string, foto: File): Promise<Vitrina> {
    const datos = new FormData();
    datos.append('descripcion', descripcion);
    datos.append('foto', foto, foto.name);
    return firstValueFrom(this.http.post<Vitrina>(this.ruta('/fotos'), datos));
  }

  ordenarFotos(ids: string[]): Promise<Vitrina> {
    return firstValueFrom(this.http.put<Vitrina>(this.ruta('/fotos/orden'), { ids }));
  }

  quitarFoto(id: string): Promise<Vitrina> {
    return firstValueFrom(this.http.delete<Vitrina>(this.ruta(`/fotos/${encodeURIComponent(id)}`)));
  }

  /** Pone la imagen de portada de la página (reemplaza la anterior). */
  ponerBanner(imagen: File): Promise<Vitrina> {
    const datos = new FormData();
    datos.append('imagen', imagen, imagen.name);
    return firstValueFrom(this.http.put<Vitrina>(this.ruta('/banner'), datos));
  }

  quitarBanner(): Promise<Vitrina> {
    return firstValueFrom(this.http.delete<Vitrina>(this.ruta('/banner')));
  }

  /** La portada como archivo, para la vista previa (aunque la página no esté publicada). */
  banner(): Promise<Blob> {
    return firstValueFrom(this.http.get(this.ruta('/banner'), { responseType: 'blob' }));
  }

  /** La foto como archivo, para la vista previa (aunque la página no esté publicada). */
  foto(id: string): Promise<Blob> {
    return firstValueFrom(
      this.http.get(this.ruta(`/fotos/${encodeURIComponent(id)}`), { responseType: 'blob' }),
    );
  }

  crearVacante(entrada: VacanteEntrada): Promise<Vitrina> {
    return firstValueFrom(this.http.post<Vitrina>(this.ruta('/vacantes'), entrada));
  }

  actualizarVacante(id: string, entrada: VacanteEntrada): Promise<Vitrina> {
    return firstValueFrom(
      this.http.put<Vitrina>(this.ruta(`/vacantes/${encodeURIComponent(id)}`), entrada),
    );
  }

  cerrarVacante(id: string): Promise<Vitrina> {
    return firstValueFrom(
      this.http.post<Vitrina>(this.ruta(`/vacantes/${encodeURIComponent(id)}/cierre`), {}),
    );
  }
}
