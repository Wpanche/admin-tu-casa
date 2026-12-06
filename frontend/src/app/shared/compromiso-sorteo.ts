import { Component, input } from '@angular/core';

/** Estado del compromiso previo de un sorteo, común a los de parqueaderos y auditores. */
export type EstadoCompromiso = 'PUBLICADO' | 'EJECUTADO' | 'ANULADO';

export const NOMBRE_ESTADO_COMPROMISO: Record<EstadoCompromiso, string> = {
  PUBLICADO: 'Publicado, pendiente de sortear',
  EJECUTADO: 'Sorteado',
  ANULADO: 'Anulado',
};

/**
 * Compromiso previo (hash) de un sorteo. Antes del sorteo muestra el hash publicado; después,
 * la semilla revelada y si SHA-256(semilla + salto de línea + lista canónica) coincide con él.
 */
@Component({
  selector: 'tc-compromiso-sorteo',
  template: `
    <dl class="m-0 grid grid-cols-1 gap-x-3 gap-y-1 sm:grid-cols-[auto_1fr]">
      <dt class="font-medium">Compromiso (SHA-256)</dt>
      <dd class="m-0 break-all">
        <code>{{ hash() }}</code>
      </dd>
      @if (semilla(); as s) {
        <dt class="font-medium">Semilla revelada</dt>
        <dd class="m-0 break-all">
          <code>{{ s }}</code>
        </dd>
      }
    </dl>
    @if (estado() === 'PUBLICADO') {
      <p class="m-0 text-sm">
        La semilla es secreta hasta el sorteo. Guarda este hash: al sortear se revela la semilla y
        cualquiera puede comprobar que coincide, sin que la lista ni la semilla hayan cambiado.
      </p>
    } @else if (hashCoincide() === true) {
      <p class="m-0">
        <span class="tc-pastilla tc-ok">Verificado: la semilla revelada y la lista coinciden con el hash publicado</span>
      </p>
    } @else if (hashCoincide() === false) {
      <p class="m-0">
        <span class="tc-pastilla tc-mal">Alerta: la semilla o la lista no coinciden con el hash publicado</span>
      </p>
    }
    <details class="text-sm">
      <summary class="cursor-pointer">Cómo verificarlo</summary>
      <p class="my-1">
        Calcula el SHA-256 (UTF-8, hexadecimal) de la semilla, un salto de línea y esta lista
        canónica, sin salto final. Debe dar el hash publicado.
      </p>
      <pre class="m-0 max-h-48 overflow-auto whitespace-pre-wrap break-all">{{ listaCanonica() }}</pre>
    </details>
  `,
})
export class CompromisoSorteo {
  readonly hash = input.required<string>();
  readonly semilla = input<string | null | undefined>(null);
  readonly listaCanonica = input.required<string>();
  readonly estado = input.required<EstadoCompromiso>();
  readonly hashCoincide = input<boolean | null | undefined>(null);
}
