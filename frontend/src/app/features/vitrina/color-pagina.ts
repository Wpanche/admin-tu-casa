import { ChangeDetectionStrategy, Component, computed, forwardRef, signal } from '@angular/core';
import { ControlValueAccessor, NG_VALUE_ACCESSOR } from '@angular/forms';
import { MatIconModule } from '@angular/material/icon';

/** Colores sugeridos: «» deja el verde de tuCasa. */
export const COLORES_PAGINA: readonly { readonly valor: string; readonly nombre: string }[] = [
  { valor: '', nombre: 'Verde tuCasa' },
  { valor: '#1565c0', nombre: 'Azul' },
  { valor: '#00838f', nombre: 'Turquesa' },
  { valor: '#6a1b9a', nombre: 'Morado' },
  { valor: '#ad1457', nombre: 'Fucsia' },
  { valor: '#c62828', nombre: 'Rojo' },
  { valor: '#d84315', nombre: 'Terracota' },
  { valor: '#6d4c41', nombre: 'Café' },
  { valor: '#455a64', nombre: 'Gris pizarra' },
];

/**
 * Color principal de la página pública: muestras listas, un color libre y una vista previa con
 * los mismos tonos que verá el público (clase global `tc-tema-conjunto`).
 */
@Component({
  selector: 'tc-color-pagina',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIconModule],
  providers: [
    { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => ColorPagina), multi: true },
  ],
  template: `
    <fieldset class="tc-color-pagina" [disabled]="deshabilitado()">
      <legend>Color de la página</legend>
      <div
        class="flex flex-wrap items-center gap-2"
        role="radiogroup"
        aria-label="Color de la página"
      >
        @for (c of colores; track c.valor) {
          <button
            type="button"
            role="radio"
            class="tc-muestra"
            [style.--tc-muestra]="c.valor || 'var(--tc-verde-tucasa)'"
            [attr.aria-checked]="valor() === c.valor"
            [attr.aria-label]="c.nombre"
            [title]="c.nombre"
            (click)="elegir(c.valor)"
          >
            @if (valor() === c.valor) {
              <mat-icon aria-hidden="true">check</mat-icon>
            }
          </button>
        }
        <label class="tc-muestra tc-libre" [class.tc-elegida]="propio()" title="Otro color">
          <input
            type="color"
            aria-label="Otro color"
            [value]="valor() || '#2e7d32'"
            (input)="elegir($any($event.target).value)"
          />
          <mat-icon aria-hidden="true">{{ propio() ? 'check' : 'palette' }}</mat-icon>
        </label>
      </div>
      <div
        class="tc-vista-previa"
        [class.tc-tema-conjunto]="!!valor()"
        [style.--tc-semilla]="valor() || null"
        aria-hidden="true"
      >
        <span class="tc-vp-titulo">Vista previa</span>
        <span class="tc-vp-icono"><mat-icon>pool</mat-icon></span>
        <span class="tc-vp-boton">Ver disponibilidad</span>
        <span class="tc-vp-enlace">Ver en el mapa</span>
      </div>
    </fieldset>
  `,
  styles: `
    .tc-color-pagina {
      display: grid;
      gap: 0.75rem;
      margin: 0.5rem 0;
      padding: 0.75rem 1rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      legend {
        padding-inline: 0.25rem;
        font: var(--mat-sys-title-small);
      }
    }
    .tc-muestra {
      --tc-verde-tucasa: #2e7d32;
      position: relative;
      display: grid;
      place-items: center;
      width: 2.5rem;
      height: 2.5rem;
      padding: 0;
      border: 2px solid var(--mat-sys-surface);
      border-radius: 50%;
      outline: 1px solid var(--mat-sys-outline-variant);
      background: var(--tc-muestra);
      color: #fff;
      cursor: pointer;
      &[aria-checked='true'],
      &.tc-elegida {
        outline: 2px solid var(--mat-sys-on-surface);
      }
      &:focus-visible,
      &:has(:focus-visible) {
        outline: 3px solid var(--mat-sys-primary);
        outline-offset: 2px;
      }
      &:disabled {
        cursor: default;
        opacity: 0.6;
      }
    }
    .tc-libre {
      background: conic-gradient(#e53935, #fdd835, #43a047, #1e88e5, #8e24aa, #e53935);
      input {
        position: absolute;
        inset: 0;
        opacity: 0;
        cursor: pointer;
      }
      mat-icon {
        pointer-events: none;
        filter: drop-shadow(0 0 2px #000a);
      }
    }
    .tc-vista-previa {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem 1rem;
      padding: 1rem;
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-surface-container-low);
      color: var(--mat-sys-on-surface);
    }
    .tc-vp-titulo {
      flex-basis: 100%;
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-vp-icono {
      display: grid;
      place-items: center;
      width: 2.5rem;
      height: 2.5rem;
      border-radius: 50%;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-vp-boton {
      padding: 0.5rem 1rem;
      border-radius: var(--mat-sys-corner-full);
      background: var(--mat-sys-primary);
      color: var(--mat-sys-on-primary);
      font: var(--mat-sys-label-large);
    }
    .tc-vp-enlace {
      color: var(--mat-sys-primary);
      font: var(--mat-sys-label-large);
    }
  `,
})
export class ColorPagina implements ControlValueAccessor {
  protected readonly colores = COLORES_PAGINA;
  protected readonly valor = signal('');
  protected readonly deshabilitado = signal(false);
  /** Un color que no está entre las muestras. */
  protected readonly propio = computed(
    () => !!this.valor() && !COLORES_PAGINA.some((c) => c.valor === this.valor()),
  );

  private alCambiar: (valor: string) => void = () => undefined;
  private alTocar: () => void = () => undefined;

  protected elegir(valor: string): void {
    this.valor.set(valor.toLowerCase());
    this.alCambiar(this.valor());
    this.alTocar();
  }

  writeValue(valor: string | null): void {
    this.valor.set((valor ?? '').toLowerCase());
  }

  registerOnChange(fn: (valor: string) => void): void {
    this.alCambiar = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.alTocar = fn;
  }

  setDisabledState(deshabilitado: boolean): void {
    this.deshabilitado.set(deshabilitado);
  }
}
