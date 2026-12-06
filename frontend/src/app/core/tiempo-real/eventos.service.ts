import { DestroyRef, inject, Injectable } from '@angular/core';
import { fetchEventSource } from '@microsoft/fetch-event-source';
import { Observable, filter, share } from 'rxjs';
import { AutenticacionService } from '../auth/autenticacion.service';
import { CONFIGURACION } from '../config/configuracion';
import { SesionService } from '../sesion/sesion.service';

/** Aviso de cambio del servidor. Solo trae el tipo: la pantalla vuelve a pedir sus datos. */
export interface EventoTiempoReal {
  readonly tipo: string;
  readonly datos: Readonly<Record<string, string>>;
}

/** Tipo que envía el cliente al reconectarse o el servidor si se perdieron avisos. */
export const RESINCRONIZAR = 'RESINCRONIZAR';

const ESPERA_INICIAL_MS = 1000;
const ESPERA_MAXIMA_MS = 30000;

class ErrorDefinitivo extends Error {}

/**
 * Una sola conexión SSE (`GET /eventos`) compartida por las pantallas abiertas. Se abre con
 * el primer suscriptor y se cierra con el último. El servidor cierra el flujo
 * periódicamente; el cliente se reconecta con un token vigente y emite `RESINCRONIZAR`
 * para que cada pantalla recargue lo que pudo perderse mientras tanto.
 */
@Injectable({ providedIn: 'root' })
export class EventosService {
  private readonly auth = inject(AutenticacionService);
  private readonly sesion = inject(SesionService);
  private readonly apiUrl = inject(CONFIGURACION).apiUrl;

  private readonly flujo$ = new Observable<EventoTiempoReal>((suscriptor) => {
    const control = new AbortController();
    void this.conectar(control.signal, (evento) => suscriptor.next(evento));
    return () => control.abort();
  }).pipe(share());

  /** Eventos de los tipos indicados más `RESINCRONIZAR`. */
  escuchar(...tipos: string[]): Observable<EventoTiempoReal> {
    const buscados = new Set([...tipos, RESINCRONIZAR]);
    return this.flujo$.pipe(filter((e) => buscados.has(e.tipo)));
  }

  private async conectar(senal: AbortSignal, emitir: (e: EventoTiempoReal) => void): Promise<void> {
    let espera = ESPERA_INICIAL_MS;
    let primera = true;
    while (!senal.aborted) {
      const conjuntoId = this.sesion.conjuntoActivoId();
      const token = await this.auth.tokenAcceso();
      if (!conjuntoId || !token) return;
      try {
        await fetchEventSource(`${this.apiUrl}/eventos`, {
          signal: senal,
          // La tablet de portería suele quedar en segundo plano: el flujo sigue abierto.
          openWhenHidden: true,
          headers: { Authorization: `Bearer ${token}`, 'X-Conjunto-Id': conjuntoId },
          onopen: async (respuesta) => {
            if (respuesta.status === 401 || respuesta.status === 403) throw new ErrorDefinitivo();
            if (!respuesta.ok) throw new Error(`SSE ${respuesta.status}`);
            espera = ESPERA_INICIAL_MS;
            // El servidor registra la suscripción antes de responder: con los encabezados ya
            // no se pierde ningún aviso, así que recargar aquí no deja huecos.
            if (!primera) emitir({ tipo: RESINCRONIZAR, datos: {} });
            primera = false;
          },
          onmessage: (mensaje) => {
            if (!mensaje.event || !mensaje.data) return;
            try {
              const cuerpo = JSON.parse(mensaje.data) as { datos?: Record<string, string> };
              emitir({ tipo: mensaje.event, datos: cuerpo.datos ?? {} });
            } catch {
              // Un mensaje mal formado no interrumpe el flujo.
            }
          },
          // Sin reintentos internos: el ciclo reconecta con un token nuevo.
          onclose: () => {
            throw new Error('Flujo cerrado por el servidor');
          },
          onerror: (error: unknown) => {
            throw error;
          },
        });
      } catch (error) {
        if (error instanceof ErrorDefinitivo || senal.aborted) return;
      }
      if (senal.aborted) return;
      await new Promise((resolver) => setTimeout(resolver, espera));
      espera = Math.min(espera * 2, ESPERA_MAXIMA_MS);
    }
  }
}

/** Ejecuta `recargar` cuando llega alguno de los eventos, mientras viva el componente. */
export function recargarCon(eventos: EventosService, destruir: DestroyRef, recargar: () => void, ...tipos: string[]): void {
  const suscripcion = eventos.escuchar(...tipos).subscribe(() => recargar());
  destruir.onDestroy(() => suscripcion.unsubscribe());
}

