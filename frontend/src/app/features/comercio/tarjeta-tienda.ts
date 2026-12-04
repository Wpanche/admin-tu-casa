import { Component, computed, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import type { TiendaCercana } from '../../core/api/tipos';
import { distancia, enlacesDeContacto, NOMBRE_TIPO_DOCUMENTO } from './etiquetas-comercio';

/**
 * Una tienda cercana: qué ofrece, a qué distancia y cómo contactarla directamente. Quien
 * contacta no queda registrado; solo se suma un clic a la pauta de la tienda.
 */
@Component({
  selector: 'tc-tarjeta-tienda',
  imports: [MatButtonModule, MatIconModule],
  template: `
    <article class="tc-tienda" [attr.aria-labelledby]="'tienda-' + tienda().id">
      <header class="flex flex-wrap items-baseline gap-x-3">
        <h3 [id]="'tienda-' + tienda().id" class="tc-titulo-seccion m-0 flex-1">
          {{ tienda().nombreComercial }}
        </h3>
        <span class="tc-secundario">{{ distancia(tienda().distanciaKm) }}</span>
      </header>
      <p class="tc-secundario m-0">{{ tienda().categoriaNombre }} · {{ tienda().direccion }}</p>
      @if (!compacta()) {
        <p class="m-0">{{ tienda().descripcion }}</p>
        @if (tienda().horario) {
          <p class="tc-secundario m-0">Horario: {{ tienda().horario }}</p>
        }
        <p class="tc-secundario m-0">
          {{ tienda().razonSocial }} · {{ tipos[tienda().tipoDocumento] }} {{ tienda().documento }}
        </p>
      }
      <div class="flex flex-wrap items-center gap-2">
        @for (e of enlaces(); track e.tipo) {
          <a
            mat-stroked-button
            [href]="e.url"
            target="_blank"
            rel="noopener noreferrer"
            (click)="contacto.emit(tienda())"
          >
            <mat-icon aria-hidden="true">{{ e.icono }}</mat-icon> {{ e.texto }}
          </a>
        }
        @if (!compacta()) {
          <button mat-button type="button" class="ms-auto" (click)="reportar.emit(tienda())">
            <mat-icon aria-hidden="true">flag</mat-icon> Reportar
          </button>
        }
      </div>
    </article>
  `,
  styles: `
    .tc-tienda {
      display: flex;
      flex-direction: column;
      gap: 0.375rem;
      height: 100%;
      box-sizing: border-box;
      padding: 0.875rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-surface-container-lowest);
    }
  `,
})
export class TarjetaTienda {
  readonly tienda = input.required<TiendaCercana>();
  /** En la tarjeta del inicio: solo nombre, categoría, distancia y contacto. */
  readonly compacta = input(false);
  readonly contacto = output<TiendaCercana>();
  readonly reportar = output<TiendaCercana>();

  protected readonly tipos = NOMBRE_TIPO_DOCUMENTO;
  protected readonly distancia = distancia;
  protected readonly enlaces = computed(() => enlacesDeContacto(this.tienda().contacto));
}
