import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Descarga,
  EgresoDesdeRadicado,
  EnlaceCreado,
  EnlaceRadicacion,
  EnlaceRadicacionEntrada,
  EstadoRadicado,
  PortalProveedor,
  Radicado,
  RadicadoConEgreso,
  RadicadoProveedor,
  TipoDocumentoProveedor,
} from './tipos';

/** Datos de una radicación: la factura trae los suyos en el XML; la cuenta de cobro, digitados. */
export interface DocumentoARadicar {
  readonly tipo: TipoDocumentoProveedor;
  readonly proveedorId?: string;
  /** XML o ZIP de la factura electrónica. */
  readonly factura?: File | null;
  /** PDF del documento (o foto, en la cuenta de cobro). */
  readonly documento?: File | null;
  readonly numero?: string;
  readonly fechaEmision?: string;
  readonly fechaVencimiento?: string;
  readonly valor?: number | null;
  readonly concepto?: string;
}

function formulario(datos: DocumentoARadicar): FormData {
  const cuerpo = new FormData();
  cuerpo.append('tipo', datos.tipo);
  if (datos.proveedorId) cuerpo.append('proveedorId', datos.proveedorId);
  if (datos.factura) cuerpo.append('factura', datos.factura);
  if (datos.documento) cuerpo.append('documento', datos.documento);
  if (datos.tipo === 'CUENTA_COBRO') {
    if (datos.numero) cuerpo.append('numero', datos.numero.trim());
    if (datos.fechaEmision) cuerpo.append('fechaEmision', datos.fechaEmision);
    if (datos.fechaVencimiento) cuerpo.append('fechaVencimiento', datos.fechaVencimiento);
    if (datos.valor) cuerpo.append('valor', String(datos.valor));
    if (datos.concepto) cuerpo.append('concepto', datos.concepto.trim());
  }
  return cuerpo;
}

/** Radicación de facturas y cuentas de cobro: bandeja, enlaces y página del proveedor. */
@Injectable({ providedIn: 'root' })
export class RadicacionApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  listar(estado: EstadoRadicado | null): Promise<Radicado[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(this.http.get<Radicado[]>(`${this.api}/radicados`, { params }));
  }

  radicar(datos: DocumentoARadicar): Promise<Radicado> {
    return firstValueFrom(this.http.post<Radicado>(`${this.api}/radicados`, formulario(datos)));
  }

  documento(id: string, xml = false): Promise<Descarga> {
    const archivo = xml ? 'xml' : 'documento';
    return firstValueFrom(this.http.get<Descarga>(`${this.api}/radicados/${id}/${archivo}`));
  }

  crearEgreso(id: string, datos: EgresoDesdeRadicado): Promise<RadicadoConEgreso> {
    return firstValueFrom(
      this.http.post<RadicadoConEgreso>(`${this.api}/radicados/${id}/egreso`, datos),
    );
  }

  devolver(id: string, motivo: string): Promise<Radicado> {
    return firstValueFrom(
      this.http.post<Radicado>(`${this.api}/radicados/${id}/devolucion`, { motivo }),
    );
  }

  enlaces(): Promise<EnlaceRadicacion[]> {
    return firstValueFrom(this.http.get<EnlaceRadicacion[]>(`${this.api}/radicacion/enlaces`));
  }

  crearEnlace(datos: EnlaceRadicacionEntrada): Promise<EnlaceCreado> {
    return firstValueFrom(this.http.post<EnlaceCreado>(`${this.api}/radicacion/enlaces`, datos));
  }

  revocarEnlace(id: string): Promise<void> {
    return firstValueFrom(this.http.delete<void>(`${this.api}/radicacion/enlaces/${id}`));
  }

  // -- página pública del proveedor (sin sesión) --------------------------------------------

  portal(token: string): Promise<PortalProveedor> {
    return firstValueFrom(
      this.http.get<PortalProveedor>(`${this.api}/publico/radicacion/${encodeURIComponent(token)}`),
    );
  }

  radicarComoProveedor(token: string, datos: DocumentoARadicar): Promise<RadicadoProveedor> {
    return firstValueFrom(
      this.http.post<RadicadoProveedor>(
        `${this.api}/publico/radicacion/${encodeURIComponent(token)}`,
        formulario(datos),
      ),
    );
  }
}
