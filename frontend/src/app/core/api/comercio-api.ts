import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CategoriaComercio,
  CategoriaComercioEntrada,
  Descarga,
  DisponibilidadComercio,
  Emprendimiento,
  EstadisticaPauta,
  EstadoEmprendimiento,
  EstadoReporte,
  OrigenEmprendimiento,
  Pauta,
  PautaEntrada,
  PlanPublicidad,
  PlanPublicidadEntrada,
  ReportePublicacion,
  Tienda,
  TiendaCercana,
  TiendaEnConjunto,
  TiendaEntrada,
  TipoPublicacion,
  UbicacionConjunto,
  UbicacionEntrada,
} from './tipos';

/** Datos del formulario de publicación de un emprendimiento (se envía como multipart). */
export interface NuevoEmprendimiento {
  readonly origen: OrigenEmprendimiento;
  readonly unidadId: string | null;
  readonly nombre: string;
  readonly responsableNombre: string;
  readonly categoriaId: string;
  readonly descripcion: string;
  readonly horario: string;
  readonly whatsapp: string;
  readonly telefono: string;
  readonly sitioWeb: string;
  readonly mostrarUnidad: boolean;
  readonly aceptaDatos: boolean;
  readonly declaraCumplimiento: boolean;
  readonly fotos: readonly File[];
}

/** Comercio vecinal dentro del conjunto activo: tiendas cerca, emprendimientos y reportes. */
@Injectable({ providedIn: 'root' })
export class ComercioApi {
  private readonly http = inject(HttpClient);
  private readonly api = `${inject(CONFIGURACION).apiUrl}/comercio`;

  disponibilidad(): Promise<DisponibilidadComercio> {
    return firstValueFrom(this.http.get<DisponibilidadComercio>(`${this.api}/disponibilidad`));
  }

  categorias(): Promise<CategoriaComercio[]> {
    return firstValueFrom(this.http.get<CategoriaComercio[]>(`${this.api}/categorias`));
  }

  // -- tiendas ----------------------------------------------------------------------------

  tiendas(categoriaId: string | null): Promise<TiendaCercana[]> {
    const params = categoriaId ? new HttpParams().set('categoriaId', categoriaId) : undefined;
    return firstValueFrom(this.http.get<TiendaCercana[]>(`${this.api}/tiendas`, { params }));
  }

  tarjeta(): Promise<TiendaCercana[]> {
    return firstValueFrom(this.http.get<TiendaCercana[]>(`${this.api}/tarjeta`));
  }

  registrarContacto(tiendaId: string): Promise<void> {
    return firstValueFrom(this.http.post<void>(`${this.api}/tiendas/${tiendaId}/contacto`, {}));
  }

  ocultarTarjeta(oculta: boolean): Promise<unknown> {
    return firstValueFrom(
      this.http.put(`${this.api}/preferencias`, { ocultaTarjetaInicio: oculta }),
    );
  }

  tiendasDelConjunto(): Promise<TiendaEnConjunto[]> {
    return firstValueFrom(this.http.get<TiendaEnConjunto[]>(`${this.api}/tiendas-del-conjunto`));
  }

  // -- emprendimientos --------------------------------------------------------------------

  emprendimientos(estado: EstadoEmprendimiento | null = null): Promise<Emprendimiento[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(
      this.http.get<Emprendimiento[]>(`${this.api}/emprendimientos`, { params }),
    );
  }

  misEmprendimientos(): Promise<Emprendimiento[]> {
    return firstValueFrom(this.http.get<Emprendimiento[]>(`${this.api}/emprendimientos/mios`));
  }

  publicar(datos: NuevoEmprendimiento): Promise<Emprendimiento> {
    const cuerpo = new FormData();
    cuerpo.append('origen', datos.origen);
    if (datos.unidadId) cuerpo.append('unidadId', datos.unidadId);
    cuerpo.append('nombre', datos.nombre);
    cuerpo.append('responsableNombre', datos.responsableNombre);
    cuerpo.append('categoriaId', datos.categoriaId);
    cuerpo.append('descripcion', datos.descripcion);
    for (const campo of ['horario', 'whatsapp', 'telefono', 'sitioWeb'] as const) {
      const valor = datos[campo].trim();
      if (valor) cuerpo.append(campo, valor);
    }
    cuerpo.append('mostrarUnidad', String(datos.mostrarUnidad));
    cuerpo.append('aceptaDatos', String(datos.aceptaDatos));
    cuerpo.append('declaraCumplimiento', String(datos.declaraCumplimiento));
    for (const foto of datos.fotos) cuerpo.append('fotos', foto);
    return firstValueFrom(this.http.post<Emprendimiento>(`${this.api}/emprendimientos`, cuerpo));
  }

  private accion(id: string, accion: string, cuerpo: object = {}): Promise<Emprendimiento> {
    return firstValueFrom(
      this.http.post<Emprendimiento>(`${this.api}/emprendimientos/${id}/${accion}`, cuerpo),
    );
  }

  aprobar(id: string): Promise<Emprendimiento> {
    return this.accion(id, 'aprobacion');
  }

  rechazar(id: string, motivo: string): Promise<Emprendimiento> {
    return this.accion(id, 'rechazo', { motivo });
  }

  pausar(id: string, motivo: string): Promise<Emprendimiento> {
    return this.accion(id, 'pausa', { motivo });
  }

  retirar(id: string): Promise<Emprendimiento> {
    return this.accion(id, 'retiro');
  }

  foto(id: string, fotoId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/emprendimientos/${id}/fotos/${fotoId}`),
    );
  }

  // -- reportes ---------------------------------------------------------------------------

  reportar(tipo: TipoPublicacion, publicacionId: string, motivo: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/reportes`, {
        tipoPublicacion: tipo,
        publicacionId,
        motivo,
      }),
    );
  }

  reportes(abiertos: boolean): Promise<ReportePublicacion[]> {
    const params = new HttpParams().set('abiertos', abiertos);
    return firstValueFrom(this.http.get<ReportePublicacion[]>(`${this.api}/reportes`, { params }));
  }

  atenderReporte(
    id: string,
    estado: EstadoReporte,
    respuesta: string,
  ): Promise<ReportePublicacion> {
    return firstValueFrom(
      this.http.post<ReportePublicacion>(`${this.api}/reportes/${id}/atencion`, {
        estado,
        respuesta,
      }),
    );
  }
}

/** Consola del SUPER_ADMIN: categorías, ubicaciones, tiendas, planes, pautas y reportes. */
@Injectable({ providedIn: 'root' })
export class PlataformaComercioApi {
  private readonly http = inject(HttpClient);
  private readonly api = `${inject(CONFIGURACION).apiUrl}/plataforma/comercio`;

  categorias(): Promise<CategoriaComercio[]> {
    return firstValueFrom(this.http.get<CategoriaComercio[]>(`${this.api}/categorias`));
  }

  crearCategoria(datos: CategoriaComercioEntrada): Promise<CategoriaComercio> {
    return firstValueFrom(this.http.post<CategoriaComercio>(`${this.api}/categorias`, datos));
  }

  actualizarCategoria(id: string, datos: CategoriaComercioEntrada): Promise<CategoriaComercio> {
    return firstValueFrom(this.http.put<CategoriaComercio>(`${this.api}/categorias/${id}`, datos));
  }

  ubicaciones(): Promise<UbicacionConjunto[]> {
    return firstValueFrom(this.http.get<UbicacionConjunto[]>(`${this.api}/conjuntos`));
  }

  ubicar(conjuntoId: string, datos: UbicacionEntrada): Promise<void> {
    return firstValueFrom(
      this.http.put<void>(`${this.api}/conjuntos/${conjuntoId}/ubicacion`, datos),
    );
  }

  tiendas(): Promise<Tienda[]> {
    return firstValueFrom(this.http.get<Tienda[]>(`${this.api}/tiendas`));
  }

  crearTienda(datos: TiendaEntrada): Promise<Tienda> {
    return firstValueFrom(this.http.post<Tienda>(`${this.api}/tiendas`, datos));
  }

  actualizarTienda(id: string, datos: TiendaEntrada): Promise<Tienda> {
    return firstValueFrom(this.http.put<Tienda>(`${this.api}/tiendas/${id}`, datos));
  }

  verificar(id: string): Promise<Tienda> {
    return firstValueFrom(this.http.post<Tienda>(`${this.api}/tiendas/${id}/verificacion`, {}));
  }

  suspender(id: string, motivo: string): Promise<Tienda> {
    return firstValueFrom(
      this.http.post<Tienda>(`${this.api}/tiendas/${id}/suspension`, { motivo }),
    );
  }

  estadisticas(id: string, meses: number): Promise<EstadisticaPauta[]> {
    const params = new HttpParams().set('meses', meses);
    return firstValueFrom(
      this.http.get<EstadisticaPauta[]>(`${this.api}/tiendas/${id}/estadisticas`, { params }),
    );
  }

  planes(): Promise<PlanPublicidad[]> {
    return firstValueFrom(this.http.get<PlanPublicidad[]>(`${this.api}/planes`));
  }

  crearPlan(datos: PlanPublicidadEntrada): Promise<PlanPublicidad> {
    return firstValueFrom(this.http.post<PlanPublicidad>(`${this.api}/planes`, datos));
  }

  retirarPlan(id: string): Promise<PlanPublicidad> {
    return firstValueFrom(this.http.post<PlanPublicidad>(`${this.api}/planes/${id}/retiro`, {}));
  }

  pautas(tiendaId: string): Promise<Pauta[]> {
    return firstValueFrom(this.http.get<Pauta[]>(`${this.api}/tiendas/${tiendaId}/pautas`));
  }

  crearPauta(tiendaId: string, datos: PautaEntrada): Promise<Pauta> {
    return firstValueFrom(this.http.post<Pauta>(`${this.api}/tiendas/${tiendaId}/pautas`, datos));
  }

  registrarPago(pautaId: string, referencia: string): Promise<Pauta> {
    return firstValueFrom(
      this.http.post<Pauta>(`${this.api}/pautas/${pautaId}/pago`, { referencia }),
    );
  }

  anularPauta(pautaId: string, motivo: string): Promise<Pauta> {
    return firstValueFrom(
      this.http.post<Pauta>(`${this.api}/pautas/${pautaId}/anulacion`, { motivo }),
    );
  }

  reportes(abiertos: boolean): Promise<ReportePublicacion[]> {
    const params = new HttpParams().set('abiertos', abiertos);
    return firstValueFrom(this.http.get<ReportePublicacion[]>(`${this.api}/reportes`, { params }));
  }

  atenderReporte(
    id: string,
    estado: EstadoReporte,
    respuesta: string,
  ): Promise<ReportePublicacion> {
    return firstValueFrom(
      this.http.post<ReportePublicacion>(`${this.api}/reportes/${id}/atencion`, {
        estado,
        respuesta,
      }),
    );
  }
}
