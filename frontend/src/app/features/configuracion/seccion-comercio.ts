import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { ComercioApi } from '../../core/api/comercio-api';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { Configuracion, Solicitud, TiendaEnConjunto } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { Vacio } from '../../shared/vacio';
import { distancia } from '../comercio/etiquetas-comercio';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';

const BLOQUEADAS = 'comercio.tiendas_bloqueadas';

const CAMPOS: readonly CampoEscalar[] = [
  { campo: 'emprendimientos_habilitados', tipo: 'booleano' },
  { campo: 'reportes_para_pausar', tipo: 'entero', min: 1, max: 20 },
  { campo: 'tiendas_habilitadas', tipo: 'booleano' },
];

/** Lista de identificadores ordenada y sin repetidos, como la guarda la API. */
export function listaBloqueadas(ids: Iterable<string>): string[] {
  return [...new Set(ids)].sort();
}

/**
 * Comercio vecinal: si se muestran los emprendimientos de los vecinos, cuántos reportes los
 * pausan, si se muestra la publicidad de tiendas cercanas y cuáles no quiere ver el conjunto.
 * Todo pasa por el consejo.
 */
@Component({
  selector: 'tc-seccion-comercio',
  imports: [MatButtonModule, MatCheckboxModule, SeccionEscalares, Vacio],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        Los emprendimientos empiezan apagados: el reglamento de propiedad horizontal puede limitar
        el comercio en las viviendas. Las tiendas cercanas pagan a tuCasa por aparecer; el conjunto
        puede bloquear las que no quiera mostrar.
      </p>
      <tc-seccion-escalares
        seccion="COMERCIO"
        prefijo="comercio."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
      <h3 class="mt-4 text-base">Tiendas cercanas bloqueadas</h3>
      @if (pendiente()) {
        <p class="tc-aviso m-0">Hay un cambio de bloqueos esperando la aprobación del consejo.</p>
      }
      @if (tiendas().length === 0) {
        <tc-vacio icono="storefront">No hay tiendas verificadas cerca del conjunto.</tc-vacio>
      } @else {
        <ul class="m-0 flex list-none flex-col gap-1 p-0">
          @for (t of tiendas(); track t.id) {
            <li>
              <mat-checkbox
                [checked]="marcadas().has(t.id)"
                [disabled]="bloqueado()"
                (change)="marcar(t.id, $event.checked)"
                >{{ t.nombreComercial }}
                <span class="tc-secundario"
                  >· {{ t.categoriaNombre }} · {{ distancia(t.distanciaKm) }}</span
                >
              </mat-checkbox>
            </li>
          }
        </ul>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura() && tiendas().length > 0) {
        <div>
          <button
            mat-flat-button
            type="button"
            [disabled]="ocupado() || bloqueado()"
            (click)="proponer()"
          >
            {{ enOperacion() ? 'Enviar bloqueos al consejo' : 'Guardar bloqueos' }}
          </button>
        </div>
      }
    </div>
  `,
})
export class SeccionComercio {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly comercio = inject(ComercioApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly campos = CAMPOS;
  protected readonly distancia = distancia;
  protected readonly tiendas = signal<TiendaEnConjunto[]>([]);
  protected readonly marcadas = signal<ReadonlySet<string>>(new Set());
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametro = computed(() =>
    this.configuracion()
      .secciones.find((s) => s.seccion === 'COMERCIO')
      ?.parametros.find((p) => p.parametro === BLOQUEADAS),
  );
  private readonly vigentes = computed(() => {
    const valor = this.parametro()?.valor;
    return Array.isArray(valor) ? listaBloqueadas(valor.map(String)) : [];
  });
  protected readonly pendiente = computed(() => this.parametro()?.pendiente === true);
  protected readonly bloqueado = computed(
    () =>
      this.soloLectura() || this.pendiente() || this.configuracion().solicitudOperacion !== null,
  );

  constructor() {
    effect(() => this.marcadas.set(new Set(this.vigentes())));
    void this.cargarTiendas();
  }

  private async cargarTiendas(): Promise<void> {
    try {
      this.tiendas.set(await this.comercio.tiendasDelConjunto());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected marcar(id: string, marcada: boolean): void {
    const nuevas = new Set(this.marcadas());
    if (marcada) nuevas.add(id);
    else nuevas.delete(id);
    this.marcadas.set(nuevas);
  }

  protected async proponer(): Promise<void> {
    const valor = listaBloqueadas(this.marcadas());
    if (JSON.stringify(valor) === JSON.stringify(this.vigentes())) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      descripcion: 'Explica por qué el conjunto bloquea o desbloquea estas tiendas.',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, [{ parametro: BLOQUEADAS, valor }]));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
