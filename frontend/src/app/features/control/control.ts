import { Component, computed, inject, input } from '@angular/core';
import { MatTabsModule } from '@angular/material/tabs';
import { SesionService } from '../../core/sesion/sesion.service';
import { AccesosSensibles } from './accesos-sensibles';
import { AlertasControl } from './alertas-control';
import { AuditoresPropietarios } from './auditores-propietarios';
import { Hallazgos } from './hallazgos';

/** Pestañas en el orden en que se muestran; las de control solo las ven sus órganos. */
type Pestana = 'hallazgos' | 'alertas' | 'auditores' | 'accesos';

/**
 * Control y auditoría: hallazgos, alertas automáticas, propietarios auditores y registro de
 * accesos a datos personales. Los propietarios ven su participación y los hallazgos publicados.
 * Los avisos abren la pestaña que corresponde con `?pestana=`.
 */
@Component({
  selector: 'tc-control',
  imports: [MatTabsModule, Hallazgos, AlertasControl, AuditoresPropietarios, AccesosSensibles],
  template: `
    <h1 class="text-2xl">Control y auditoría</h1>
    <mat-tab-group mat-stretch-tabs="false" [selectedIndex]="indiceInicial()">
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
  /** Pestaña que se abre al entrar (parámetro de la URL). */
  readonly pestana = input<string | undefined>();

  private readonly sesion = inject(SesionService);

  protected readonly esControl = computed(() =>
    this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'),
  );
  private readonly visibles = computed<Pestana[]>(() =>
    this.esControl()
      ? ['hallazgos', 'alertas', 'auditores', 'accesos']
      : ['hallazgos', 'auditores'],
  );
  protected readonly indiceInicial = computed(() =>
    Math.max(0, this.visibles().indexOf(this.pestana() as Pestana)),
  );
}
