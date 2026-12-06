import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  type WritableSignal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type {
  Asignacion,
  Celda,
  CompromisoSorteo as Compromiso,
  Sorteo,
  Unidad,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { CompromisoSorteo } from '../../shared/compromiso-sorteo';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';

const etiquetaUnidad = (u: Unidad): string => `${u.torreBloque} ${u.numero}`.trim();

/**
 * Sorteo de celdas comunales con compromiso previo. La administración publica el hash de una
 * semilla secreta y de la lista; después sortea con esa semilla y la revela. Cualquiera con
 * acceso ve el hash, la semilla, el algoritmo y el resultado, y si todo coincide.
 */
@Component({
  selector: 'tc-admin-sorteo',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    CompromisoSorteo,
  ],
  template: `
    <div class="flex flex-col gap-2 pt-4">
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }

      @if (publicado(); as c) {
        <section class="flex flex-col gap-2 rounded-lg border border-solid p-3" aria-labelledby="compromiso-publicado">
          <h2 id="compromiso-publicado" class="m-0 text-lg">Compromiso publicado</h2>
          <p class="m-0 text-sm">
            Publicado el {{ c.publicadoEn | date: 'dd/MM/yyyy HH:mm' }}:
            {{ c.participantes.length }} viviendas y {{ c.celdas.length }} celdas, vigencia hasta
            el {{ c.vigenciaHasta | date: 'dd/MM/yyyy' }}. Las viviendas recibieron el hash. La
            lista ya no cambia: para cambiarla, anula el compromiso y publica otro.
          </p>
          <tc-compromiso-sorteo
            [hash]="c.hash"
            [semilla]="c.semilla"
            [listaCanonica]="c.listaCanonica"
            [estado]="c.estado"
            [hashCoincide]="c.hashCoincide"
          />
          @if (errorSorteo()) {
            <p class="tc-error m-0" role="alert">{{ errorSorteo() }}</p>
          }
          @if (esAdmin()) {
            <div class="flex flex-wrap gap-2">
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="sortear(c)">
                Realizar sorteo
              </button>
              <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="anularCompromiso(c)">
                Anular compromiso
              </button>
            </div>
          }
        </section>
      } @else if (esAdmin()) {
        <form class="flex flex-col gap-2" (ngSubmit)="publicar()" aria-labelledby="nuevo-sorteo">
          <h2 id="nuevo-sorteo" class="m-0 text-lg">Nuevo sorteo</h2>
          <p class="m-0 text-sm">
            Se sortean celdas comunales entre las viviendas elegidas. Primero se publica el
            compromiso: el hash de una semilla secreta y de la lista, que reciben las viviendas.
            Al sortear se revela la semilla, la asignación actual de las celdas sorteadas termina y
            las viviendas reciben el resultado. Las celdas ocupadas no se pueden sortear.
          </p>
          <mat-form-field class="w-full sm:w-56">
            <mat-label>Vigente hasta</mat-label>
            <input
              matInput
              type="date"
              name="vigencia"
              required
              [min]="manana"
              [ngModel]="vigencia()"
              (ngModelChange)="vigencia.set($event)"
            />
          </mat-form-field>
          <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
            <fieldset class="m-0 rounded-lg border border-solid p-3">
              <legend class="px-1 font-medium">
                Celdas comunales ({{ celdasElegidas().size }} de {{ celdasSorteables().length }})
              </legend>
              <div class="flex gap-2">
                <button mat-button type="button" (click)="todasLasCeldas(true)">Todas</button>
                <button mat-button type="button" (click)="todasLasCeldas(false)">Ninguna</button>
              </div>
              @if (celdasSorteables().length === 0) {
                <p class="m-0 text-sm">No hay celdas comunales disponibles.</p>
              }
              <ul class="m-0 max-h-72 list-none overflow-auto p-0">
                @for (c of celdasSorteables(); track c.id) {
                  <li>
                    <mat-checkbox
                      [checked]="celdasElegidas().has(c.id)"
                      (change)="alternar(celdasElegidas, c.id, $event.checked)"
                    >
                      {{ c.codigo }} · {{ c.zona }} · {{ vehiculos[c.tipoVehiculo] }}
                      @if (asignadaA(c.id); as a) {
                        <span class="text-sm">(hoy: {{ a }})</span>
                      }
                    </mat-checkbox>
                  </li>
                }
              </ul>
            </fieldset>
            <fieldset class="m-0 rounded-lg border border-solid p-3">
              <legend class="px-1 font-medium">
                Viviendas participantes ({{ unidadesElegidas().size }} de {{ viviendas().length }})
              </legend>
              <div class="flex gap-2">
                <button mat-button type="button" (click)="todasLasViviendas(true)">Todas</button>
                <button mat-button type="button" (click)="todasLasViviendas(false)">Ninguna</button>
              </div>
              <ul class="m-0 max-h-72 list-none overflow-auto p-0">
                @for (u of viviendas(); track u.id) {
                  <li>
                    <mat-checkbox
                      [checked]="unidadesElegidas().has(u.id)"
                      (change)="alternar(unidadesElegidas, u.id, $event.checked)"
                    >
                      {{ etiqueta(u) }}
                    </mat-checkbox>
                  </li>
                }
              </ul>
            </fieldset>
          </div>
          @if (errorSorteo()) {
            <p class="tc-error m-0" role="alert">{{ errorSorteo() }}</p>
          }
          <div>
            <button
              mat-flat-button
              type="submit"
              [disabled]="
                ocupado() ||
                !vigencia() ||
                celdasElegidas().size === 0 ||
                unidadesElegidas().size === 0
              "
            >
              Publicar compromiso
            </button>
          </div>
        </form>
      }

      <h2 class="mb-0 mt-4 text-lg">Sorteos realizados</h2>
      @if (!cargando() && sorteos().length === 0) {
        <p>Aún no se han realizado sorteos.</p>
      }
      @if (sorteos().length > 0) {
        <div class="overflow-x-auto">
          <table class="tc-tabla w-full">
            <caption class="sr-only">
              Sorteos realizados
            </caption>
            <thead>
              <tr>
                <th scope="col">Fecha</th>
                <th scope="col">Vigente hasta</th>
                <th scope="col">Celdas</th>
                <th scope="col">Viviendas</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (s of sorteos(); track s.id) {
                <tr>
                  <td>
                    {{ s.fecha | date: 'dd/MM/yyyy HH:mm' }}
                    @if (s.anuladoEn) {
                      <span class="tc-pastilla">Anulado</span>
                    }
                  </td>
                  <td>{{ s.vigenciaHasta | date: 'dd/MM/yyyy' }}</td>
                  <td>{{ s.celdas.length }}</td>
                  <td>{{ s.participantes.length }}</td>
                  <td>
                    <button
                      mat-button
                      type="button"
                      (click)="ver(s.id)"
                      [attr.aria-label]="'Ver el sorteo del ' + (s.fecha | date: 'dd/MM/yyyy')"
                    >
                      Ver detalle
                    </button>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }

      @if (anulados().length > 0) {
        <h2 class="mb-0 mt-4 text-lg">Compromisos anulados</h2>
        <p class="m-0 text-sm">
          Un compromiso anulado revela su semilla: así se ve que no se descartó un resultado.
        </p>
        @for (c of anulados(); track c.id) {
          <article class="flex flex-col gap-1 rounded-lg border border-solid p-3" [attr.aria-label]="'Compromiso anulado del ' + (c.publicadoEn | date: 'dd/MM/yyyy')">
            <p class="m-0 text-sm">
              Publicado el {{ c.publicadoEn | date: 'dd/MM/yyyy HH:mm' }} y anulado el
              {{ c.anuladoEn | date: 'dd/MM/yyyy HH:mm' }}. Motivo: {{ c.motivoAnulacion }}
            </p>
            <tc-compromiso-sorteo
              [hash]="c.hash"
              [semilla]="c.semilla"
              [listaCanonica]="c.listaCanonica"
              [estado]="c.estado"
              [hashCoincide]="c.hashCoincide"
            />
          </article>
        }
      }

      @if (cargandoDetalle()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (detalle(); as d) {
        <section class="mt-4 flex flex-col gap-1" aria-labelledby="detalle-sorteo">
          <h2 id="detalle-sorteo" class="m-0 text-lg">
            Sorteo del {{ d.fecha | date: 'dd/MM/yyyy HH:mm' }}
          </h2>
          @if (d.anuladoEn) {
            <p class="tc-aviso m-0" role="status">
              Anulado el {{ d.anuladoEn | date: 'dd/MM/yyyy HH:mm' }}. Motivo: {{ d.motivoAnulacion }}
            </p>
          }
          <p class="m-0">
            @if (d.reproducido === true) {
              <span class="tc-pastilla tc-ok"
                >Verificado: al repetir el sorteo se obtiene el mismo resultado</span
              >
            } @else if (d.reproducido === false) {
              <span class="tc-pastilla tc-mal"
                >Alerta: al repetir el sorteo el resultado no coincide</span
              >
            } @else {
              <span class="tc-pastilla">Sin verificar</span>
            }
          </p>
          <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            <dt class="font-medium">Algoritmo</dt>
            <dd class="m-0 break-all">{{ d.algoritmo }}</dd>
            <dt class="font-medium">Semilla</dt>
            <dd class="m-0 break-all">
              <code>{{ d.semilla }}</code>
            </dd>
            <dt class="font-medium">Vigente hasta</dt>
            <dd class="m-0">{{ d.vigenciaHasta | date: 'dd/MM/yyyy' }}</dd>
            <dt class="font-medium">Participantes</dt>
            <dd class="m-0">
              {{ d.participantes.length }} viviendas, {{ d.celdas.length }} celdas
            </dd>
          </dl>
          <p class="m-0 text-sm">
            Con la semilla y las listas ordenadas de viviendas y celdas, cualquiera puede repetir el
            algoritmo y comprobar el resultado.
          </p>
          @if (d.compromiso; as c) {
            <tc-compromiso-sorteo
              [hash]="c.hash"
              [semilla]="c.semilla"
              [listaCanonica]="c.listaCanonica"
              [estado]="c.estado"
              [hashCoincide]="d.hashCoincide"
            />
          } @else {
            <p class="m-0 text-sm">Sorteo anterior al compromiso previo: no tiene hash publicado.</p>
          }
          <div class="overflow-x-auto">
            <table class="tc-tabla w-full">
              <caption class="sr-only">
                Resultado del sorteo
              </caption>
              <thead>
                <tr>
                  <th scope="col">Vivienda</th>
                  <th scope="col">Celda</th>
                </tr>
              </thead>
              <tbody>
                @for (r of d.resultado; track r.unidadId) {
                  <tr>
                    <td>{{ r.unidadEtiqueta || r.unidadId }}</td>
                    <td>{{ r.parqueaderoCodigo || r.parqueaderoId }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          @if (d.participantes.length > d.resultado.length) {
            <p class="m-0 text-sm">
              {{ d.participantes.length - d.resultado.length }} viviendas no obtuvieron celda.
            </p>
          }
          @if (esAdmin() && !d.anuladoEn) {
            <p class="m-0 text-sm">
              Para volver a sortear estas celdas, primero anula este sorteo. La anulación libera las
              celdas, exige un motivo y queda en la auditoría.
            </p>
            <div>
              <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="anular(d)">
                Anular sorteo
              </button>
            </div>
          }
        </section>
      }
    </div>
  `,
})
export class AdminSorteo {
  readonly esAdmin = input(false);

  private readonly api = inject(ParqueaderosApi);
  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly vehiculos = NOMBRE_TIPO_VEHICULO;
  protected readonly etiqueta = etiquetaUnidad;
  protected readonly manana = aFechaLocal(new Date(Date.now() + 86_400_000));

  protected readonly sorteos = signal<Sorteo[]>([]);
  private readonly compromisos = signal<Compromiso[]>([]);
  protected readonly publicado = computed(
    () => this.compromisos().find((c) => c.estado === 'PUBLICADO') ?? null,
  );
  protected readonly anulados = computed(() =>
    this.compromisos().filter((c) => c.estado === 'ANULADO'),
  );
  private readonly celdas = signal<Celda[]>([]);
  private readonly asignaciones = signal<Asignacion[]>([]);
  private readonly unidades = signal<Unidad[]>([]);
  protected readonly detalle = signal<Sorteo | null>(null);
  protected readonly vigencia = signal('');
  protected readonly celdasElegidas = signal<ReadonlySet<string>>(new Set());
  protected readonly unidadesElegidas = signal<ReadonlySet<string>>(new Set());
  protected readonly cargando = signal(false);
  protected readonly cargandoDetalle = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly errorSorteo = signal('');

  protected readonly celdasSorteables = computed(() =>
    this.celdas()
      .filter((c) => c.categoria === 'COMUNAL' && !c.fueraDeServicio)
      .sort((a, b) => a.codigo.localeCompare(b.codigo, 'es', { numeric: true })),
  );
  protected readonly viviendas = computed(() =>
    this.unidades()
      .filter((u) => u.activa && u.tipo !== 'PARQUEADERO')
      .sort((a, b) => etiquetaUnidad(a).localeCompare(etiquetaUnidad(b), 'es', { numeric: true })),
  );
  private readonly asignadas = computed(
    () => new Map(this.asignaciones().map((a) => [a.parqueaderoId, a.unidadEtiqueta])),
  );

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      if (this.esAdmin()) {
        const [sorteos, compromisos, asignaciones, unidades] = await Promise.all([
          this.api.sorteos(),
          this.api.compromisos(),
          this.api.asignaciones(),
          this.conjuntoApi.unidades(),
        ]);
        this.sorteos.set(sorteos);
        this.compromisos.set(compromisos);
        this.celdas.set(asignaciones.celdas);
        this.asignaciones.set(asignaciones.asignaciones);
        this.unidades.set(unidades);
      } else {
        const [sorteos, compromisos] = await Promise.all([
          this.api.sorteos(),
          this.api.compromisos(),
        ]);
        this.sorteos.set(sorteos);
        this.compromisos.set(compromisos);
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected asignadaA(celdaId: string): string | null {
    return this.asignadas().get(celdaId) ?? null;
  }

  protected alternar(
    conjunto: WritableSignal<ReadonlySet<string>>,
    id: string,
    elegido: boolean,
  ): void {
    conjunto.update((actual) => {
      const nuevo = new Set(actual);
      if (elegido) nuevo.add(id);
      else nuevo.delete(id);
      return nuevo;
    });
  }

  protected todasLasCeldas(todas: boolean): void {
    this.celdasElegidas.set(new Set(todas ? this.celdasSorteables().map((c) => c.id) : []));
  }

  protected todasLasViviendas(todas: boolean): void {
    this.unidadesElegidas.set(new Set(todas ? this.viviendas().map((u) => u.id) : []));
  }

  protected async publicar(): Promise<void> {
    if (!this.vigencia() || this.celdasElegidas().size === 0 || this.unidadesElegidas().size === 0)
      return;
    this.ocupado.set(true);
    this.errorSorteo.set('');
    try {
      await this.api.publicarCompromiso({
        celdaIds: [...this.celdasElegidas()],
        unidadIds: [...this.unidadesElegidas()],
        vigenciaHasta: this.vigencia(),
      });
      this.avisos.open('Compromiso publicado. Las viviendas recibieron el hash.', 'Cerrar', {
        duration: 5000,
      });
      this.celdasElegidas.set(new Set());
      this.unidadesElegidas.set(new Set());
      await this.cargar();
    } catch (error) {
      this.errorSorteo.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async sortear(compromiso: Compromiso): Promise<void> {
    this.ocupado.set(true);
    this.errorSorteo.set('');
    try {
      const sorteo = await this.api.ejecutarCompromiso(compromiso.id);
      this.avisos.open('Sorteo realizado. Las viviendas recibirán el resultado.', 'Cerrar', {
        duration: 5000,
      });
      this.detalle.set(sorteo);
      await this.cargar();
    } catch (error) {
      this.errorSorteo.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async anularCompromiso(compromiso: Compromiso): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Anular el compromiso',
      etiqueta: 'Motivo de la anulación',
      descripcion:
        'Se revela la semilla y no se sortea. Después puedes publicar un compromiso con otra lista. Queda registrado en la auditoría.',
      accion: 'Anular',
    });
    if (!motivo) return;
    this.ocupado.set(true);
    this.errorSorteo.set('');
    try {
      await this.api.anularCompromiso(compromiso.id, motivo);
      this.avisos.open('Compromiso anulado.', 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (error) {
      this.errorSorteo.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async ver(sorteoId: string): Promise<void> {
    this.cargandoDetalle.set(true);
    this.error.set('');
    try {
      this.detalle.set(await this.api.sorteo(sorteoId));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargandoDetalle.set(false);
    }
  }

  protected async anular(sorteo: Sorteo): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Anular el sorteo',
      etiqueta: 'Motivo de la anulación',
      descripcion:
        'Las celdas asignadas por este sorteo quedan libres y las viviendas reciben un aviso. Queda registrado en la auditoría.',
      accion: 'Anular',
    });
    if (!motivo) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.detalle.set(await this.api.anularSorteo(sorteo.id, motivo));
      this.avisos.open('Sorteo anulado. Sus celdas quedaron libres.', 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
