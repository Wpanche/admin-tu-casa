import { Component, computed, input } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import type { FiltroTabla } from './filtro-tabla';

/**
 * Barra sobre una tabla: búsqueda en todas las columnas, cuántas filas se ven y los filtros
 * activos (cada uno se quita con un clic). El contenido proyectado va a la derecha
 * (casillas o botones propios de la pantalla).
 *
 * `<tc-barra-tabla [tabla]="tabla" etiqueta="Buscar unidad" />`
 */
@Component({
  selector: 'tc-barra-tabla',
  imports: [FormsModule, MatButtonModule, MatFormFieldModule, MatIconModule, MatInputModule],
  template: `
    <div class="tc-filtros tc-barra-tabla-fila">
      <mat-form-field appearance="outline" class="tc-barra-tabla-busqueda">
        <mat-icon matPrefix aria-hidden="true">search</mat-icon>
        <mat-label>{{ etiqueta() }}</mat-label>
        <input matInput type="search" autocomplete="off" [ngModel]="tabla().busqueda()" (ngModelChange)="tabla().busqueda.set($event)" />
        @if (tabla().busqueda()) {
          <button matSuffix mat-icon-button type="button" aria-label="Borrar la búsqueda" (click)="tabla().busqueda.set('')">
            <mat-icon>close</mat-icon>
          </button>
        }
      </mat-form-field>
      <span class="tc-secundario text-sm" role="status">{{ conteo() }}</span>
      <span class="grow"></span>
      <ng-content />
    </div>
    @if (tabla().activos().length > 0 || hayBusqueda()) {
      <div class="tc-barra-tabla-activos" aria-label="Filtros activos" role="group">
        @for (f of tabla().activos(); track f.clave) {
          <button type="button" class="tc-barra-tabla-chip" (click)="tabla().quitarFiltro(f.clave)" [attr.aria-label]="'Quitar filtro ' + f.descripcion">
            {{ f.descripcion }} <mat-icon aria-hidden="true">close</mat-icon>
          </button>
        }
        <button mat-button type="button" (click)="tabla().limpiar()">Limpiar filtros</button>
      </div>
    }
    @if (tabla().total() > 0 && tabla().filas().length === 0) {
      <p class="tc-aviso my-2">Ninguna fila coincide con la búsqueda o los filtros.</p>
    }
  `,
  styles: `
    :host {
      display: block;
      margin-block: 0.5rem;
    }
    .tc-barra-tabla-busqueda {
      width: min(22rem, 100%);
    }
    .tc-barra-tabla-activos {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.375rem;
      margin-top: 0.375rem;
    }
    .tc-barra-tabla-chip {
      display: inline-flex;
      align-items: center;
      gap: 0.25rem;
      padding: 0.125rem 0.375rem 0.125rem 0.625rem;
      border: 0;
      border-radius: 999px;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
      font: var(--mat-sys-label-large);
      cursor: pointer;
    }
    .tc-barra-tabla-chip mat-icon {
      font-size: 1rem;
      width: 1rem;
      height: 1rem;
    }
    .tc-barra-tabla-chip:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
  `,
})
export class BarraTabla<T> {
  readonly tabla = input.required<FiltroTabla<T>>();
  readonly etiqueta = input('Buscar');

  protected readonly hayBusqueda = computed(() => this.tabla().busqueda().trim() !== '');
  protected readonly conteo = computed(() => {
    const total = this.tabla().total();
    const visibles = this.tabla().filas().length;
    const filas = total === 1 ? 'fila' : 'filas';
    return this.tabla().filtrando() ? `${visibles} de ${total} ${filas}` : `${total} ${filas}`;
  });
}
