import { Component, computed, inject } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { SesionService } from '../../core/sesion/sesion.service';
import { AdminAsignaciones } from './admin-asignaciones';
import { AdminRecaudo } from './admin-recaudo';
import { AdminReporteOcupacion } from './admin-reporte-ocupacion';
import { AdminSorteo } from './admin-sorteo';

/**
 * Gestión de parqueaderos para la administración y los órganos de control. La
 * administración asigna celdas y realiza sorteos; el consejo, la auditoría y la
 * revisoría fiscal consultan en solo lectura.
 */
@Component({
  selector: 'tc-administracion-parqueaderos',
  imports: [MatTabsModule, AdminAsignaciones, AdminSorteo, AdminReporteOcupacion, AdminRecaudo],
  template: `
    <h1 class="text-2xl">Gestión de parqueaderos</h1>
    @if (!esAdmin()) {
      <p class="tc-aviso max-w-3xl">
        Consulta en solo lectura. Las asignaciones y los sorteos los hace la administración.
      </p>
    }
    <mat-tab-group mat-stretch-tabs="false">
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
    </mat-tab-group>
  `,
})
export class AdministracionParqueaderos {
  private readonly sesion = inject(SesionService);
  protected readonly esAdmin = computed(() => this.sesion.roles().has('ADMIN'));
}
