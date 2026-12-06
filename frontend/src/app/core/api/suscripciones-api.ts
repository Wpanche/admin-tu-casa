import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  CondicionEntrada,
  CondicionNegociada,
  DatosFacturacion,
  Descarga,
  DetalleFacturaSuscripcion,
  DetalleSuscripcion,
  MetricasPlataforma,
  PagoSuscripcionEntrada,
  ParametrosSuscripcion,
  Periodicidad,
  Suscripcion,
  SuscripcionConjunto,
  SuscripcionEntrada,
  Tarifa,
  TarifaEntrada,
} from './tipos';

/** Suscripciones SaaS: la plataforma (súper administrador) y la vista de la administración. */
@Injectable({ providedIn: 'root' })
export class SuscripcionesApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;
  private readonly base = `${this.api}/plataforma`;

  private suscripcion(id: string, accion = ''): string {
    return `${this.base}/suscripciones/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  private factura(id: string, accion = ''): string {
    return `${this.base}/facturas-suscripcion/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  // -- tarifa base y emisor ----------------------------------------------------------------

  tarifas(): Promise<Tarifa[]> {
    return firstValueFrom(this.http.get<Tarifa[]>(`${this.base}/tarifas`));
  }

  crearTarifa(entrada: TarifaEntrada): Promise<Tarifa> {
    return firstValueFrom(this.http.post<Tarifa>(`${this.base}/tarifas`, entrada));
  }

  datosFacturacion(): Promise<DatosFacturacion | null> {
    return firstValueFrom(this.http.get<DatosFacturacion | null>(`${this.base}/datos-facturacion`));
  }

  guardarDatosFacturacion(datos: DatosFacturacion): Promise<DatosFacturacion> {
    return firstValueFrom(this.http.put<DatosFacturacion>(`${this.base}/datos-facturacion`, datos));
  }

  parametros(): Promise<ParametrosSuscripcion> {
    return firstValueFrom(
      this.http.get<ParametrosSuscripcion>(`${this.base}/parametros-suscripcion`),
    );
  }

  guardarParametros(parametros: ParametrosSuscripcion): Promise<ParametrosSuscripcion> {
    return firstValueFrom(
      this.http.put<ParametrosSuscripcion>(`${this.base}/parametros-suscripcion`, parametros),
    );
  }

  metricas(): Promise<MetricasPlataforma> {
    return firstValueFrom(this.http.get<MetricasPlataforma>(`${this.base}/metricas`));
  }

  // -- suscripciones -----------------------------------------------------------------------

  suscripciones(): Promise<Suscripcion[]> {
    return firstValueFrom(this.http.get<Suscripcion[]>(`${this.base}/suscripciones`));
  }

  crearSuscripcion(entrada: SuscripcionEntrada): Promise<Suscripcion> {
    return firstValueFrom(this.http.post<Suscripcion>(`${this.base}/suscripciones`, entrada));
  }

  detalle(id: string): Promise<DetalleSuscripcion> {
    return firstValueFrom(this.http.get<DetalleSuscripcion>(this.suscripcion(id)));
  }

  cambiarPeriodicidad(id: string, periodicidad: Periodicidad): Promise<Suscripcion> {
    return firstValueFrom(
      this.http.put<Suscripcion>(this.suscripcion(id, 'periodicidad'), { periodicidad }),
    );
  }

  cancelar(id: string, motivo: string): Promise<Suscripcion> {
    return firstValueFrom(
      this.http.post<Suscripcion>(this.suscripcion(id, 'cancelacion'), { motivo }),
    );
  }

  /** Reactiva una suscripción cancelada; responde 409 FACTURAS_PENDIENTES si debe facturas. */
  reactivar(id: string, motivo: string): Promise<Suscripcion> {
    return firstValueFrom(
      this.http.post<Suscripcion>(this.suscripcion(id, 'reactivacion'), { motivo }),
    );
  }

  registrarCondicion(id: string, entrada: CondicionEntrada): Promise<CondicionNegociada> {
    return firstValueFrom(
      this.http.post<CondicionNegociada>(this.suscripcion(id, 'condiciones'), entrada),
    );
  }

  terminarCondicion(
    id: string,
    condicionId: string,
    vigenteHasta: string,
  ): Promise<CondicionNegociada> {
    return firstValueFrom(
      this.http.post<CondicionNegociada>(
        this.suscripcion(id, `condiciones/${encodeURIComponent(condicionId)}/fin`),
        { vigenteHasta },
      ),
    );
  }

  // -- facturas y pagos ----------------------------------------------------------------------

  detalleFactura(id: string): Promise<DetalleFacturaSuscripcion> {
    return firstValueFrom(this.http.get<DetalleFacturaSuscripcion>(this.factura(id)));
  }

  registrarPago(id: string, pago: PagoSuscripcionEntrada): Promise<DetalleFacturaSuscripcion> {
    return firstValueFrom(
      this.http.post<DetalleFacturaSuscripcion>(this.factura(id, 'pagos'), pago),
    );
  }

  anularFactura(id: string, motivo: string): Promise<DetalleFacturaSuscripcion> {
    return firstValueFrom(
      this.http.post<DetalleFacturaSuscripcion>(this.factura(id, 'anulacion'), { motivo }),
    );
  }

  pdfFactura(id: string): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.factura(id, 'pdf')));
  }

  // -- vista de la administración del conjunto ------------------------------------------------

  delConjunto(): Promise<SuscripcionConjunto> {
    return firstValueFrom(this.http.get<SuscripcionConjunto>(`${this.api}/suscripcion`));
  }

  pdfFacturaConjunto(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/suscripcion/facturas/${encodeURIComponent(id)}/pdf`),
    );
  }
}
