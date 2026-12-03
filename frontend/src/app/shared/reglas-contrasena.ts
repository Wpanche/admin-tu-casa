import { Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { REGLAS_CONTRASENA } from './contrasena';

/** Muestra en vivo qué reglas de la política de contraseñas se cumplen. */
@Component({
  selector: 'tc-reglas-contrasena',
  imports: [MatIconModule],
  template: `
    <ul class="m-0 list-none p-0 text-sm" aria-live="polite">
      @for (regla of estado(); track regla.clave) {
        <li class="flex items-center gap-1" [class.text-green-700]="regla.ok">
          <mat-icon class="!text-base" aria-hidden="true">{{ regla.ok ? 'check_circle' : 'radio_button_unchecked' }}</mat-icon>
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
}
