import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type { Asignacion, Celda, Unidad, Vehiculo } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { DatosDialogoAsignarCelda, DialogoAsignarCelda } from './dialogo-asignar-celda';

export const NOMBRE_ORIGEN_ASIGNACION: Record<Asignacion['origen'], string> = {
  PROPIEDAD: 'Propiedad',
  ASIGNACION_ADMIN: 'Asignada por la administración',
  SORTEO: 'Sorteo',
};

const NOMBRE_CATEGORIA: Partial<Record<Celda['categoria'], string>> = {
  PRIVADO: 'Privada',
  COMUNAL: 'Comunal',
};

interface Fila {
  readonly celda: Celda;
  readonly asignacion: Asignacion | null;
}

/** Celdas privadas y comunales con su vivienda asignada. Solo la administración asigna y libera. */
@Component({
  selector: 'tc-admin-asignaciones',
  imports: [
    DatePipe,
    MatButtonModule,
    MatProgressBarModule,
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
      @if (!cargando() && !error() && filas().length === 0) {
        <p>No hay celdas privadas ni comunales.</p>
      }
      @if (esAdmin() && !cargando() && !error()) {
        <section class="mb-4" aria-labelledby="titulo-sin-celda">
          <h3 id="titulo-sin-celda" class="mb-2 mt-0 text-base">
            Vehículos sin celda ({{ sinCelda().length }})
          </h3>
          @if (sinCelda().length) {
            <ul class="m-0 flex list-none flex-wrap gap-2 p-0">
              @for (v of sinCelda(); track v.id) {
                <li class="tc-pastilla">
                  {{ v.placa }} · {{ vehiculos[v.tipo] }} · {{ etiquetas().get(v.unidadId) }}
                  @if (v.estado === 'PENDIENTE') {
                    (pendiente de aprobación)
                  }
                </li>
              }
            </ul>
          } @else {
            <p class="tc-secundario m-0">Todos los vehículos registrados tienen celda.</p>
          }
        </section>
      }
      @if (filas().length > 0) {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por celda, zona o vivienda" />
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <caption class="sr-only">
              Asignaciones de celdas
            </caption>
            <thead>
              <tr>
                <th scope="col" tcColumna="celda" [tabla]="tabla">Celda</th>
                <th scope="col" tcColumna="zona" [tabla]="tabla">Zona</th>
                <th scope="col" tcColumna="vehiculo" [tabla]="tabla">Vehículo</th>
                <th scope="col" tcColumna="categoria" [tabla]="tabla">Categoría</th>
                <th scope="col" tcColumna="vivienda" [tabla]="tabla">Vivienda</th>
                <th scope="col" tcColumna="origen" [tabla]="tabla">Origen</th>
                <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
                @if (esAdmin()) {
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                }
              </tr>
            </thead>
            <tbody>
              @for (f of tabla.filas(); track f.celda.id) {
                <tr>
                  <td>
                    {{ f.celda.codigo }}
                    @if (f.celda.fueraDeServicio) {
                      <span class="tc-pastilla tc-mal">Fuera de servicio</span>
                    }
                  </td>
                  <td>{{ f.celda.zona }}</td>
                  <td>{{ vehiculos[f.celda.tipoVehiculo] }}</td>
                  <td>
                    {{ categorias[f.celda.categoria] }}
                    @if (f.celda.unidadPrivadaEtiqueta) {
                      <span class="text-sm">({{ f.celda.unidadPrivadaEtiqueta }})</span>
                    }
                  </td>
                  <td>{{ f.asignacion?.unidadEtiqueta ?? 'Sin asignar' }}</td>
                  <td>{{ f.asignacion ? origenes[f.asignacion.origen] : '—' }}</td>
                  <td>
                    @if (f.asignacion; as a) {
                      Desde {{ a.fechaInicio | date: 'dd/MM/yyyy' }}
                      @if (a.vigenteHasta) {
                        hasta {{ a.vigenteHasta | date: 'dd/MM/yyyy' }}
                      }
                    } @else {
                      —
                    }
                  </td>
                  @if (esAdmin()) {
                    <td class="whitespace-nowrap">
                      @if (porLiberar() === f.celda.id) {
                        <span class="text-sm">¿Liberar?</span>
                        <button
                          mat-button
                          type="button"
                          [disabled]="ocupado()"
                          (click)="liberar(f.celda)"
                        >
                          Sí, liberar
                        </button>
                        <button mat-button type="button" (click)="porLiberar.set(null)">No</button>
                      } @else if (f.asignacion || tiposSinCelda().has(f.celda.tipoVehiculo)) {
                        <button
                          mat-button
                          type="button"
                          (click)="elegir(f.celda)"
                          [attr.aria-label]="'Asignar celda ' + f.celda.codigo"
                        >
                          {{ f.asignacion ? 'Reasignar' : 'Asignar' }}
                        </button>
                        @if (f.asignacion) {
                          <button
                            mat-button
                            type="button"
                            (click)="porLiberar.set(f.celda.id)"
                            [attr.aria-label]="'Liberar celda ' + f.celda.codigo"
                          >
                            Liberar
                          </button>
                        }
                      }
                    </td>
                  }
                </tr>
              }
            </tbody>
          </table>
        </div>
      }

    </div>
  `,
})
export class AdminAsignaciones {
  readonly esAdmin = input(false);

  private readonly api = inject(ParqueaderosApi);
  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly registrosApi = inject(RegistrosApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly vehiculos = NOMBRE_TIPO_VEHICULO;
  protected readonly categorias = NOMBRE_CATEGORIA;
  protected readonly origenes = NOMBRE_ORIGEN_ASIGNACION;

  private readonly celdas = signal<Celda[]>([]);
  private readonly asignaciones = signal<Asignacion[]>([]);
  private readonly unidades = signal<Unidad[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly porLiberar = signal<string | null>(null);
  private readonly vehiculosConjunto = signal<Vehiculo[]>([]);

  protected readonly filas = computed<Fila[]>(() => {
    const porCelda = new Map(this.asignaciones().map((a) => [a.parqueaderoId, a]));
    return this.celdas()
      .filter((c) => c.categoria === 'PRIVADO' || c.categoria === 'COMUNAL')
      .map((celda) => ({ celda, asignacion: porCelda.get(celda.id) ?? null }))
      .sort((a, b) => a.celda.codigo.localeCompare(b.celda.codigo, 'es', { numeric: true }));
  });
  protected readonly tabla = new FiltroTabla<Fila>(
    this.filas,
    [
      { clave: 'celda', titulo: 'Celda', valor: (f) => f.celda.codigo, filtro: 'texto' },
      { clave: 'zona', titulo: 'Zona', valor: (f) => f.celda.zona },
      { clave: 'vehiculo', titulo: 'Vehículo', valor: (f) => this.vehiculos[f.celda.tipoVehiculo] },
      { clave: 'categoria', titulo: 'Categoría', valor: (f) => this.categorias[f.celda.categoria] },
      { clave: 'vivienda', titulo: 'Vivienda', valor: (f) => f.asignacion?.unidadEtiqueta ?? 'Sin asignar', filtro: 'texto' },
      { clave: 'origen', titulo: 'Origen', valor: (f) => (f.asignacion ? this.origenes[f.asignacion.origen] : '—') },
      { clave: 'vigencia', titulo: 'Vigencia', valor: (f) => f.asignacion?.fechaInicio ?? null, filtro: 'ninguno' },
    ],
    (f) => `${f.celda.unidadPrivadaEtiqueta ?? ''} ${f.celda.fueraDeServicio ? 'Fuera de servicio' : ''}`,
  );
  /** Viviendas: unidades activas que no son parqueaderos. */
  protected readonly viviendas = computed(() =>
    this.unidades().filter((u) => u.activa && u.tipo !== 'PARQUEADERO'),
  );

  protected readonly etiquetas = computed(
    () => new Map(this.viviendas().map((u) => [u.id, `${u.torreBloque} ${u.numero}`])),
  );
  /** Vehículos de las viviendas (no rechazados) que no tienen ninguna celda asignada. */
  protected readonly sinCelda = computed(() => {
    const conCelda = new Set(this.asignaciones().map((a) => a.vehiculoId));
    return this.vehiculosConjunto()
      .filter((v) => v.estado !== 'RECHAZADO' && !conCelda.has(v.id) && this.etiquetas().has(v.unidadId))
      .sort((a, b) => a.tipo.localeCompare(b.tipo) || a.placa.localeCompare(b.placa, 'es'));
  });
  /** Tipos de vehículo con algún vehículo sin celda: solo esas celdas libres se pueden asignar. */
  protected readonly tiposSinCelda = computed(() => new Set(this.sinCelda().map((v) => v.tipo)));

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [datos, unidades, vehiculos] = await Promise.all([
        this.api.asignaciones(),
        this.esAdmin() ? this.conjuntoApi.unidades() : Promise.resolve<Unidad[]>([]),
        this.esAdmin() ? this.registrosApi.vehiculos() : Promise.resolve<Vehiculo[]>([]),
      ]);
      this.celdas.set(datos.celdas);
      this.asignaciones.set(datos.asignaciones);
      this.unidades.set(unidades);
      this.vehiculosConjunto.set(vehiculos);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /**
   * Abre el diálogo de asignación con los vehículos del tipo de la celda que no tienen celda
   * (el de la propia celda sí aparece, para poder reasignarla).
   */
  protected async elegir(celda: Celda): Promise<void> {
    this.porLiberar.set(null);
    const propio = this.asignaciones().find((a) => a.parqueaderoId === celda.id)?.vehiculoId;
    const viviendas = this.viviendas();
    const vehiculos = this.vehiculosConjunto()
      .filter(
        (v) =>
          v.tipo === celda.tipoVehiculo &&
          (v.id === propio || this.sinCelda().some((s) => s.id === v.id)),
      )
      .sort((a, b) => a.placa.localeCompare(b.placa, 'es'));
    const ref = this.dialogo.open<DialogoAsignarCelda, DatosDialogoAsignarCelda, boolean>(
      DialogoAsignarCelda,
      { data: { celda, vehiculos, viviendas }, width: '30rem' },
    );
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open(`Celda ${celda.codigo} asignada.`, 'Cerrar', { duration: 4000 });
      await this.cargar();
    }
  }

  protected async liberar(celda: Celda): Promise<void> {
    this.ocupado.set(true);
    try {
      await this.api.liberarCelda(celda.id);
      this.avisos.open(`Celda ${celda.codigo} liberada.`, 'Cerrar', { duration: 4000 });
      this.porLiberar.set(null);
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
