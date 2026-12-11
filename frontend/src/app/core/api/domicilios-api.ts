import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  AppConSecreto,
  AppDomicilios,
  AppDomiciliosEntrada,
  AppEnConjunto,
  CodigoVinculacion,
  DomicilioEsperado,
  EsperaDomicilio,
  EventoDomicilios,
  IngresoDomicilio,
  VinculacionDomicilios,
} from './tipos';

/** Domicilios del conjunto activo: apps aceptadas, vinculaciones y domicilios esperados. */
@Injectable({ providedIn: 'root' })
export class DomiciliosApi {
  private readonly http = inject(HttpClient);
  private readonly api = `${inject(CONFIGURACION).apiUrl}/domicilios`;

  /** El ADMIN y el consejo ven todas las apps activas; los demás, solo las aceptadas. */
  apps(): Promise<AppEnConjunto[]> {
    return firstValueFrom(this.http.get<AppEnConjunto[]>(`${this.api}/apps`));
  }

  vinculaciones(): Promise<VinculacionDomicilios[]> {
    return firstValueFrom(this.http.get<VinculacionDomicilios[]>(`${this.api}/vinculaciones`));
  }

  /** El código se muestra una sola vez: el residente lo escribe en la app. */
  vincular(unidadId: string, appId: string): Promise<CodigoVinculacion> {
    return firstValueFrom(
      this.http.post<CodigoVinculacion>(`${this.api}/vinculaciones`, {
        unidadId,
        appId,
        consentimiento: true,
      }),
    );
  }

  desvincular(vinculacionId: string): Promise<void> {
    return firstValueFrom(
      this.http.post<void>(`${this.api}/vinculaciones/${vinculacionId}/revocacion`, {}),
    );
  }

  /** La portería ve todos los vigentes; el residente, los de las unidades donde vive. */
  esperados(): Promise<DomicilioEsperado[]> {
    return firstValueFrom(this.http.get<DomicilioEsperado[]>(`${this.api}/esperados`));
  }

  esperar(espera: EsperaDomicilio): Promise<DomicilioEsperado> {
    return firstValueFrom(this.http.post<DomicilioEsperado>(`${this.api}/esperados`, espera));
  }

  cancelar(domicilioId: string): Promise<DomicilioEsperado> {
    return firstValueFrom(
      this.http.post<DomicilioEsperado>(`${this.api}/esperados/${domicilioId}/cancelacion`, {}),
    );
  }

  registrarIngreso(domicilioId: string, ingreso: IngresoDomicilio): Promise<DomicilioEsperado> {
    return firstValueFrom(
      this.http.post<DomicilioEsperado>(`${this.api}/esperados/${domicilioId}/ingreso`, ingreso),
    );
  }
}

/** SUPER_ADMIN: apps de domicilios que pueden integrarse con tuCasa. */
@Injectable({ providedIn: 'root' })
export class PlataformaDomiciliosApi {
  private readonly http = inject(HttpClient);
  private readonly api = `${inject(CONFIGURACION).apiUrl}/plataforma/domicilios`;

  apps(): Promise<AppDomicilios[]> {
    return firstValueFrom(this.http.get<AppDomicilios[]>(`${this.api}/apps`));
  }

  /** El secreto de firma llega una sola vez; en la base solo queda su referencia. */
  crear(entrada: AppDomiciliosEntrada): Promise<AppConSecreto> {
    return firstValueFrom(this.http.post<AppConSecreto>(`${this.api}/apps`, entrada));
  }

  actualizar(appId: string, entrada: AppDomiciliosEntrada): Promise<AppDomicilios> {
    return firstValueFrom(this.http.put<AppDomicilios>(`${this.api}/apps/${appId}`, entrada));
  }

  suspender(appId: string): Promise<AppDomicilios> {
    return firstValueFrom(
      this.http.post<AppDomicilios>(`${this.api}/apps/${appId}/suspension`, {}),
    );
  }

  activar(appId: string): Promise<AppDomicilios> {
    return firstValueFrom(
      this.http.post<AppDomicilios>(`${this.api}/apps/${appId}/activacion`, {}),
    );
  }

  rotarSecreto(appId: string): Promise<AppConSecreto> {
    return firstValueFrom(this.http.post<AppConSecreto>(`${this.api}/apps/${appId}/secreto`, {}));
  }

  eventos(appId: string | null): Promise<EventoDomicilios[]> {
    const params = appId ? new HttpParams().set('appId', appId) : undefined;
    return firstValueFrom(this.http.get<EventoDomicilios[]>(`${this.api}/eventos`, { params }));
  }
}
