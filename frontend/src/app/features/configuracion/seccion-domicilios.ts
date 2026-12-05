import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { DomiciliosApi } from '../../core/api/domicilios-api';
import type { AppEnConjunto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { Vacio } from '../../shared/vacio';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';

const ACEPTADAS = 'domicilios.apps_aceptadas';

const CAMPOS: readonly CampoEscalar[] = [{ campo: 'margen_minutos', tipo: 'entero', min: 0, max: 240 }];

/** Lista de identificadores ordenada y sin repetidos, como la guarda la API. */
export function listaApps(ids: Iterable<string>): string[] {
  return [...new Set(ids)].sort();
}

/**
 * Domicilios: qué apps de domicilios acepta el conjunto (solo esas pueden vincular residentes y
 * anunciar pedidos) y cuánto margen tiene un domicilio después de la llegada estimada.
 */
@Component({
  selector: 'tc-seccion-domicilios',
  imports: [MatButtonModule, MatCheckboxModule, SeccionEscalares, Vacio],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        tuCasa no maneja pedidos ni pagos: una app aceptada solo avisa a portería que un pedido va
        en camino y recibe la confirmación de entrada y salida del domiciliario. Nunca recibe la
        unidad ni los datos del residente. «Espero un domicilio» sirve con cualquier app, aceptada o
        no.
      </p>
      <tc-seccion-escalares
        seccion="DOMICILIOS"
        prefijo="domicilios."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
      <h3 class="mt-4 text-base">Apps de domicilios aceptadas</h3>
      @if (pendiente()) {
        <p class="tc-aviso m-0">Hay un cambio de apps esperando la aprobación del consejo.</p>
      }
      @if (apps().length === 0) {
        <tc-vacio icono="delivery_dining">tuCasa aún no tiene apps de domicilios integradas.</tc-vacio>
      } @else {
        <ul class="m-0 flex list-none flex-col gap-1 p-0">
          @for (a of apps(); track a.id) {
            <li>
              <mat-checkbox
                [checked]="marcadas().has(a.id)"
                [disabled]="bloqueado()"
                (change)="marcar(a.id, $event.checked)"
                >{{ a.nombre }}</mat-checkbox
              >
            </li>
          }
        </ul>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura() && apps().length > 0) {
        <div>
          <button
            mat-flat-button
            type="button"
            [disabled]="ocupado() || bloqueado()"
            (click)="proponer()"
          >
            {{ enOperacion() ? 'Enviar apps al consejo' : 'Guardar apps' }}
          </button>
        </div>
      }
    </div>
  `,
})
export class SeccionDomicilios {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly domicilios = inject(DomiciliosApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly campos = CAMPOS;
  protected readonly apps = signal<AppEnConjunto[]>([]);
  protected readonly marcadas = signal<ReadonlySet<string>>(new Set());
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametro = computed(() =>
    this.configuracion()
      .secciones.find((s) => s.seccion === 'DOMICILIOS')
      ?.parametros.find((p) => p.parametro === ACEPTADAS),
  );
  private readonly vigentes = computed(() => {
    const valor = this.parametro()?.valor;
    return Array.isArray(valor) ? listaApps(valor.map(String)) : [];
  });
  protected readonly pendiente = computed(() => this.parametro()?.pendiente === true);
  protected readonly bloqueado = computed(
    () =>
      this.soloLectura() || this.pendiente() || this.configuracion().solicitudOperacion !== null,
  );

  constructor() {
    effect(() => this.marcadas.set(new Set(this.vigentes())));
    void this.cargarApps();
  }

  private async cargarApps(): Promise<void> {
    try {
      this.apps.set(await this.domicilios.apps());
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
    const valor = listaApps(this.marcadas());
    if (JSON.stringify(valor) === JSON.stringify(this.vigentes())) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      descripcion: 'Explica por qué el conjunto acepta o deja de aceptar estas apps.',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, [{ parametro: ACEPTADAS, valor }]));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
