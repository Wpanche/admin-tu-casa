import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CategoriaDocumento,
  Descarga,
  Documento,
  DocumentoEdicion,
  DocumentoVehiculo,
  EstadoVehiculo,
  Mascota,
  MascotaEntrada,
  RequisitoVehiculo,
  RequisitoVehiculoCambio,
  RequisitoVehiculoEntrada,
  TipoAdjuntoMascota,
  TipoVehiculo,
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

  vehiculosPorEstado(estado: EstadoVehiculo): Promise<Vehiculo[]> {
    return firstValueFrom(
      this.http.get<Vehiculo[]>(`${this.base}/vehiculos`, {
        params: new HttpParams().set('estado', estado),
      }),
    );
  }

  requisitosVehiculo(tipo?: TipoVehiculo): Promise<RequisitoVehiculo[]> {
    const params = tipo ? new HttpParams().set('tipo', tipo) : undefined;
    return firstValueFrom(
      this.http.get<RequisitoVehiculo[]>(`${this.base}/vehiculos/requisitos`, { params }),
    );
  }

  crearRequisitoVehiculo(entrada: RequisitoVehiculoEntrada): Promise<RequisitoVehiculo> {
    return firstValueFrom(
      this.http.post<RequisitoVehiculo>(`${this.base}/vehiculos/requisitos`, entrada),
    );
  }

  actualizarRequisitoVehiculo(
    id: string,
    cambio: RequisitoVehiculoCambio,
  ): Promise<RequisitoVehiculo> {
    return firstValueFrom(
      this.http.put<RequisitoVehiculo>(
        `${this.base}/vehiculos/requisitos/${encodeURIComponent(id)}`,
        cambio,
      ),
    );
  }

  retirarRequisitoVehiculo(id: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(`${this.base}/vehiculos/requisitos/${encodeURIComponent(id)}`),
    );
  }

  documentosVehiculo(vehiculoId: string): Promise<DocumentoVehiculo[]> {
    return firstValueFrom(
      this.http.get<DocumentoVehiculo[]>(
        `${this.base}/vehiculos/${encodeURIComponent(vehiculoId)}/documentos`,
      ),
    );
  }

  subirDocumentoVehiculo(
    vehiculoId: string,
    requisitoId: string,
    archivo: File,
    venceEn: string | null,
  ): Promise<DocumentoVehiculo> {
    const datos = new FormData();
    datos.append('requisitoId', requisitoId);
    if (venceEn) datos.append('venceEn', venceEn);
    datos.append('archivo', archivo);
    return firstValueFrom(
      this.http.post<DocumentoVehiculo>(
        `${this.base}/vehiculos/${encodeURIComponent(vehiculoId)}/documentos`,
        datos,
      ),
    );
  }

  quitarDocumentoVehiculo(vehiculoId: string, documentoId: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(
        `${this.base}/vehiculos/${encodeURIComponent(vehiculoId)}/documentos/${encodeURIComponent(documentoId)}`,
      ),
    );
  }

  descargaDocumentoVehiculo(vehiculoId: string, documentoId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        `${this.base}/vehiculos/${encodeURIComponent(vehiculoId)}/documentos/${encodeURIComponent(documentoId)}/descarga`,
      ),
    );
  }

  aprobarVehiculo(id: string): Promise<Vehiculo> {
    return firstValueFrom(
      this.http.post<Vehiculo>(`${this.base}/vehiculos/${encodeURIComponent(id)}/aprobacion`, {}),
    );
  }

  rechazarVehiculo(id: string, motivo: string): Promise<Vehiculo> {
    return firstValueFrom(
      this.http.post<Vehiculo>(`${this.base}/vehiculos/${encodeURIComponent(id)}/rechazo`, {
        motivo,
      }),
    );
  }

  registrarVehiculo(unidadId: string, entrada: VehiculoEntrada): Promise<Vehiculo> {
    return firstValueFrom(
      this.http.post<Vehiculo>(
        `${this.base}/unidades/${encodeURIComponent(unidadId)}/vehiculos`,
        entrada,
      ),
    );
  }

  /** Inscribe o retira el vehículo del sorteo de parqueaderos (README 6.33). */
  solicitarParqueadero(id: string, solicita: boolean): Promise<Vehiculo> {
    return firstValueFrom(
      this.http.put<Vehiculo>(
        `${this.base}/vehiculos/${encodeURIComponent(id)}/solicitud-parqueadero`,
        { solicita },
      ),
    );
  }

  retirarVehiculo(id: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(`${this.base}/vehiculos/${encodeURIComponent(id)}`),
    );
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
      this.http.post<Mascota>(
        `${this.base}/unidades/${encodeURIComponent(unidadId)}/mascotas`,
        entrada,
      ),
    );
  }

  actualizarMascota(id: string, entrada: MascotaEntrada): Promise<Mascota> {
    return firstValueFrom(
      this.http.put<Mascota>(`${this.base}/mascotas/${encodeURIComponent(id)}`, entrada),
    );
  }

  retirarMascota(id: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(`${this.base}/mascotas/${encodeURIComponent(id)}`),
    );
  }

  adjuntarAMascota(id: string, tipo: TipoAdjuntoMascota, archivo: File): Promise<Mascota> {
    const datos = new FormData();
    datos.append('archivo', archivo);
    return firstValueFrom(
      this.http.post<Mascota>(
        `${this.base}/mascotas/${encodeURIComponent(id)}/archivos/${tipo}`,
        datos,
      ),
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
    return firstValueFrom(
      this.http.put<Documento>(`${this.base}/documentos/${encodeURIComponent(id)}`, entrada),
    );
  }

  retirarDocumento(id: string): Promise<void> {
    return firstValueFrom(
      this.http.delete<void>(`${this.base}/documentos/${encodeURIComponent(id)}`),
    );
  }

  descargaDocumento(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/documentos/${encodeURIComponent(id)}/descarga`),
    );
  }
}
