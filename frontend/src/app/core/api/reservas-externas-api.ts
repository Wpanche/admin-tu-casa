import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type { EnlacePagoExterno, ReservaExterna, ReservaExternaPublica } from './tipos';

/**
 * Reservas de zonas comunes y celdas de visitantes que hacen personas que no viven en el
 * conjunto (README, 6.31). La administración las aprueba y revisa las transferencias; portería
 * ve las del día. El externo consulta, paga o cancela con el enlace que le llegó por correo.
 */
@Injectable({ providedIn: 'root' })
export class ReservasExternasApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private ruta(id: string, sufijo: string): string {
    return `${this.api}/reservas-externas/${encodeURIComponent(id)}${sufijo}`;
  }

  private publica(token: string, sufijo = ''): string {
    return `${this.api}/publico/reservas-externas/${encodeURIComponent(token)}${sufijo}`;
  }

  // -- administración y portería ------------------------------------------------------

  listar(): Promise<ReservaExterna[]> {
    return firstValueFrom(this.http.get<ReservaExterna[]>(`${this.api}/reservas-externas`));
  }

  /** Reservas confirmadas que se cruzan con hoy (portería). */
  delDia(): Promise<ReservaExterna[]> {
    return firstValueFrom(this.http.get<ReservaExterna[]>(`${this.api}/reservas-externas/hoy`));
  }

  aprobar(id: string): Promise<ReservaExterna> {
    return firstValueFrom(this.http.post<ReservaExterna>(this.ruta(id, '/aprobacion'), {}));
  }

  rechazar(id: string, motivo: string): Promise<ReservaExterna> {
    return firstValueFrom(this.http.post<ReservaExterna>(this.ruta(id, '/rechazo'), { motivo }));
  }

  cancelar(id: string, motivo: string): Promise<ReservaExterna> {
    return firstValueFrom(
      this.http.post<ReservaExterna>(this.ruta(id, '/cancelacion'), { motivo }),
    );
  }

  revisarTransferencia(
    pagoId: string,
    aprobado: boolean,
    motivo: string | null,
  ): Promise<ReservaExterna> {
    return firstValueFrom(
      this.http.post<ReservaExterna>(
        `${this.api}/reservas-externas/pagos/${encodeURIComponent(pagoId)}/revision`,
        { aprobado, motivo },
      ),
    );
  }

  // -- el externo, con el enlace ------------------------------------------------------

  consultar(token: string): Promise<ReservaExternaPublica> {
    return firstValueFrom(this.http.get<ReservaExternaPublica>(this.publica(token)));
  }

  /** Abre el checkout de Wompi por el valor de la reserva aprobada. */
  pagarConWompi(token: string): Promise<EnlacePagoExterno> {
    return firstValueFrom(this.http.post<EnlacePagoExterno>(this.publica(token, '/wompi'), {}));
  }

  /** Al volver del checkout: consulta en Wompi si el pago ya se aprobó. */
  verificarPago(token: string): Promise<ReservaExternaPublica> {
    return firstValueFrom(
      this.http.post<ReservaExternaPublica>(this.publica(token, '/verificacion'), {}),
    );
  }

  reportarTransferencia(token: string, referencia: string): Promise<ReservaExternaPublica> {
    return firstValueFrom(
      this.http.post<ReservaExternaPublica>(this.publica(token, '/transferencia'), {
        referencia,
      }),
    );
  }

  cancelarComoExterno(token: string): Promise<ReservaExternaPublica> {
    return firstValueFrom(
      this.http.post<ReservaExternaPublica>(this.publica(token, '/cancelacion'), {}),
    );
  }
}
