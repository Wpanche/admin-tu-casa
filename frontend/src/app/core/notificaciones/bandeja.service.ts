import { computed, DestroyRef, effect, inject, Injectable, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router } from '@angular/router';
import { SwPush } from '@angular/service-worker';
import { debounceTime, EMPTY, filter, merge } from 'rxjs';
import { NotificacionesApi } from '../api/notificaciones-api';
import type { Notificacion, Pendiente } from '../api/tipos';
import { SesionService } from '../sesion/sesion.service';
import { EventosService } from '../tiempo-real/eventos.service';

/** Tipo del evento en tiempo real que avisa de una notificación nueva. */
export const EVENTO_NOTIFICACION = 'NOTIFICACION';

/** `/admin/cartera?pestana=pagos` → `/admin/cartera`. */
export function rutaSinConsulta(ruta: string): string {
  return ruta.split('?')[0];
}

/** `/admin/cartera?pestana=pagos` → `{ pestana: 'pagos' }`. */
export function consultaDeRuta(ruta: string): Record<string, string> {
  const [, consulta = ''] = ruta.split('?');
  return Object.fromEntries(new URLSearchParams(consulta));
}

/** Respaldo por si se pierde el evento en tiempo real (red móvil, pestaña en segundo plano). */
const INTERVALO_MS = 120_000;

/**
 * Estado de la campana y de los contadores del menú: notificaciones de la persona y trámites
 * del conjunto que esperan una acción suya. Se actualiza al cambiar de conjunto, con el evento
 * `NOTIFICACION` del servidor, cuando llega un push, al navegar (tras atender un trámite) y,
 * como respaldo, cada dos minutos con la pestaña visible.
 */
@Injectable({ providedIn: 'root' })
export class BandejaService {
  private readonly api = inject(NotificacionesApi);
  private readonly sesion = inject(SesionService);
  private readonly eventos = inject(EventosService);
  private readonly router = inject(Router);
  private readonly push = inject(SwPush);

  readonly notificaciones = signal<readonly Notificacion[]>([]);
  readonly sinLeer = signal(0);
  readonly pendientes = signal<readonly Pendiente[]>([]);
  /**
   * Cantidad de trámites por ruta del menú (`/pqrs` → 3). Varios grupos pueden llevar a la misma
   * pantalla con distinta pestaña (`/admin/cartera?pestana=pagos`): se suman.
   */
  readonly pendientesPorRuta = computed(() => {
    const porRuta = new Map<string, number>();
    for (const p of this.pendientes()) {
      const ruta = rutaSinConsulta(p.ruta);
      porRuta.set(ruta, (porRuta.get(ruta) ?? 0) + p.cantidad);
    }
    return porRuta;
  });
  readonly totalPendientes = computed(() =>
    this.pendientes().reduce((total, p) => total + p.cantidad, 0),
  );

  private iniciado = false;
  private consulta = 0;

  /**
   * Lo llama el layout en su constructor (contexto de inyección); las actualizaciones viven
   * mientras viva el layout.
   */
  iniciar(destroyRef: DestroyRef): void {
    if (this.iniciado) return;
    this.iniciado = true;
    destroyRef.onDestroy(() => (this.iniciado = false));

    effect(() => {
      this.sesion.conjuntoActivoId();
      untracked(() => void this.refrescar());
    });

    const navegacion$ = this.router.events.pipe(filter((e) => e instanceof NavigationEnd));
    const push$ = this.push.isEnabled ? this.push.messages : EMPTY;
    merge(this.eventos.escuchar(EVENTO_NOTIFICACION), push$, navegacion$)
      .pipe(debounceTime(400), takeUntilDestroyed(destroyRef))
      .subscribe(() => void this.refrescar());

    const intervalo = setInterval(() => {
      if (document.visibilityState === 'visible') void this.refrescar();
    }, INTERVALO_MS);
    destroyRef.onDestroy(() => clearInterval(intervalo));
  }

  async refrescar(): Promise<void> {
    const consulta = ++this.consulta;
    const conConjunto = !!this.sesion.conjuntoActivoId();
    try {
      const [bandeja, pendientes] = await Promise.all([
        this.api.bandeja(),
        conConjunto ? this.api.pendientes() : Promise.resolve([]),
      ]);
      // Si cambió el conjunto mientras tanto, gana la consulta más reciente.
      if (consulta !== this.consulta) return;
      this.notificaciones.set(bandeja.notificaciones);
      this.sinLeer.set(bandeja.sinLeer);
      this.pendientes.set(pendientes);
    } catch {
      // La campana no debe interrumpir el trabajo: se reintenta en la próxima actualización.
    }
  }

  async marcarLeida(n: Notificacion): Promise<void> {
    if (n.leida) return;
    this.notificaciones.update((lista) =>
      lista.map((x) => (x.id === n.id ? { ...x, leida: true } : x)),
    );
    this.sinLeer.update((v) => Math.max(0, v - 1));
    try {
      await this.api.marcarLeida(n.id);
    } catch {
      void this.refrescar();
    }
  }

  async marcarTodas(): Promise<void> {
    this.notificaciones.update((lista) => lista.map((x) => ({ ...x, leida: true })));
    this.sinLeer.set(0);
    try {
      await this.api.marcarTodas();
    } catch {
      void this.refrescar();
    }
  }
}
