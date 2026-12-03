import { Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { REGLAS_CONTRASENA } from './contrasena';

/** Muestra en vivo qué reglas de la política de contraseñas se cumplen. */
@Component({
  selector: 'tc-reglas-contrasena',
  imports: [MatIconModule],
  template: `
    <p class="sr-only" role="status">{{ resumen() }}</p>
    <ul class="m-0 list-none p-0 text-sm">
      @for (regla of estado(); track regla.clave) {
        <li class="flex items-center gap-1" [class.text-[var(--mat-sys-primary)]]="regla.ok">
          <mat-icon class="!text-base" aria-hidden="true">{{ regla.ok ? 'check_circle' : 'radio_button_unchecked' }}</mat-icon>
          <span class="sr-only">{{ regla.ok ? 'Cumple:' : 'Falta:' }}</span>
          {{ regla.texto }}
        </li>
      }
    </ul>
  `,
})
export class ReglasContrasena {
  readonly valor = input('');
  protected readonly estado = computed(() =>
    REGLAS_CONTRASENA.map((r) => ({ clave: r.clave, texto: r.texto, ok: r.cumple(this.valor()) })),
  );
  /** Resumen anunciado al escribir: cuántos requisitos faltan, no la lista completa. */
  protected readonly resumen = computed(() => {
    if (this.valor() === '') return '';
    const faltan = this.estado().filter((r) => !r.ok).length;
    if (faltan === 0) return 'La contraseña cumple todos los requisitos.';
    return faltan === 1 ? 'Falta 1 requisito.' : `Faltan ${faltan} requisitos.`;
  });
}
