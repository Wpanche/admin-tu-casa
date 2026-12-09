import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  DecisionVoto,
  Descarga,
  DetalleLicitacion,
  LicitacionEntrada,
  PortalPropuesta,
  RegistroProveedor,
  ResumenLicitacion,
} from './tipos';

/** Lo que el proveedor invitado envía como propuesta. */
export interface PropuestaAEnviar {
  readonly valor: number;
  readonly plazoDias: number;
  readonly descripcion: string;
  readonly documento: File;
}

/**
 * Licitaciones del conjunto (con propuestas selladas hasta el cierre) y los registros que los
 * proveedores envían desde la página pública.
 */
@Injectable({ providedIn: 'root' })
export class LicitacionesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private ruta(id: string, sufijo = ''): string {
    return `${this.api}/licitaciones/${encodeURIComponent(id)}${sufijo}`;
  }

  listar(): Promise<ResumenLicitacion[]> {
    return firstValueFrom(this.http.get<ResumenLicitacion[]>(`${this.api}/licitaciones`));
  }

  detalle(id: string): Promise<DetalleLicitacion> {
    return firstValueFrom(this.http.get<DetalleLicitacion>(this.ruta(id)));
  }

  async crear(entrada: LicitacionEntrada): Promise<string> {
    const creada = await firstValueFrom(
      this.http.post<{ id: string }>(`${this.api}/licitaciones`, entrada),
    );
    return creada.id;
  }

  actualizar(id: string, entrada: LicitacionEntrada): Promise<DetalleLicitacion> {
    return firstValueFrom(this.http.put<DetalleLicitacion>(this.ruta(id), entrada));
  }

  abrir(id: string): Promise<DetalleLicitacion> {
    return firstValueFrom(this.http.post<DetalleLicitacion>(this.ruta(id, '/apertura'), {}));
  }

  ampliar(id: string, cierraEn: string): Promise<DetalleLicitacion> {
    return firstValueFrom(
      this.http.post<DetalleLicitacion>(this.ruta(id, '/ampliacion'), { cierraEn }),
    );
  }

  /** Invita al proveedor; el correo con el enlace sale desde el backend. */
  async invitar(id: string, proveedorId: string, correo: string): Promise<void> {
    await firstValueFrom(this.http.post(this.ruta(id, '/invitaciones'), { proveedorId, correo }));
  }

  terminar(
    id: string,
    estado: 'DESIERTA' | 'CANCELADA',
    motivo: string,
  ): Promise<DetalleLicitacion> {
    return firstValueFrom(
      this.http.post<DetalleLicitacion>(this.ruta(id, '/termino'), { estado, motivo }),
    );
  }

  adjudicar(
    id: string,
    propuestaId: string,
    motivo: string | null,
    justificacion: string | null,
  ): Promise<DetalleLicitacion> {
    return firstValueFrom(
      this.http.post<DetalleLicitacion>(this.ruta(id, '/adjudicacion'), {
        propuestaId,
        motivo,
        justificacion,
      }),
    );
  }

  votar(id: string, decision: DecisionVoto, comentario: string | null): Promise<DetalleLicitacion> {
    return firstValueFrom(
      this.http.post<DetalleLicitacion>(this.ruta(id, '/votos'), { decision, comentario }),
    );
  }

  documentoPropuesta(id: string, propuestaId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        this.ruta(id, `/propuestas/${encodeURIComponent(propuestaId)}/documento`),
      ),
    );
  }

  registros(): Promise<RegistroProveedor[]> {
    return firstValueFrom(this.http.get<RegistroProveedor[]>(`${this.api}/proveedores/registros`));
  }

  private registro(id: string, sufijo: string): string {
    return `${this.api}/proveedores/registros/${encodeURIComponent(id)}${sufijo}`;
  }

  aprobarRegistro(id: string): Promise<RegistroProveedor> {
    return firstValueFrom(this.http.post<RegistroProveedor>(this.registro(id, '/aprobacion'), {}));
  }

  rechazarRegistro(id: string, motivo: string): Promise<RegistroProveedor> {
    return firstValueFrom(
      this.http.post<RegistroProveedor>(this.registro(id, '/rechazo'), { motivo }),
    );
  }

  documentoRegistro(id: string, cual: 'rut' | 'camara'): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.registro(id, `/${cual}`)));
  }

  /** Página del proveedor invitado: el token del enlace es la credencial. */
  portal(token: string): Promise<PortalPropuesta> {
    return firstValueFrom(
      this.http.get<PortalPropuesta>(
        `${this.api}/publico/licitaciones/${encodeURIComponent(token)}`,
      ),
    );
  }

  proponer(token: string, propuesta: PropuestaAEnviar): Promise<PortalPropuesta> {
    const cuerpo = new FormData();
    cuerpo.append('valor', String(propuesta.valor));
    cuerpo.append('plazoDias', String(propuesta.plazoDias));
    cuerpo.append('descripcion', propuesta.descripcion.trim());
    cuerpo.append('documento', propuesta.documento, propuesta.documento.name);
    return firstValueFrom(
      this.http.post<PortalPropuesta>(
        `${this.api}/publico/licitaciones/${encodeURIComponent(token)}`,
        cuerpo,
      ),
    );
  }
}
