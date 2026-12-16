import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type { EstadoVehiculo, Unidad, Vehiculo, Vencimiento } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import {
  CLASE_ESTADO_VEHICULO,
  type DatosDocumentosVehiculo,
  DialogoDocumentosVehiculo,
  NOMBRE_ESTADO_VEHICULO,
} from './dialogo-documentos-vehiculo';
import { RequisitosVehiculo } from './requisitos-vehiculo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

/** Administración y portería: vehículos del conjunto; administración: vencimientos de mascotas. */
@Component({
  selector: 'tc-vehiculos-mascotas',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatProgressBarModule,
    MatSelectModule,
    RequisitosVehiculo,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Vehículos y mascotas</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar placa o unidad">
      <mat-form-field appearance="outline" class="w-full sm:w-56">
        <mat-label>Estado</mat-label>
        <mat-select [value]="estado()" (valueChange)="estado.set($event)">
          <mat-option value="">Todos</mat-option>
          @for (e of listaEstados; track e) {
            <mat-option [value]="e">{{ estados[e] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </tc-barra-tabla>
    <div class="tc-tabla-contenedor" role="region" aria-label="Vehículos y mascotas" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col" tcColumna="placa" [tabla]="tabla">Placa</th>
          <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
          <th scope="col" tcColumna="marca" [tabla]="tabla">Marca y color</th>
          <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
          <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
          @if (esAdmin()) {
            <th scope="col"><span class="sr-only">Acciones</span></th>
          }
        </tr>
      </thead>
      <tbody>
        @for (v of tabla.filas(); track v.id) {
          <tr>
            <td><strong>{{ v.placa }}</strong></td>
            <td>{{ tipos[v.tipo] }}</td>
            <td>{{ v.marcaColor ?? '—' }}</td>
            <td>
              <!-- La misma regla del unidadGuard: el guarda ve la placa y la unidad, no la ficha. -->
              @if (sesion.puedeVerUnidad(v.unidadId)) {
                <a [routerLink]="['/unidades', v.unidadId]" class="underline">{{ etiquetaUnidad(v.unidadId) }}</a>
              } @else {
                {{ etiquetaUnidad(v.unidadId) }}
              }
            </td>
            <td><span class="tc-pastilla" [class]="clasesEstado[v.estado]">{{ estados[v.estado] }}</span></td>
            @if (esAdmin()) {
              <td class="text-right">
                <button mat-button type="button" (click)="documentos(v)">
                  {{ v.estado === 'PENDIENTE' ? 'Revisar' : 'Documentos' }}
                </button>
              </td>
            }
          </tr>
        } @empty {
          @if (filtrados().length === 0) {
            <tr><td [attr.colspan]="esAdmin() ? 6 : 5">Sin vehículos.</td></tr>
          }
        }
      </tbody>
    </table>
    </div>

    @if (esAdmin()) {
      <h2 class="mt-6 text-lg">Documentos que se piden por tipo de vehículo</h2>
      <div class="max-w-3xl">
        <tc-requisitos-vehiculo />
      </div>

      <h2 class="mt-6 text-lg">Vacunas y pólizas por vencer (15 días) o vencidas</h2>
      <ul class="m-0 list-none p-0">
        @for (v of vencimientos(); track v.mascotaId + v.tipo) {
          <li>
            {{ v.nombre }} ({{ etiquetaUnidad(v.unidadId) }}) ·
            {{ v.tipo === 'VACUNAS' ? 'Vacunas' : 'Póliza' }} {{ v.vence | date: 'dd/MM/yyyy' }}
          </li>
        } @empty {
          <li>No hay vencimientos próximos.</li>
        }
      </ul>
    }
  `,
})
export class VehiculosMascotas {
  private readonly registros = inject(RegistrosApi);
  private readonly conjunto = inject(ConjuntoApi);
  protected readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly vehiculos = signal<Vehiculo[]>([]);
  protected readonly vencimientos = signal<Vencimiento[]>([]);
  private readonly unidades = signal<Map<string, Unidad>>(new Map());
  protected readonly estados = NOMBRE_ESTADO_VEHICULO;
  protected readonly clasesEstado = CLASE_ESTADO_VEHICULO;
  protected readonly listaEstados: EstadoVehiculo[] = ['PENDIENTE', 'APROBADO', 'RECHAZADO'];
  protected readonly estado = signal<EstadoVehiculo | ''>('');
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  /** El estado se elige en la barra (pendientes por revisar es lo más usado); lo demás, en la tabla. */
  protected readonly filtrados = computed(() => {
    const estado = this.estado();
    return this.vehiculos().filter((v) => !estado || v.estado === estado);
  });
  protected readonly tabla = new FiltroTabla<Vehiculo>(this.filtrados, [
    { clave: 'placa', titulo: 'Placa', valor: (v) => v.placa, filtro: 'texto' },
    { clave: 'tipo', titulo: 'Tipo', valor: (v) => this.tipos[v.tipo] },
    { clave: 'marca', titulo: 'Marca y color', valor: (v) => v.marcaColor ?? '—', filtro: 'texto' },
    { clave: 'unidad', titulo: 'Unidad', valor: (v) => this.etiquetaUnidad(v.unidadId), filtro: 'texto' },
    { clave: 'estado', titulo: 'Estado', valor: (v) => this.estados[v.estado] },
  ]);

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  protected async documentos(vehiculo: Vehiculo): Promise<void> {
    const datos: DatosDocumentosVehiculo = { vehiculo, revisa: true, edita: true };
    const ref = this.dialogo.open<DialogoDocumentosVehiculo, DatosDocumentosVehiculo, Vehiculo>(
      DialogoDocumentosVehiculo,
      { data: datos, width: '44rem', maxWidth: '95vw' },
    );
    const actualizado = await firstValueFrom(ref.afterClosed());
    if (actualizado) {
      this.vehiculos.update((lista) => lista.map((v) => (v.id === actualizado.id ? actualizado : v)));
    }
  }

  protected etiquetaUnidad(id: string): string {
    const u = this.unidades().get(id);
    return u ? `${u.torreBloque} ${u.numero}`.trim() : '—';
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [vehiculos, unidades, vencimientos] = await Promise.all([
        this.registros.vehiculos(),
        this.conjunto.unidades(),
        this.esAdmin() ? this.registros.vencimientos() : Promise.resolve([]),
      ]);
      this.vehiculos.set(vehiculos);
      this.unidades.set(new Map(unidades.map((u) => [u.id, u])));
      this.vencimientos.set(vencimientos);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
