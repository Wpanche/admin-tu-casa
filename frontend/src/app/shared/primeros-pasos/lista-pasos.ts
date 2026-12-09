import { Component, computed, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import type { Paso } from '../../core/api/tipos';

/** Cómo se presenta un paso: los textos y a dónde lleva su botón. */
export interface TextoPaso {
  titulo: string;
  descripcion: string;
  /** Texto del botón; sin él, el paso no tiene acción en esta pantalla. */
  accion?: string;
  /** Pantalla donde se completa. Sin ruta, el botón emite `ir` para que la pantalla decida. */
  ruta?: string[];
  queryParams?: Record<string, string>;
}

/**
 * Lista de primeros pasos con su estado. Los textos los pone cada pantalla; el estado viene del
 * servidor, calculado con los datos reales. `quienPuede` indica qué responsable actúa aquí: los
 * pasos de otro responsable se muestran sin botón y con quién los completa.
 */
@Component({
  selector: 'tc-lista-pasos',
  imports: [MatButtonModule, MatIconModule, RouterLink],
  template: `
    <p class="tc-secundario mb-3 mt-0" aria-live="polite">
      {{ hechos() }} de {{ obligatorios() }} pasos obligatorios completos
    </p>
    <ol class="tc-pasos">
      @for (paso of pasos(); track paso.clave; let i = $index) {
        @let texto = textos()[paso.clave];
        @if (!(resumirHechos() && paso.estado === 'HECHO')) {
          <li class="tc-paso" [class.tc-paso-hecho]="paso.estado === 'HECHO'">
            <mat-icon class="tc-paso-icono" [class]="'tc-paso-' + paso.estado" aria-hidden="true">{{
              icono(paso)
            }}</mat-icon>
            <div class="tc-paso-cuerpo">
              <h3 class="tc-paso-titulo">
                <span class="sr-only">Paso {{ i + 1 }}: </span>{{ texto?.titulo ?? paso.clave }}
                <span class="sr-only">({{ estado(paso) }})</span>
              </h3>
              <p class="tc-secundario m-0">{{ texto?.descripcion }}</p>
              <p class="m-0 mt-1 flex flex-wrap items-center gap-2">
                <span
                  class="tc-pastilla"
                  aria-hidden="true"
                  [class.tc-ok]="paso.estado === 'HECHO'"
                  >{{ estado(paso) }}</span
                >
                @if (!paso.obligatorio) {
                  <span class="tc-pastilla">Opcional</span>
                }
                @if (paso.responsable !== quienPuede()) {
                  <span class="tc-secundario">{{
                    paso.responsable === 'TUCASA'
                      ? 'Lo completa tuCasa'
                      : 'Lo completa la administración del conjunto'
                  }}</span>
                }
              </p>
            </div>
            @if (paso.estado !== 'HECHO' && paso.responsable === quienPuede() && texto?.accion) {
              @if (texto?.ruta; as ruta) {
                <a
                  mat-stroked-button
                  class="tc-paso-accion"
                  [routerLink]="ruta"
                  [queryParams]="texto?.queryParams"
                  >{{ texto?.accion }}</a
                >
              } @else {
                <button
                  mat-stroked-button
                  type="button"
                  class="tc-paso-accion"
                  (click)="ir.emit(paso.clave)"
                >
                  {{ texto?.accion }}
                </button>
              }
            }
          </li>
        }
      }
    </ol>
    @if (resumirHechos() && completos().length > 0) {
      <p class="tc-pasos-hechos">
        <mat-icon class="tc-paso-HECHO" aria-hidden="true">check_circle</mat-icon>
        <span><strong>Completos:</strong> {{ completos().join(' · ') }}</span>
      </p>
    }
  `,
  styles: `
    .tc-pasos {
      list-style: none;
      margin: 0;
      padding: 0;
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
    }
    .tc-paso {
      display: grid;
      grid-template-columns: auto 1fr auto;
      align-items: start;
      gap: 0.75rem;
      padding: 0.75rem 1rem;
      border-radius: var(--tc-radio-s);
      border: 1px solid var(--mat-sys-outline-variant);
      background: var(--mat-sys-surface-container-lowest);
    }
    .tc-paso-titulo {
      font: var(--mat-sys-title-small);
      margin: 0;
    }
    .tc-paso-icono {
      margin-top: 0.125rem;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-paso-HECHO {
      color: var(--mat-sys-primary);
    }
    .tc-paso-EN_CURSO {
      color: var(--mat-sys-tertiary);
    }
    .tc-paso-accion {
      align-self: center;
    }
    .tc-pasos-hechos {
      display: flex;
      align-items: flex-start;
      gap: 0.5rem;
      margin: 0.75rem 0 0;
      font: var(--mat-sys-body-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    @media (max-width: 599px) {
      .tc-paso {
        grid-template-columns: auto 1fr;
      }
      .tc-paso-accion {
        grid-column: 2;
        justify-self: start;
      }
    }
  `,
})
export class ListaPasos {
  readonly pasos = input.required<Paso[]>();
  readonly textos = input.required<Record<string, TextoPaso>>();
  readonly quienPuede = input.required<Paso['responsable']>();
  /** Muestra los pasos hechos en una sola línea, para dejar a la vista los que faltan. */
  readonly resumirHechos = input(false);
  readonly ir = output<string>();

  protected readonly obligatorios = computed(
    () => this.pasos().filter((p) => p.obligatorio).length,
  );
  protected readonly hechos = computed(
    () => this.pasos().filter((p) => p.obligatorio && p.estado === 'HECHO').length,
  );

  protected readonly completos = computed(() =>
    this.pasos()
      .filter((p) => p.estado === 'HECHO')
      .map((p) => this.textos()[p.clave]?.titulo ?? p.clave),
  );

  protected icono(paso: Paso): string {
    if (paso.estado === 'HECHO') return 'check_circle';
    return paso.estado === 'EN_CURSO' ? 'pending' : 'radio_button_unchecked';
  }

  protected estado(paso: Paso): string {
    const avance =
      paso.total !== null && paso.hechos !== null ? ` (${paso.hechos} de ${paso.total})` : '';
    if (paso.estado === 'HECHO') return 'Hecho';
    return paso.estado === 'EN_CURSO' ? `En curso${avance}` : 'Pendiente';
  }
}
