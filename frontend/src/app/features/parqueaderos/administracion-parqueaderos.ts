import { Component, computed, inject, input } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { SesionService } from '../../core/sesion/sesion.service';
import { AdminAsignaciones } from './admin-asignaciones';
import { AdminPagosDuplicados } from './admin-pagos-duplicados';
import { AdminRecaudo } from './admin-recaudo';
import { AdminReporteOcupacion } from './admin-reporte-ocupacion';
import { AdminSorteo } from './admin-sorteo';

/** Pestañas en orden, para abrir una con `?pestana=`. */
const PESTANAS = ['asignaciones', 'sorteo', 'ocupacion', 'recaudo', 'duplicados'] as const;

/**
 * Gestión de parqueaderos para la administración y los órganos de control. La
 * administración asigna celdas, realiza sorteos y cierra los pagos duplicados; el consejo, la
 * auditoría y la revisoría fiscal consultan en solo lectura.
 */
@Component({
  selector: 'tc-administracion-parqueaderos',
  imports: [
    MatTabsModule,
    AdminAsignaciones,
    AdminSorteo,
    AdminReporteOcupacion,
    AdminRecaudo,
    AdminPagosDuplicados,
  ],
  template: `
    <h1 class="text-2xl">Gestión de parqueaderos</h1>
    @if (!esAdmin()) {
      <p class="tc-aviso max-w-3xl">
        Consulta en solo lectura. Las asignaciones y los sorteos los hace la administración.
      </p>
    }
    <mat-tab-group mat-stretch-tabs="false" [selectedIndex]="indiceInicial()">
      <mat-tab label="Asignaciones">
        <ng-template matTabContent>
          <tc-admin-asignaciones [esAdmin]="esAdmin()" />
        </ng-template>
      </mat-tab>
      <mat-tab label="Sorteo">
        <ng-template matTabContent>
          <tc-admin-sorteo [esAdmin]="esAdmin()" />
        </ng-template>
      </mat-tab>
      <mat-tab label="Reporte de ocupación">
        <ng-template matTabContent>
          <tc-admin-reporte-ocupacion />
        </ng-template>
      </mat-tab>
      <mat-tab label="Recaudo">
        <ng-template matTabContent>
          <tc-admin-recaudo />
        </ng-template>
      </mat-tab>
      <mat-tab label="Pagos duplicados">
        <ng-template matTabContent>
          <tc-admin-pagos-duplicados [esAdmin]="esAdmin()" />
        </ng-template>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class AdministracionParqueaderos {
  /** Pestaña que se abre al entrar (parámetro de la URL; los avisos de duplicados la usan). */
  readonly pestana = input<string | undefined>();

  private readonly sesion = inject(SesionService);
  protected readonly esAdmin = computed(() => this.sesion.roles().has('ADMIN'));
  protected readonly indiceInicial = computed(() =>
    Math.max(0, PESTANAS.indexOf(this.pestana() as (typeof PESTANAS)[number])),
  );
}
