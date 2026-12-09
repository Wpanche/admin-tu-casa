import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Anuncio, AnuncioDatos, MisAnuncios, NuevoAnuncio } from './tipos';

/**
 * Unidades en arriendo y en venta: el propietario publica y la administración revisa antes de
 * que el anuncio salga en la página pública del conjunto.
 */
@Injectable({ providedIn: 'root' })
export class AnunciosApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private ruta(id: string, sufijo = ''): string {
    return `${this.api}/anuncios/${encodeURIComponent(id)}${sufijo}`;
  }

  mios(): Promise<MisAnuncios> {
    return firstValueFrom(this.http.get<MisAnuncios>(`${this.api}/anuncios/mios`));
  }

  listar(): Promise<Anuncio[]> {
    return firstValueFrom(this.http.get<Anuncio[]>(`${this.api}/anuncios`));
  }

  crear(entrada: NuevoAnuncio): Promise<Anuncio> {
    return firstValueFrom(this.http.post<Anuncio>(`${this.api}/anuncios`, entrada));
  }

  actualizar(id: string, datos: AnuncioDatos): Promise<Anuncio> {
    return firstValueFrom(this.http.put<Anuncio>(this.ruta(id), datos));
  }

  agregarFoto(id: string, descripcion: string, foto: File): Promise<Anuncio> {
    const datos = new FormData();
    datos.append('descripcion', descripcion);
    datos.append('foto', foto, foto.name);
    return firstValueFrom(this.http.post<Anuncio>(this.ruta(id, '/fotos'), datos));
  }

  quitarFoto(id: string, fotoId: string): Promise<Anuncio> {
    return firstValueFrom(
      this.http.delete<Anuncio>(this.ruta(id, `/fotos/${encodeURIComponent(fotoId)}`)),
    );
  }

  /** La foto como archivo, para verla en el portal aunque el anuncio no esté publicado. */
  foto(id: string, fotoId: string): Promise<Blob> {
    return firstValueFrom(
      this.http.get(this.ruta(id, `/fotos/${encodeURIComponent(fotoId)}`), {
        responseType: 'blob',
      }),
    );
  }

  renovar(id: string): Promise<Anuncio> {
    return firstValueFrom(this.http.post<Anuncio>(this.ruta(id, '/renovacion'), {}));
  }

  retirar(id: string, motivo: string | null): Promise<Anuncio> {
    return firstValueFrom(this.http.post<Anuncio>(this.ruta(id, '/retiro'), { motivo }));
  }

  aprobar(id: string): Promise<Anuncio> {
    return firstValueFrom(this.http.post<Anuncio>(this.ruta(id, '/aprobacion'), {}));
  }

  rechazar(id: string, motivo: string): Promise<Anuncio> {
    return firstValueFrom(this.http.post<Anuncio>(this.ruta(id, '/rechazo'), { motivo }));
  }
}
