import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { Cotizacion, TarifaPublica } from './tipos';

/** Datos públicos de la página de venta: no requieren sesión. */
@Injectable({ providedIn: 'root' })
export class PublicoApi {
  private readonly http = inject(HttpClient);
  private readonly base = `${inject(CONFIGURACION).apiUrl}/publico`;

  /** Tarifa base vigente y contacto de tuCasa, tal como los registró el súper administrador. */
  tarifa(): Promise<TarifaPublica> {
    return firstValueFrom(this.http.get<TarifaPublica>(`${this.base}/tarifa`));
  }

  /** Valor mensual y anual para una cantidad de viviendas, con el cálculo de la factura. */
  cotizar(viviendas: number): Promise<Cotizacion> {
    const params = new HttpParams().set('viviendas', viviendas);
    return firstValueFrom(this.http.get<Cotizacion>(`${this.base}/tarifa/cotizacion`, { params }));
  }
}
