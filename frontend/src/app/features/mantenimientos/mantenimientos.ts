import { Component, effect, inject, signal, untracked } from '@angular/core';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { GestionApi } from '../../core/api/gestion-api';
import type {
  ActivoMantenimiento,
  Contrato,
  PlanMantenimiento,
  Poliza,
  Proveedor,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { Contratos, Polizas } from './contratos-polizas';
import { Planes } from './planes';
import { Proveedores } from './proveedores';

/** Mantenimientos, proveedores, contratos y pólizas. La administración edita; los órganos de control consultan. */
@Component({
  selector: 'tc-mantenimientos',
  imports: [MatProgressBarModule, MatTabsModule, Planes, Proveedores, Contratos, Polizas],
  template: `
    <h1 class="text-2xl">Mantenimientos y contratos</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Mantenimientos">
        <tc-planes
          [activos]="activos()"
          [planes]="planes()"
          [proveedores]="proveedores()"
          (cambio)="cargar()"
        />
      </mat-tab>
      <mat-tab label="Proveedores">
        <tc-proveedores [proveedores]="proveedores()" (cambio)="cargar()" />
      </mat-tab>
      <mat-tab label="Contratos">
        <tc-contratos [contratos]="contratos()" [proveedores]="proveedores()" (cambio)="cargar()" />
      </mat-tab>
      <mat-tab label="Pólizas">
        <tc-polizas [polizas]="polizas()" (cambio)="cargar()" />
      </mat-tab>
    </mat-tab-group>
  `,
})
export class Mantenimientos {
  private readonly api = inject(GestionApi);
  private readonly sesion = inject(SesionService);

  protected readonly activos = signal<ActivoMantenimiento[]>([]);
  protected readonly planes = signal<PlanMantenimiento[]>([]);
  protected readonly proveedores = signal<Proveedor[]>([]);
  protected readonly contratos = signal<Contrato[]>([]);
  protected readonly polizas = signal<Poliza[]>([]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [activos, planes, proveedores, contratos, polizas] = await Promise.all([
        this.api.activos(),
        this.api.planes(),
        this.api.proveedores(),
        this.api.contratos(),
        this.api.polizas(),
      ]);
      this.activos.set(activos);
      this.planes.set(planes);
      this.proveedores.set(proveedores);
      this.contratos.set(contratos);
      this.polizas.set(polizas);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
