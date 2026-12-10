import { Component, computed, input, linkedSignal, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule, MatMenuTrigger } from '@angular/material/menu';
import { MatTooltipModule } from '@angular/material/tooltip';
import { normalizar, type FiltroTabla } from './filtro-tabla';

/** Desde cuántas opciones el menú de una columna ofrece un buscador entre ellas. */
const OPCIONES_CON_BUSCADOR = 8;

/**
 * Encabezado de una columna con orden (clic en el título) y filtro (menú), sobre un
 * `FiltroTabla`. Funciona en tablas HTML y en `mat-table`:
 *
 * ```html
 * <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
 * <th mat-header-cell *matHeaderCellDef tcColumna="tipo" [tabla]="tabla">Tipo</th>
 * ```
 */
@Component({
  // Atributo del <th> (como mat-sort-header): así aria-sort queda en el encabezado de la columna.
  // eslint-disable-next-line @angular-eslint/component-selector
  selector: 'th[tcColumna]',
  imports: [FormsModule, MatButtonModule, MatCheckboxModule, MatIconModule, MatMenuModule, MatTooltipModule],
  host: {
    '[attr.aria-sort]': 'ariaSort()',
    class: 'tc-columna',
  },
  template: `
    <span class="tc-columna-contenido">
      <button type="button" class="tc-columna-titulo" (click)="tabla().alternarOrden(clave())">
        <span class="sr-only">Ordenar por </span><ng-content />
        <mat-icon class="tc-columna-orden" [class.tc-columna-orden-activa]="direccion()" aria-hidden="true">
          {{ direccion() === 'desc' ? 'arrow_downward' : 'arrow_upward' }}
        </mat-icon>
      </button>
      @if (modo() !== 'ninguno') {
        <button
          mat-icon-button
          type="button"
          class="tc-columna-filtro"
          [class.tc-columna-filtro-activo]="activo()"
          [matMenuTriggerFor]="menu"
          (menuOpened)="abrir()"
          [attr.aria-label]="'Filtrar ' + titulo() + (activo() ? ' (filtro activo)' : '')"
          [matTooltip]="activo() ? 'Filtro activo' : 'Filtrar'"
        >
          <mat-icon>{{ activo() ? 'filter_alt' : 'filter_list' }}</mat-icon>
        </button>
      }
    </span>

    <mat-menu #menu="matMenu" class="tc-menu-filtro" xPosition="before">
      <!-- Los campos dentro del menú no lo cierran ni pierden las teclas por la búsqueda del menú. -->
      <div class="tc-menu-filtro-cuerpo" (click)="$event.stopPropagation()" (keydown)="teclado($event)" role="group" [attr.aria-label]="'Filtro de ' + titulo()">
        @if (modo() === 'texto') {
          <label class="tc-menu-filtro-etiqueta" [for]="idCampo">{{ titulo() }} contiene</label>
          <input
            class="tc-celda w-full"
            [id]="idCampo"
            autocomplete="off"
            [ngModel]="texto()"
            (ngModelChange)="texto.set($event)"
            (keydown.enter)="$event.preventDefault(); aplicarTexto()"
          />
        } @else {
          @if (opciones().length > opcionesConBuscador) {
            <input
              class="tc-celda w-full mb-1"
              autocomplete="off"
              [attr.aria-label]="'Buscar entre los valores de ' + titulo()"
              placeholder="Buscar…"
              [ngModel]="buscarOpcion()"
              (ngModelChange)="buscarOpcion.set($event)"
            />
          }
          <mat-checkbox [checked]="todas()" [indeterminate]="algunas()" (change)="marcarTodas($event.checked)">
            (Todas)
          </mat-checkbox>
          <div class="tc-menu-filtro-lista">
            @for (o of opcionesVisibles(); track o.valor) {
              <mat-checkbox [checked]="seleccion().has(o.valor)" (change)="marcar(o.valor, $event.checked)">
                {{ o.valor }} <span class="tc-secundario">({{ o.cantidad }})</span>
              </mat-checkbox>
            } @empty {
              <p class="tc-secundario m-2">Sin valores.</p>
            }
          </div>
        }
        <div class="flex justify-end gap-1 mt-2">
          <button mat-button type="button" (click)="quitar()" [disabled]="!activo()">Quitar filtro</button>
          <button mat-flat-button type="button" (click)="aplicar()" [disabled]="modo() === 'opciones' && seleccion().size === 0">Aplicar</button>
        </div>
      </div>
    </mat-menu>
  `,
  styles: `
    .tc-columna-contenido {
      display: inline-flex;
      align-items: center;
      gap: 0.125rem;
    }
    .tc-columna-titulo {
      display: inline-flex;
      align-items: center;
      gap: 0.25rem;
      padding: 0;
      border: 0;
      background: none;
      color: inherit;
      font: inherit;
      text-align: inherit;
      cursor: pointer;
    }
    .tc-columna-titulo:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    .tc-columna-orden {
      font-size: 1rem;
      width: 1rem;
      height: 1rem;
      opacity: 0;
    }
    .tc-columna-titulo:hover .tc-columna-orden,
    .tc-columna-titulo:focus-visible .tc-columna-orden {
      opacity: 0.5;
    }
    .tc-columna-orden.tc-columna-orden-activa {
      opacity: 1;
    }
    .tc-columna-filtro {
      --mat-icon-button-state-layer-size: 2rem;
      padding: 0.25rem;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-columna-filtro mat-icon {
      font-size: 1.125rem;
      width: 1.125rem;
      height: 1.125rem;
    }
    .tc-columna-filtro.tc-columna-filtro-activo {
      color: var(--mat-sys-primary);
    }
    .tc-menu-filtro-cuerpo {
      padding: 0.5rem 0.75rem;
      min-width: 15rem;
    }
    .tc-menu-filtro-etiqueta {
      display: block;
      margin-bottom: 0.25rem;
      font: var(--mat-sys-label-large);
    }
    .tc-menu-filtro-lista {
      display: flex;
      flex-direction: column;
      max-height: 16rem;
      overflow-y: auto;
    }
  `,
})
export class ColumnaTabla<T> {
  private static siguiente = 0;

  readonly clave = input.required<string>({ alias: 'tcColumna' });
  readonly tabla = input.required<FiltroTabla<T>>();
  private readonly disparador = viewChild(MatMenuTrigger);

  protected readonly idCampo = `tc-columna-texto-${ColumnaTabla.siguiente++}`;
  protected readonly opcionesConBuscador = OPCIONES_CON_BUSCADOR;

  protected readonly columna = computed(() => this.tabla().columna(this.clave()));
  protected readonly titulo = computed(() => this.columna()?.titulo ?? this.clave());
  protected readonly modo = computed(() => this.columna()?.filtro ?? 'opciones');
  protected readonly activo = computed(() => this.tabla().filtroDe(this.clave()) !== undefined);
  protected readonly direccion = computed(() => {
    const orden = this.tabla().orden();
    return orden?.clave === this.clave() ? orden.direccion : null;
  });
  protected readonly ariaSort = computed(() => {
    const d = this.direccion();
    return d === 'asc' ? 'ascending' : d === 'desc' ? 'descending' : null;
  });

  /** Borrador del menú: solo se aplica al pulsar «Aplicar» (o Enter en el texto). */
  protected readonly opciones = signal<{ valor: string; cantidad: number }[]>([]);
  protected readonly seleccion = signal<ReadonlySet<string>>(new Set());
  protected readonly texto = signal('');
  protected readonly buscarOpcion = linkedSignal(() => (this.opciones(), ''));

  protected readonly opcionesVisibles = computed(() => {
    const termino = normalizar(this.buscarOpcion());
    return termino ? this.opciones().filter((o) => normalizar(o.valor).includes(termino)) : this.opciones();
  });
  protected readonly todas = computed(
    () => this.opcionesVisibles().length > 0 && this.opcionesVisibles().every((o) => this.seleccion().has(o.valor)),
  );
  protected readonly algunas = computed(
    () => !this.todas() && this.opcionesVisibles().some((o) => this.seleccion().has(o.valor)),
  );

  /** Al abrir, el menú muestra lo que hay aplicado; sin filtro, todo marcado (como Excel). */
  protected abrir(): void {
    const tabla = this.tabla();
    const filtro = tabla.filtroDe(this.clave());
    const opciones = tabla.opciones(this.clave());
    this.opciones.set(opciones);
    this.seleccion.set(filtro?.modo === 'opciones' ? new Set(filtro.valores) : new Set(opciones.map((o) => o.valor)));
    this.texto.set(filtro?.modo === 'texto' ? filtro.texto : '');
  }

  protected marcar(valor: string, marcado: boolean): void {
    this.seleccion.update((actual) => {
      const nueva = new Set(actual);
      if (marcado) nueva.add(valor);
      else nueva.delete(valor);
      return nueva;
    });
  }

  protected marcarTodas(marcado: boolean): void {
    this.seleccion.update((actual) => {
      const nueva = new Set(actual);
      for (const o of this.opcionesVisibles()) {
        if (marcado) nueva.add(o.valor);
        else nueva.delete(o.valor);
      }
      return nueva;
    });
  }

  protected aplicar(): void {
    if (this.modo() === 'texto') {
      this.aplicarTexto();
      return;
    }
    const seleccion = this.seleccion();
    const todas = this.opciones().every((o) => seleccion.has(o.valor));
    // Todo marcado equivale a no filtrar: así los valores nuevos no quedan ocultos.
    if (todas) this.tabla().quitarFiltro(this.clave());
    else if (seleccion.size > 0) this.tabla().filtrarOpciones(this.clave(), seleccion);
    else return;
    this.cerrar();
  }

  protected aplicarTexto(): void {
    this.tabla().filtrarTexto(this.clave(), this.texto());
    this.cerrar();
  }

  protected quitar(): void {
    this.tabla().quitarFiltro(this.clave());
    this.cerrar();
  }

  protected teclado(evento: KeyboardEvent): void {
    if (evento.key !== 'Escape' && evento.key !== 'Tab') evento.stopPropagation();
  }

  private cerrar(): void {
    this.disparador()?.closeMenu();
  }
}
