import { Component, computed, inject } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { SesionService } from '../../core/sesion/sesion.service';
import { AccesosSensibles } from './accesos-sensibles';
import { AlertasControl } from './alertas-control';
import { AuditoresPropietarios } from './auditores-propietarios';
import { Hallazgos } from './hallazgos';

/**
 * Control y auditoría: hallazgos, alertas automáticas, propietarios auditores y registro de
 * accesos a datos personales. Los propietarios ven su participación y los hallazgos publicados.
 */
@Component({
  selector: 'tc-control',
  imports: [MatTabsModule, Hallazgos, AlertasControl, AuditoresPropietarios, AccesosSensibles],
  template: `
    <h1 class="text-2xl">Control y auditoría</h1>
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Hallazgos"><tc-hallazgos /></mat-tab>
      @if (esControl()) {
        <mat-tab label="Alertas"><tc-alertas-control /></mat-tab>
      }
      <mat-tab label="Propietarios auditores"><tc-auditores-propietarios /></mat-tab>
      @if (esControl()) {
        <mat-tab label="Accesos a datos personales"><tc-accesos-sensibles /></mat-tab>
      }
    </mat-tab-group>
  `,
})
export class Control {
  private readonly sesion = inject(SesionService);

  protected readonly esControl = computed(() =>
    this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'),
  );
}
