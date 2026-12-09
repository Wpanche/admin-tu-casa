import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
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

/** Administración y portería: vehículos del conjunto; administración: vencimientos de mascotas. */
@Component({
  selector: 'tc-vehiculos-mascotas',
  imports: [
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    RequisitosVehiculo,
  ],
  template: `
    <h1 class="text-2xl">Vehículos y mascotas</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <div class="tc-filtros-vehiculos">
      <mat-form-field class="w-full sm:w-72">
        <mat-label>Buscar placa</mat-label>
        <input matInput [ngModel]="filtro()" (ngModelChange)="filtro.set($event)" />
      </mat-form-field>
      <mat-form-field class="w-full sm:w-56">
        <mat-label>Estado</mat-label>
        <mat-select [value]="estado()" (valueChange)="estado.set($event)">
          <mat-option value="">Todos</mat-option>
          @for (e of listaEstados; track e) {
            <mat-option [value]="e">{{ estados[e] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </div>
    <div class="tc-tabla-contenedor max-w-5xl" role="region" aria-label="Vehículos y mascotas" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col">Placa</th>
          <th scope="col">Tipo</th>
          <th scope="col">Marca y color</th>
          <th scope="col">Unidad</th>
          <th scope="col">Estado</th>
          @if (esAdmin()) {
            <th scope="col"><span class="sr-only">Acciones</span></th>
          }
        </tr>
      </thead>
      <tbody>
        @for (v of filtrados(); track v.id) {
          <tr>
            <td><strong>{{ v.placa }}</strong></td>
            <td>{{ tipos[v.tipo] }}</td>
            <td>{{ v.marcaColor ?? '—' }}</td>
            <td><a [routerLink]="['/unidades', v.unidadId]" class="underline">{{ etiquetaUnidad(v.unidadId) }}</a></td>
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
          <tr><td [attr.colspan]="esAdmin() ? 6 : 5">Sin vehículos.</td></tr>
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
  styles: `
    .tc-filtros-vehiculos {
      display: flex;
      flex-wrap: wrap;
      gap: 0 1rem;
      align-items: flex-start;
    }
  `,
})
export class VehiculosMascotas {
  private readonly registros = inject(RegistrosApi);
  private readonly conjunto = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly vehiculos = signal<Vehiculo[]>([]);
  protected readonly vencimientos = signal<Vencimiento[]>([]);
  private readonly unidades = signal<Map<string, Unidad>>(new Map());
  protected readonly estados = NOMBRE_ESTADO_VEHICULO;
  protected readonly clasesEstado = CLASE_ESTADO_VEHICULO;
  protected readonly listaEstados: EstadoVehiculo[] = ['PENDIENTE', 'APROBADO', 'RECHAZADO'];
  protected readonly filtro = signal('');
  protected readonly estado = signal<EstadoVehiculo | ''>('');
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly filtrados = computed(() => {
    const texto = this.filtro().replace(/[\s-]/g, '').toUpperCase();
    const estado = this.estado();
    return this.vehiculos().filter((v) => v.placa.includes(texto) && (!estado || v.estado === estado));
  });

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
