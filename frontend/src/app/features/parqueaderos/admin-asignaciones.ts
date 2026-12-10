import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type { Asignacion, Celda, Unidad, Vehiculo } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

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
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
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
                      } @else {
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

      @if (celdaElegida(); as c) {
        <form
          class="tc-aviso mt-2 flex max-w-xl flex-col gap-1"
          (ngSubmit)="asignar(c)"
          [attr.aria-label]="'Asignar la celda ' + c.codigo"
        >
          <h3 class="m-0 text-base">
            Asignar la celda {{ c.codigo }} ({{ vehiculos[c.tipoVehiculo] }})
          </h3>
          <mat-form-field class="mt-2">
            <mat-label>Vivienda</mat-label>
            <mat-select
              name="unidad"
              required
              [ngModel]="unidadId()"
              (ngModelChange)="elegirUnidad($event)"
            >
              @for (u of viviendas(); track u.id) {
                <mat-option [value]="u.id">{{ u.torreBloque }} {{ u.numero }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Vehículo (opcional)</mat-label>
            <mat-select
              name="vehiculo"
              [ngModel]="vehiculoId()"
              (ngModelChange)="vehiculoId.set($event)"
              [disabled]="!unidadId()"
            >
              <mat-option [value]="null">Sin vehículo</mat-option>
              @for (v of vehiculosUnidad(); track v.id) {
                <mat-option [value]="v.id"
                  >{{ v.placa }}{{ v.marcaColor ? ' · ' + v.marcaColor : '' }}</mat-option
                >
              }
            </mat-select>
            <mat-hint
              >Solo vehículos registrados de la vivienda del mismo tipo que la celda.</mat-hint
            >
          </mat-form-field>
          @if (errorFormulario()) {
            <p class="tc-error m-0" role="alert">{{ errorFormulario() }}</p>
          }
          <div class="mt-2 flex flex-wrap gap-2">
            <button mat-flat-button type="submit" [disabled]="!unidadId() || ocupado()">
              Asignar
            </button>
            <button mat-button type="button" (click)="celdaElegida.set(null)">Cancelar</button>
          </div>
        </form>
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
  protected readonly celdaElegida = signal<Celda | null>(null);
  protected readonly unidadId = signal<string | null>(null);
  protected readonly vehiculoId = signal<string | null>(null);
  private readonly vehiculosDeUnidad = signal<Vehiculo[]>([]);
  protected readonly errorFormulario = signal('');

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
  protected readonly vehiculosUnidad = computed(() => {
    const tipo = this.celdaElegida()?.tipoVehiculo;
    return this.vehiculosDeUnidad().filter((v) => v.tipo === tipo);
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [datos, unidades] = await Promise.all([
        this.api.asignaciones(),
        this.esAdmin() ? this.conjuntoApi.unidades() : Promise.resolve<Unidad[]>([]),
      ]);
      this.celdas.set(datos.celdas);
      this.asignaciones.set(datos.asignaciones);
      this.unidades.set(unidades);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected elegir(celda: Celda): void {
    this.celdaElegida.set(celda);
    this.unidadId.set(null);
    this.vehiculoId.set(null);
    this.vehiculosDeUnidad.set([]);
    this.errorFormulario.set('');
    this.porLiberar.set(null);
  }

  protected async elegirUnidad(unidadId: string | null): Promise<void> {
    this.unidadId.set(unidadId);
    this.vehiculoId.set(null);
    this.vehiculosDeUnidad.set([]);
    if (!unidadId) return;
    try {
      const vehiculos = await this.registrosApi.vehiculos(unidadId);
      if (this.unidadId() === unidadId) this.vehiculosDeUnidad.set(vehiculos);
    } catch (error) {
      this.errorFormulario.set(mensajeDeError(error));
    }
  }

  protected async asignar(celda: Celda): Promise<void> {
    const unidadId = this.unidadId();
    if (!unidadId) return;
    this.ocupado.set(true);
    this.errorFormulario.set('');
    try {
      await this.api.asignarCelda(celda.id, unidadId, this.vehiculoId());
      this.avisos.open(`Celda ${celda.codigo} asignada.`, 'Cerrar', { duration: 4000 });
      this.celdaElegida.set(null);
      await this.cargar();
    } catch (error) {
      this.errorFormulario.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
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
