import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import type {
  Cotizacion,
  FranjaOcupadaExterna,
  OfertaExterna,
  RecursoExterno,
  RegistroRecibido,
  SolicitudExterna,
  SolicitudExternaCreada,
  TarifaPublica,
  VitrinaPublica,
} from './tipos';

/** Lo que un proveedor envía para registrarse con el conjunto. */
export interface RegistroProveedor {
  readonly nombre: string;
  readonly nit: string;
  readonly contactoNombre: string;
  readonly correo: string;
  readonly telefono: string;
  readonly servicios: string;
  readonly autoriza: boolean;
  readonly rut: File;
  readonly camara: File | null;
}

/**
 * Datos públicos de la página de venta. La distribución de la landing reenvía /api/v1/publico/*
 * a la API, así que se piden al mismo origen: sin CORS y sin acceso a nada más de la API.
 */
const BASE = '/api/v1/publico';

@Injectable({ providedIn: 'root' })
export class PublicoApi {
  private readonly http = inject(HttpClient);

  /** Tarifa base vigente y contacto de tuCasa, tal como los registró el súper administrador. */
  tarifa(): Promise<TarifaPublica> {
    return firstValueFrom(this.http.get<TarifaPublica>(`${BASE}/tarifa`));
  }

  /** Valor mensual y anual para una cantidad de viviendas, con el cálculo de la factura. */
  cotizar(viviendas: number): Promise<Cotizacion> {
    const params = new HttpParams().set('viviendas', viviendas);
    return firstValueFrom(this.http.get<Cotizacion>(`${BASE}/tarifa/cotizacion`, { params }));
  }

  /** Página pública de un conjunto; 404 si no existe o no está publicada. */
  conjunto(direccionWeb: string): Promise<VitrinaPublica> {
    return firstValueFrom(
      this.http.get<VitrinaPublica>(`${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}`),
    );
  }

  /** Registro de un proveedor: la administración lo revisa antes de invitarlo a licitar. */
  registrarProveedor(direccionWeb: string, datos: RegistroProveedor): Promise<RegistroRecibido> {
    const cuerpo = new FormData();
    cuerpo.append('nombre', datos.nombre.trim());
    cuerpo.append('nit', datos.nit.trim());
    cuerpo.append('contactoNombre', datos.contactoNombre.trim());
    cuerpo.append('correo', datos.correo.trim());
    cuerpo.append('telefono', datos.telefono.trim());
    cuerpo.append('servicios', datos.servicios.trim());
    cuerpo.append('autoriza', String(datos.autoriza));
    cuerpo.append('rut', datos.rut, datos.rut.name);
    if (datos.camara) cuerpo.append('camara', datos.camara, datos.camara.name);
    return firstValueFrom(
      this.http.post<RegistroRecibido>(
        `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/proveedores`,
        cuerpo,
      ),
    );
  }

  private reservas(direccionWeb: string, sufijo = ''): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/reservas-externas${sufijo}`;
  }

  /** Zonas y celdas que el conjunto alquila a externos (vacía si no tiene cómo cobrar). */
  ofertaExterna(direccionWeb: string): Promise<OfertaExterna> {
    return firstValueFrom(this.http.get<OfertaExterna>(this.reservas(direccionWeb)));
  }

  /** Franjas ya tomadas de una zona o celda, sin datos de nadie. */
  ocupacionExterna(
    direccionWeb: string,
    recurso: RecursoExterno,
    recursoId: string,
    desde: string,
    hasta: string,
  ): Promise<FranjaOcupadaExterna[]> {
    const params = new HttpParams()
      .set('recurso', recurso)
      .set('recursoId', recursoId)
      .set('desde', desde)
      .set('hasta', hasta);
    return firstValueFrom(
      this.http.get<FranjaOcupadaExterna[]>(this.reservas(direccionWeb, '/ocupacion'), { params }),
    );
  }

  /** Solicitud de reserva: la administración la revisa y la persona paga con el enlace. */
  solicitarReserva(direccionWeb: string, datos: SolicitudExterna): Promise<SolicitudExternaCreada> {
    return firstValueFrom(
      this.http.post<SolicitudExternaCreada>(this.reservas(direccionWeb), datos),
    );
  }

  /** URL de una foto de la página pública (misma origen: la CSP solo admite imágenes propias). */
  urlFoto(direccionWeb: string, fotoId: string): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/fotos/${encodeURIComponent(fotoId)}`;
  }

  /** URL de la imagen de portada; la versión cambia con la imagen, así la caché no la retiene. */
  urlBanner(direccionWeb: string, version: string): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/banner?v=${encodeURIComponent(version)}`;
  }

  /** URL de un documento que la administración publicó (reglamento, manual de convivencia). */
  urlDocumento(direccionWeb: string, documentoId: string): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/documentos/${encodeURIComponent(documentoId)}`;
  }

  /** URL del logo del conjunto; la versión cambia con la imagen, así la caché no la retiene. */
  urlLogo(direccionWeb: string, version: string): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/logo?v=${encodeURIComponent(version)}`;
  }

  /** URL de una foto de un anuncio de arriendo o venta aprobado. */
  urlFotoAnuncio(direccionWeb: string, anuncioId: string, fotoId: string): string {
    return `${BASE}/conjuntos/${encodeURIComponent(direccionWeb)}/anuncios/${encodeURIComponent(anuncioId)}/fotos/${encodeURIComponent(fotoId)}`;
  }
}

/** Si el error es un 404 de la API. */
export function noExiste(error: unknown): boolean {
  return error instanceof HttpErrorResponse && error.status === 404;
}

/** Mensaje para la persona: el de la API si lo trae, o uno general. */
export function mensajeDeError(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    const cuerpo: unknown = error.error;
    if (typeof cuerpo === 'object' && cuerpo !== null && 'mensaje' in cuerpo) {
      const mensaje = (cuerpo as { mensaje: unknown }).mensaje;
      if (typeof mensaje === 'string' && mensaje) return mensaje;
    }
  }
  return 'No pudimos completar la solicitud. Intenta de nuevo en unos minutos.';
}
