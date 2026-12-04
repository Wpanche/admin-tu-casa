import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  Descarga,
  EjecucionPresupuestal,
  IngresoPresupuesto,
  Presupuesto,
  SimulacionCuotas,
} from './tipos';

export interface AprobacionPresupuesto {
  readonly fechaAsamblea: string;
  readonly acta: File;
  readonly observaciones: string;
}

/** Presupuesto anual: borrador, versiones aprobadas por la asamblea, cuotas y ejecución. */
@Injectable({ providedIn: 'root' })
export class PresupuestoApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private ruta(anio: number, accion = ''): string {
    return `${this.api}/presupuestos/${anio}${accion ? `/${accion}` : ''}`;
  }

  consultar(anio: number): Promise<Presupuesto> {
    return firstValueFrom(this.http.get<Presupuesto>(this.ruta(anio)));
  }

  guardarIngresos(anio: number, ingresos: readonly IngresoPresupuesto[]): Promise<Presupuesto> {
    return firstValueFrom(this.http.put<Presupuesto>(this.ruta(anio, 'ingresos'), { ingresos }));
  }

  aprobar(anio: number, datos: AprobacionPresupuesto): Promise<Presupuesto> {
    const cuerpo = new FormData();
    cuerpo.append('fechaAsamblea', datos.fechaAsamblea);
    cuerpo.append('acta', datos.acta);
    if (datos.observaciones.trim()) cuerpo.append('observaciones', datos.observaciones.trim());
    return firstValueFrom(this.http.post<Presupuesto>(this.ruta(anio, 'aprobaciones'), cuerpo));
  }

  acta(anio: number, version: number): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.ruta(anio, `versiones/${version}/acta`)));
  }

  cuotas(anio: number): Promise<SimulacionCuotas> {
    return firstValueFrom(this.http.get<SimulacionCuotas>(this.ruta(anio, 'cuotas')));
  }

  ejecucion(anio: number): Promise<EjecucionPresupuestal> {
    return firstValueFrom(this.http.get<EjecucionPresupuestal>(this.ruta(anio, 'ejecucion')));
  }
}
