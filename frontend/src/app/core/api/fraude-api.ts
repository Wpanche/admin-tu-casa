import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  ConsumoMensualIA,
  ConversionSenalEntrada,
  DisponibilidadSenales,
  EntradaBitacoraVigilancia,
  EstadoIA,
  EstadoSenal,
  HabilitacionIA,
  HabilitacionIAEntrada,
  Hallazgo,
  RevisionIA,
  SenalRiesgo,
} from './tipos';

/**
 * Vigilancia antifraude con IA: activación, bitácora, consumo y revisiones (súper
 * administrador, sin el contenido de las señales) y la bandeja de señales del consejo, del
 * auditor y del revisor fiscal. Apagada, las rutas del conjunto responden 404.
 */
@Injectable({ providedIn: 'root' })
export class FraudeApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;
  private readonly base = `${this.api}/plataforma/ia`;

  private habilitacion(conjuntoId: string, accion = ''): string {
    return `${this.base}/habilitaciones/${encodeURIComponent(conjuntoId)}${accion ? `/${accion}` : ''}`;
  }

  private senal(id: string, accion = ''): string {
    return `${this.api}/senales/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  // -- plataforma ----------------------------------------------------------------------------

  estado(): Promise<EstadoIA> {
    return firstValueFrom(this.http.get<EstadoIA>(this.base));
  }

  habilitaciones(): Promise<HabilitacionIA[]> {
    return firstValueFrom(this.http.get<HabilitacionIA[]>(`${this.base}/habilitaciones`));
  }

  habilitar(conjuntoId: string, entrada: HabilitacionIAEntrada): Promise<HabilitacionIA> {
    return firstValueFrom(this.http.put<HabilitacionIA>(this.habilitacion(conjuntoId), entrada));
  }

  deshabilitar(conjuntoId: string, motivo: string): Promise<HabilitacionIA> {
    return firstValueFrom(
      this.http.post<HabilitacionIA>(this.habilitacion(conjuntoId, 'deshabilitacion'), { motivo }),
    );
  }

  bitacora(conjuntoId: string): Promise<EntradaBitacoraVigilancia[]> {
    return firstValueFrom(
      this.http.get<EntradaBitacoraVigilancia[]>(this.habilitacion(conjuntoId, 'bitacora')),
    );
  }

  consumo(meses: number): Promise<ConsumoMensualIA[]> {
    const params = new HttpParams().set('meses', meses);
    return firstValueFrom(this.http.get<ConsumoMensualIA[]>(`${this.base}/consumo`, { params }));
  }

  revisiones(conjuntoId: string): Promise<RevisionIA[]> {
    return firstValueFrom(this.http.get<RevisionIA[]>(this.habilitacion(conjuntoId, 'revisiones')));
  }

  solicitarRevision(conjuntoId: string, desde: string, hasta: string): Promise<RevisionIA> {
    return firstValueFrom(
      this.http.post<RevisionIA>(this.habilitacion(conjuntoId, 'revisiones'), { desde, hasta }),
    );
  }

  // -- bandeja de señales --------------------------------------------------------------------

  /** 404 si la vigilancia está apagada en el conjunto activo. */
  disponibilidad(): Promise<DisponibilidadSenales> {
    return firstValueFrom(
      this.http.get<DisponibilidadSenales>(`${this.api}/senales/disponibilidad`),
    );
  }

  senales(estado: EstadoSenal | null): Promise<SenalRiesgo[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(this.http.get<SenalRiesgo[]>(`${this.api}/senales`, { params }));
  }

  tomar(id: string): Promise<SenalRiesgo> {
    return firstValueFrom(this.http.post<SenalRiesgo>(this.senal(id, 'revision'), {}));
  }

  descartar(id: string, motivo: string): Promise<SenalRiesgo> {
    return firstValueFrom(this.http.post<SenalRiesgo>(this.senal(id, 'descarte'), { motivo }));
  }

  convertir(id: string, entrada: ConversionSenalEntrada): Promise<Hallazgo> {
    return firstValueFrom(this.http.post<Hallazgo>(this.senal(id, 'hallazgo'), entrada));
  }
}
