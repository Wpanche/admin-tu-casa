import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Unidad } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import { PlanillaPropietarios } from './planilla-propietarios';
import { coeficienteExacto, coeficienteLegible } from '../../shared/coeficientes';

/** Unidades visibles para el usuario (todas para administración y portería; las propias para residentes). */
@Component({
  selector: 'tc-unidades',
  imports: [MatButtonToggleModule, MatTableModule, MatProgressBarModule, RouterLink, Vacio, PlanillaPropietarios, TABLA_FILTRABLE],
  template: `
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl">Unidades</h1>
      @if (esAdmin() && unidades().length > 0) {
        <mat-button-toggle-group
          aria-label="Vista de unidades"
          [value]="vista()"
          (change)="vista.set($event.value)"
          hideSingleSelectionIndicator
        >
          <mat-button-toggle value="listado">Listado</mat-button-toggle>
          <mat-button-toggle value="propietarios">Propietarios</mat-button-toggle>
        </mat-button-toggle-group>
      }
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && !error() && unidades().length === 0) {
      <tc-vacio icono="apartment">No hay unidades registradas.</tc-vacio>
    }
    @if (vista() === 'propietarios' && esAdmin() && unidades().length > 0) {
      <tc-planilla-propietarios [unidades]="unidades()" />
    } @else if (unidades().length > 0) {
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar unidad" />
      <div class="tc-tabla-contenedor" role="region" aria-label="Unidades" tabindex="0">
      <table mat-table [dataSource]="tabla.filas()">
        <ng-container matColumnDef="torre">
          <th mat-header-cell *matHeaderCellDef tcColumna="torre" [tabla]="tabla">Torre / bloque</th>
          <td mat-cell *matCellDef="let u">{{ u.torreBloque }}</td>
        </ng-container>
        <ng-container matColumnDef="numero">
          <th mat-header-cell *matHeaderCellDef tcColumna="numero" [tabla]="tabla">Número</th>
          <td mat-cell *matCellDef="let u">
            @if (puedeVer(u)) {
              <a [routerLink]="['/unidades', u.id]" class="underline">{{ u.numero }}</a>
            } @else {
              {{ u.numero }}
            }
          </td>
        </ng-container>
        <ng-container matColumnDef="tipo">
          <th mat-header-cell *matHeaderCellDef tcColumna="tipo" [tabla]="tabla">Tipo</th>
          <td mat-cell *matCellDef="let u">{{ tipo(u) }}{{ u.activa ? '' : ' (dada de baja)' }}</td>
        </ng-container>
        <ng-container matColumnDef="coeficiente">
          <th mat-header-cell *matHeaderCellDef tcColumna="coeficiente" [tabla]="tabla">Coeficiente</th>
          <td mat-cell *matCellDef="let u" class="tc-num" [title]="'Exacto: ' + exacto(u.coeficiente)">
            {{ coeficiente(u.coeficiente) }}
          </td>
        </ng-container>
        <tr mat-header-row *matHeaderRowDef="columnas"></tr>
        <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
      </table>
      </div>
    }
  `,
})
export class Unidades {
  protected readonly coeficiente = coeficienteLegible;
  protected readonly exacto = coeficienteExacto;
  private readonly api = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);

  protected readonly columnas = ['torre', 'numero', 'tipo', 'coeficiente'];
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly vista = signal<'listado' | 'propietarios'>('listado');
  protected puedeVer(unidad: Unidad): boolean {
    return this.sesion.puedeVerUnidad(unidad.id);
  }
  protected tipo(unidad: Unidad): string {
    return NOMBRE_TIPO_UNIDAD[unidad.tipo];
  }
  protected readonly unidades = signal<Unidad[]>([]);
  protected readonly tabla = new FiltroTabla<Unidad>(this.unidades, [
    { clave: 'torre', titulo: 'Torre / bloque', valor: (u) => u.torreBloque },
    { clave: 'numero', titulo: 'Número', valor: (u) => u.numero, filtro: 'texto' },
    { clave: 'tipo', titulo: 'Tipo', valor: (u) => this.tipo(u) + (u.activa ? '' : ' (dada de baja)') },
    { clave: 'coeficiente', titulo: 'Coeficiente', valor: (u) => Number(u.coeficiente) },
  ]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.unidades.set(await this.api.unidades());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
