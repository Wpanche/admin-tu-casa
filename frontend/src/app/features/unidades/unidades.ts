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
import { Vacio } from '../../shared/vacio';
import { PlanillaPropietarios } from './planilla-propietarios';

/** Unidades visibles para el usuario (todas para administración y portería; las propias para residentes). */
@Component({
  selector: 'tc-unidades',
  imports: [MatButtonToggleModule, MatTableModule, MatProgressBarModule, RouterLink, Vacio, PlanillaPropietarios],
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
      <div class="tc-tabla-contenedor max-w-3xl" role="region" aria-label="Unidades" tabindex="0">
      <table mat-table [dataSource]="unidades()">
        <ng-container matColumnDef="torre">
          <th mat-header-cell *matHeaderCellDef>Torre / bloque</th>
          <td mat-cell *matCellDef="let u">{{ u.torreBloque }}</td>
        </ng-container>
        <ng-container matColumnDef="numero">
          <th mat-header-cell *matHeaderCellDef>Número</th>
          <td mat-cell *matCellDef="let u">
            <a [routerLink]="['/unidades', u.id]" class="underline">{{ u.numero }}</a>
          </td>
        </ng-container>
        <ng-container matColumnDef="tipo">
          <th mat-header-cell *matHeaderCellDef>Tipo</th>
          <td mat-cell *matCellDef="let u">{{ tipo(u) }}{{ u.activa ? '' : ' (dada de baja)' }}</td>
        </ng-container>
        <ng-container matColumnDef="coeficiente">
          <th mat-header-cell *matHeaderCellDef>Coeficiente</th>
          <td mat-cell *matCellDef="let u">{{ u.coeficiente }}</td>
        </ng-container>
        <tr mat-header-row *matHeaderRowDef="columnas"></tr>
        <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
      </table>
      </div>
    }
  `,
})
export class Unidades {
  private readonly api = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);

  protected readonly columnas = ['torre', 'numero', 'tipo', 'coeficiente'];
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly vista = signal<'listado' | 'propietarios'>('listado');
  protected tipo(unidad: Unidad): string {
    return NOMBRE_TIPO_UNIDAD[unidad.tipo];
  }
  protected readonly unidades = signal<Unidad[]>([]);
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
