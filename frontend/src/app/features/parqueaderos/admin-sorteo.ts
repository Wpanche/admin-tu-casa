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
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type {
  Asignacion,
  Celda,
  CompromisoSorteo as Compromiso,
  InscritoSorteo,
  Sorteo,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { CompromisoSorteo } from '../../shared/compromiso-sorteo';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_MOTIVO_FUERA_SORTEO, NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

type ResultadoSorteo = Sorteo['resultado'][number];

/**
 * Sorteo de celdas comunales con compromiso previo. La administración elige las celdas; los
 * vehículos los pone el sistema (los inscritos que cumplen las reglas, README 6.33). Se publica
 * el hash de una semilla secreta y de la lista; después se sortea con esa semilla y se revela.
 * Cualquiera con acceso ve el hash, la semilla, el algoritmo y el resultado, y si todo coincide.
 */
@Component({
  selector: 'tc-admin-sorteo',
  imports: [
    SELECTOR_FECHA,
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    CompromisoSorteo,
    TABLA_FILTRABLE,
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
            {{ c.participantes.length }} {{ c.porVehiculo ? 'vehículos' : 'viviendas' }} y
            {{ c.celdas.length }} celdas, vigencia hasta el {{ c.vigenciaHasta | date: 'dd/MM/yyyy' }}.
            Las unidades participantes recibieron el hash. La lista ya no cambia: para cambiarla,
            anula el compromiso y publica otro.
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
            Eliges las celdas comunales; participan los vehículos que las unidades inscribieron,
            aprobados y con documentos vigentes, dentro del cupo de su tipo y, si el consejo activó
            la regla, de unidades sin saldo vencido. Cada celda se sortea entre los vehículos de su
            mismo tipo. Primero se publica el compromiso: el hash de una semilla secreta y de la
            lista, que reciben las unidades. Al sortear se revela la semilla, la asignación actual
            de las celdas sorteadas termina y las unidades reciben el resultado. Las celdas ocupadas
            no se pueden sortear.
          </p>
          <mat-form-field class="w-full sm:w-56">
            <mat-label>Vigente hasta</mat-label>
            <input
              matInput
              [matDatepicker]="selectorFecha1"
              name="vigencia"
              required
              [min]="manana"
              [ngModel]="vigencia()"
              (ngModelChange)="vigencia.set($event)"
            />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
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
                Vehículos inscritos ({{ entran().length }} entran de {{ inscritosDelTipo().length }})
              </legend>
              <p class="m-0 text-sm">
                @if (celdasElegidas().size === 0) {
                  Elige las celdas para ver quién entra a cada tipo.
                } @else {
                  Solo cuentan los vehículos del tipo de las celdas elegidas.
                }
                La lista la arma el sistema con las reglas; no se edita a mano.
              </p>
              @if (inscritosDelTipo().length === 0) {
                <p class="m-0 text-sm">Ninguna unidad ha inscrito vehículos de ese tipo.</p>
              }
              <ul class="tc-inscritos m-0 max-h-72 list-none overflow-auto p-0">
                @for (i of inscritosDelTipo(); track i.vehiculoId) {
                  <li>
                    <span class="min-w-0">
                      <strong>{{ i.placa }}</strong> · {{ vehiculos[i.tipo] }} · {{ i.unidadEtiqueta }}
                    </span>
                    @if (i.motivo) {
                      <span class="tc-pastilla tc-mal" [title]="i.detalle ?? ''">
                        {{ motivos[i.motivo] }}{{ i.detalle ? ': ' + i.detalle : '' }}
                      </span>
                    } @else {
                      <span class="tc-pastilla tc-ok">Entra</span>
                    }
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
                entran().length === 0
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
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <caption class="sr-only">
              Sorteos realizados
            </caption>
            <thead>
              <tr>
                <th scope="col" tcColumna="fecha" [tabla]="tablaSorteos">Fecha</th>
                <th scope="col" tcColumna="vigencia" [tabla]="tablaSorteos">Vigente hasta</th>
                <th scope="col" tcColumna="celdas" [tabla]="tablaSorteos">Celdas</th>
                <th scope="col" tcColumna="participantes" [tabla]="tablaSorteos">Participantes</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (s of tablaSorteos.filas(); track s.id) {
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
              {{ d.participantes.length }} {{ d.porVehiculo ? 'vehículos' : 'viviendas' }},
              {{ d.celdas.length }} celdas
            </dd>
          </dl>
          <p class="m-0 text-sm">
            Con la semilla y las listas ordenadas de participantes y celdas, cualquiera puede repetir
            el algoritmo y comprobar el resultado.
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
          <tc-barra-tabla [tabla]="tablaResultado" etiqueta="Buscar por vivienda, vehículo o celda" />
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <caption class="sr-only">
                Resultado del sorteo
              </caption>
              <thead>
                <tr>
                  <th scope="col" tcColumna="participante" [tabla]="tablaResultado">{{ d.porVehiculo ? 'Unidad y vehículo' : 'Vivienda' }}</th>
                  <th scope="col" tcColumna="celda" [tabla]="tablaResultado">Celda</th>
                </tr>
              </thead>
              <tbody>
                @for (r of tablaResultado.filas(); track r.parqueaderoId) {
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
              {{ d.participantes.length - d.resultado.length }}
              {{ d.porVehiculo ? 'vehículos' : 'viviendas' }} no obtuvieron celda.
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
  styles: `
    .tc-inscritos li {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 0.25rem 0.5rem;
      padding: 0.25rem 0;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
  `,
})
export class AdminSorteo {
  readonly esAdmin = input(false);

  private readonly api = inject(ParqueaderosApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly vehiculos = NOMBRE_TIPO_VEHICULO;
  protected readonly motivos = NOMBRE_MOTIVO_FUERA_SORTEO;
  protected readonly manana = aFechaLocal(new Date(Date.now() + 86_400_000));

  protected readonly sorteos = signal<Sorteo[]>([]);
  /** Solo ordena: las columnas son fechas y cantidades, no hay nada que buscar. */
  protected readonly tablaSorteos = new FiltroTabla<Sorteo>(this.sorteos, [
    { clave: 'fecha', titulo: 'Fecha', valor: (s) => s.fecha, filtro: 'ninguno' },
    { clave: 'vigencia', titulo: 'Vigente hasta', valor: (s) => s.vigenciaHasta, filtro: 'ninguno' },
    { clave: 'celdas', titulo: 'Celdas', valor: (s) => s.celdas.length, filtro: 'ninguno' },
    { clave: 'participantes', titulo: 'Participantes', valor: (s) => s.participantes.length, filtro: 'ninguno' },
  ]);
  private readonly compromisos = signal<Compromiso[]>([]);
  protected readonly publicado = computed(
    () => this.compromisos().find((c) => c.estado === 'PUBLICADO') ?? null,
  );
  protected readonly anulados = computed(() =>
    this.compromisos().filter((c) => c.estado === 'ANULADO'),
  );
  private readonly celdas = signal<Celda[]>([]);
  private readonly asignaciones = signal<Asignacion[]>([]);
  private readonly inscritos = signal<InscritoSorteo[]>([]);
  protected readonly detalle = signal<Sorteo | null>(null);
  private readonly resultado = computed<ResultadoSorteo[]>(() => this.detalle()?.resultado ?? []);
  protected readonly tablaResultado = new FiltroTabla<ResultadoSorteo>(this.resultado, [
    {
      clave: 'participante',
      titulo: 'Participante',
      valor: (r) => r.unidadEtiqueta || r.unidadId,
      filtro: 'texto',
    },
    { clave: 'celda', titulo: 'Celda', valor: (r) => r.parqueaderoCodigo || r.parqueaderoId, filtro: 'texto' },
  ]);
  protected readonly vigencia = signal('');
  protected readonly celdasElegidas = signal<ReadonlySet<string>>(new Set());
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
  /** Los inscritos del tipo de las celdas elegidas (todos mientras no se elija ninguna). */
  protected readonly inscritosDelTipo = computed(() => {
    const elegidas = this.celdasElegidas();
    const tipos = new Set(
      this.celdasSorteables()
        .filter((c) => elegidas.has(c.id))
        .map((c) => c.tipoVehiculo),
    );
    return this.inscritos().filter((i) => tipos.size === 0 || tipos.has(i.tipo));
  });
  protected readonly entran = computed(() => this.inscritosDelTipo().filter((i) => !i.motivo));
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
        const [sorteos, compromisos, asignaciones, inscritos] = await Promise.all([
          this.api.sorteos(),
          this.api.compromisos(),
          this.api.asignaciones(),
          this.api.inscritosSorteo(),
        ]);
        this.sorteos.set(sorteos);
        this.compromisos.set(compromisos);
        this.celdas.set(asignaciones.celdas);
        this.asignaciones.set(asignaciones.asignaciones);
        this.inscritos.set(inscritos);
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

  protected async publicar(): Promise<void> {
    if (!this.vigencia() || this.celdasElegidas().size === 0 || this.entran().length === 0) return;
    this.ocupado.set(true);
    this.errorSorteo.set('');
    try {
      await this.api.publicarCompromiso({
        celdaIds: [...this.celdasElegidas()],
        vigenciaHasta: this.vigencia(),
      });
      this.avisos.open('Compromiso publicado. Las unidades recibieron el hash.', 'Cerrar', {
        duration: 5000,
      });
      this.celdasElegidas.set(new Set());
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
      this.avisos.open('Sorteo realizado. Las unidades recibirán el resultado.', 'Cerrar', {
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
