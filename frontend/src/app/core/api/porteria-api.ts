import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Acceso,
  AccesoManual,
  AprobacionEnPorteria,
  CategoriaMinuta,
  Correspondencia,
  Descarga,
  EstadoCorrespondencia,
  FichaUnidad,
  IngresoEntrada,
  Minuta,
  ProtocoloEntrada,
  ResultadoBusqueda,
  ResultadoCodigo,
  TipoCorrespondencia,
  VisitaPorteria,
} from './tipos';

export interface FiltroFechas {
  readonly desde?: string;
  readonly hasta?: string;
}

function parametros(valores: Record<string, string | boolean | undefined | null>): HttpParams {
  let params = new HttpParams();
  for (const [clave, valor] of Object.entries(valores)) {
    if (valor !== undefined && valor !== null && valor !== '')
      params = params.set(clave, String(valor));
  }
  return params;
}

/** Operación de portería: búsqueda, validación de visitas, accesos, correspondencia y minuta. */
@Injectable({ providedIn: 'root' })
export class PorteriaApi {
  private readonly http = inject(HttpClient);
  private readonly base = inject(CONFIGURACION).apiUrl;

  buscar(q: string): Promise<ResultadoBusqueda[]> {
    return firstValueFrom(
      this.http.get<ResultadoBusqueda[]>(`${this.base}/porteria/buscar`, {
        params: parametros({ q }),
      }),
    );
  }

  ficha(unidadId: string): Promise<FichaUnidad> {
    return firstValueFrom(
      this.http.get<FichaUnidad>(`${this.base}/porteria/unidades/${encodeURIComponent(unidadId)}`),
    );
  }

  /** Busca una autorización por el contenido del QR o el código corto. */
  porCodigo(valor: string): Promise<ResultadoCodigo> {
    return firstValueFrom(
      this.http.post<ResultadoCodigo>(`${this.base}/porteria/visitas/codigo`, { valor }),
    );
  }

  visitasPorDocumento(documento: string): Promise<VisitaPorteria[]> {
    return firstValueFrom(
      this.http.get<VisitaPorteria[]>(`${this.base}/porteria/visitas`, {
        params: parametros({ documento }),
      }),
    );
  }

  visitasPorUnidad(unidadId: string): Promise<VisitaPorteria[]> {
    return firstValueFrom(
      this.http.get<VisitaPorteria[]>(`${this.base}/porteria/visitas`, {
        params: parametros({ unidad_id: unidadId }),
      }),
    );
  }

  /** Visitante sin autorización previa: se pide aprobación al residente. */
  pedirAprobacion(entrada: AprobacionEnPorteria): Promise<VisitaPorteria> {
    return firstValueFrom(this.http.post<VisitaPorteria>(`${this.base}/porteria/visitas`, entrada));
  }

  visita(id: string): Promise<VisitaPorteria> {
    return firstValueFrom(
      this.http.get<VisitaPorteria>(`${this.base}/porteria/visitas/${encodeURIComponent(id)}`),
    );
  }

  registrarIngreso(id: string, entrada: IngresoEntrada): Promise<Acceso> {
    return firstValueFrom(
      this.http.post<Acceso>(
        `${this.base}/porteria/visitas/${encodeURIComponent(id)}/ingreso`,
        entrada,
      ),
    );
  }

  /** Ingreso según el protocolo del conjunto cuando el residente no responde. */
  aplicarProtocolo(id: string, entrada: ProtocoloEntrada): Promise<Acceso> {
    return firstValueFrom(
      this.http.post<Acceso>(
        `${this.base}/porteria/visitas/${encodeURIComponent(id)}/protocolo`,
        entrada,
      ),
    );
  }

  registrarAccesoManual(entrada: AccesoManual): Promise<Acceso> {
    return firstValueFrom(this.http.post<Acceso>(`${this.base}/porteria/accesos`, entrada));
  }

  accesos(filtro: FiltroFechas & { unidadId?: string; abiertos?: boolean }): Promise<Acceso[]> {
    const params = parametros({
      desde: filtro.desde,
      hasta: filtro.hasta,
      unidad_id: filtro.unidadId,
      abiertos: filtro.abiertos,
    });
    return firstValueFrom(this.http.get<Acceso[]>(`${this.base}/porteria/accesos`, { params }));
  }

  registrarSalida(id: string): Promise<Acceso> {
    return firstValueFrom(
      this.http.post<Acceso>(`${this.base}/porteria/accesos/${encodeURIComponent(id)}/salida`, {}),
    );
  }

  registrarCorrespondencia(
    unidadId: string,
    tipo: TipoCorrespondencia,
    remitente: string | null,
    foto: File | null,
  ): Promise<Correspondencia> {
    const datos = new FormData();
    datos.append('unidadId', unidadId);
    datos.append('tipo', tipo);
    if (remitente) datos.append('remitente', remitente);
    if (foto) datos.append('foto', foto);
    return firstValueFrom(this.http.post<Correspondencia>(`${this.base}/correspondencia`, datos));
  }

  correspondencia(estado?: EstadoCorrespondencia): Promise<Correspondencia[]> {
    return firstValueFrom(
      this.http.get<Correspondencia[]>(`${this.base}/correspondencia`, {
        params: parametros({ estado }),
      }),
    );
  }

  entregar(id: string, recibidoPor: string): Promise<Correspondencia> {
    return firstValueFrom(
      this.http.post<Correspondencia>(
        `${this.base}/correspondencia/${encodeURIComponent(id)}/entrega`,
        {
          recibidoPor,
        },
      ),
    );
  }

  fotoCorrespondencia(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/correspondencia/${encodeURIComponent(id)}/foto`),
    );
  }

  anotar(categoria: CategoriaMinuta, descripcion: string, foto: File | null): Promise<Minuta> {
    const datos = new FormData();
    datos.append('categoria', categoria);
    datos.append('descripcion', descripcion);
    if (foto) datos.append('foto', foto);
    return firstValueFrom(this.http.post<Minuta>(`${this.base}/porteria/minuta`, datos));
  }

  minuta(filtro: FiltroFechas & { categoria?: CategoriaMinuta }): Promise<Minuta[]> {
    const params = parametros({
      desde: filtro.desde,
      hasta: filtro.hasta,
      categoria: filtro.categoria,
    });
    return firstValueFrom(this.http.get<Minuta[]>(`${this.base}/porteria/minuta`, { params }));
  }

  fotoMinuta(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.base}/porteria/minuta/${encodeURIComponent(id)}/foto`),
    );
  }
}
