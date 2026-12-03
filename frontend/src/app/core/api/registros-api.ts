import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CategoriaDocumento,
  Descarga,
  Documento,
  DocumentoEdicion,
  Mascota,
  MascotaEntrada,
  TipoAdjuntoMascota,
  Vehiculo,
  VehiculoEntrada,
  Vencimiento,
} from './tipos';

/** Vehículos, mascotas y documentos del conjunto activo. */
@Injectable({ providedIn: 'root' })
export class RegistrosApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  private porUnidad(unidadId?: string): HttpParams | undefined {
    return unidadId ? new HttpParams().set('unidad_id', unidadId) : undefined;
  }

  vehiculos(unidadId?: string): Promise<Vehiculo[]> {
    return firstValueFrom(
      this.http.get<Vehiculo[]>(`${this.base}/vehiculos`, { params: this.porUnidad(unidadId) }),
    );
  }

  registrarVehiculo(unidadId: string, entrada: VehiculoEntrada): Promise<Vehiculo> {
    return firstValueFrom(
      this.http.post<Vehiculo>(`${this.base}/unidades/${encodeURIComponent(unidadId)}/vehiculos`, entrada),
    );
  }

  retirarVehiculo(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/vehiculos/${encodeURIComponent(id)}`));
  }

  mascotas(unidadId?: string): Promise<Mascota[]> {
    return firstValueFrom(
      this.http.get<Mascota[]>(`${this.base}/mascotas`, { params: this.porUnidad(unidadId) }),
    );
  }

  vencimientos(): Promise<Vencimiento[]> {
    return firstValueFrom(this.http.get<Vencimiento[]>(`${this.base}/mascotas/vencimientos`));
  }

  registrarMascota(unidadId: string, entrada: MascotaEntrada): Promise<Mascota> {
    return firstValueFrom(
      this.http.post<Mascota>(`${this.base}/unidades/${encodeURIComponent(unidadId)}/mascotas`, entrada),
    );
  }

  actualizarMascota(id: string, entrada: MascotaEntrada): Promise<Mascota> {
    return firstValueFrom(this.http.put<Mascota>(`${this.base}/mascotas/${encodeURIComponent(id)}`, entrada));
  }

  retirarMascota(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/mascotas/${encodeURIComponent(id)}`));
  }

  adjuntarAMascota(id: string, tipo: TipoAdjuntoMascota, archivo: File): Promise<Mascota> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    return firstValueFrom(
      this.http.post<Mascota>(`${this.base}/mascotas/${encodeURIComponent(id)}/archivos/${tipo}`, datos),
    );
  }

  descargaAdjuntoMascota(id: string, tipo: TipoAdjuntoMascota): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/mascotas/${encodeURIComponent(id)}/archivos/${tipo}`),
    );
  }

  documentos(categoria?: CategoriaDocumento): Promise<Documento[]> {
    const params = categoria ? new HttpParams().set('categoria', categoria) : undefined;
    return firstValueFrom(this.http.get<Documento[]>(`${this.base}/documentos`, { params }));
  }

  publicarDocumento(
    archivo: File,
    titulo: string,
    categoria: CategoriaDocumento,
    visibleParaResidentes: boolean,
  ): Promise<Documento> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    datos.append('titulo', titulo);
    datos.append('categoria', categoria);
    datos.append('visibleParaResidentes', String(visibleParaResidentes));
    return firstValueFrom(this.http.post<Documento>(`${this.base}/documentos`, datos));
  }

  actualizarDocumento(id: string, entrada: DocumentoEdicion): Promise<Documento> {
    return firstValueFrom(this.http.put<Documento>(`${this.base}/documentos/${encodeURIComponent(id)}`, entrada));
  }

  retirarDocumento(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.base}/documentos/${encodeURIComponent(id)}`));
  }

  descargaDocumento(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/documentos/${encodeURIComponent(id)}/descarga`),
    );
  }
}
