import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Conjunto } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import { DialogoConjunto } from './dialogo-conjunto';
import { DialogoInvitarAdministrador } from './dialogo-invitar-administrador';

/** SUPER_ADMIN: conjuntos de la plataforma. */
@Component({
  selector: 'tc-conjuntos',
  imports: [
    MatTableModule,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    RouterLink,
    TABLA_FILTRABLE,
    Vacio,
  ],
  template: `
    <header class="tc-encabezado">
      <div class="tc-encabezado-texto">
        <h1 class="tc-titulo-pagina">Conjuntos</h1>
        <p class="tc-lema">
          Administra los conjuntos activos en tuCasa, su suscripción, consejo y administradores.
        </p>
      </div>
      <div class="tc-acciones">
        <button mat-flat-button type="button" (click)="crear()">
          <mat-icon aria-hidden="true">add_business</mat-icon>
          Nuevo conjunto
        </button>
      </div>
    </header>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && !error() && conjuntos().length === 0) {
      <tc-vacio icono="domain">Aún no hay conjuntos registrados.</tc-vacio>
    }
    @if (conjuntos().length > 0) {
      <dl class="tc-kpis" aria-label="Resumen de conjuntos">
        <div class="tc-kpi">
          <dt>Total registrados</dt>
          <dd>{{ conjuntos().length }}</dd>
        </div>
        <div class="tc-kpi">
          <dt>En operación</dt>
          <dd>{{ enOperacion() }}</dd>
        </div>
        <div class="tc-kpi">
          <dt>Configuración inicial</dt>
          <dd>{{ conjuntos().length - enOperacion() }}</dd>
        </div>
      </dl>

      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar conjunto por nombre, NIT o ciudad" />
      <div class="tc-tabla-contenedor" role="region" aria-label="Conjuntos" tabindex="0">
        <table mat-table [dataSource]="tabla.filas()">
          <ng-container matColumnDef="nombre">
            <th mat-header-cell *matHeaderCellDef tcColumna="nombre" [tabla]="tabla">Nombre</th>
            <td mat-cell *matCellDef="let c">
              <div class="flex items-center gap-3 py-1">
                <span class="tc-avatar-sm" aria-hidden="true">{{ iniciales(c.nombre) }}</span>
                <a
                  [routerLink]="['/plataforma/conjuntos', c.id]"
                  class="font-semibold no-underline hover:underline"
                  >{{ c.nombre }}</a
                >
              </div>
            </td>
          </ng-container>
          <ng-container matColumnDef="nit">
            <th mat-header-cell *matHeaderCellDef tcColumna="nit" [tabla]="tabla">NIT</th>
            <td mat-cell *matCellDef="let c" class="tabular-nums">{{ c.nit }}</td>
          </ng-container>
          <ng-container matColumnDef="ciudad">
            <th mat-header-cell *matHeaderCellDef tcColumna="ciudad" [tabla]="tabla">Ciudad</th>
            <td mat-cell *matCellDef="let c">{{ c.ciudad }}</td>
          </ng-container>
          <ng-container matColumnDef="etapa">
            <th mat-header-cell *matHeaderCellDef tcColumna="etapa" [tabla]="tabla">Etapa</th>
            <td mat-cell *matCellDef="let c">
              <span
                class="tc-pastilla tc-estado-punto"
                [class.tc-ok]="c.etapa === 'EN_OPERACION'"
                [class.tc-espera]="c.etapa !== 'EN_OPERACION'"
              >
                {{ nombreEtapa(c) }}
              </span>
            </td>
          </ng-container>
          <ng-container matColumnDef="acciones">
            <th mat-header-cell *matHeaderCellDef><span class="sr-only">Acciones</span></th>
            <td mat-cell *matCellDef="let c" class="whitespace-nowrap">
              <a mat-button [routerLink]="['/plataforma/conjuntos', c.id]">Consejo y actas</a>
              <button mat-button type="button" (click)="invitar(c)">Invitar administrador</button>
            </td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="columnas"></tr>
          <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
        </table>
      </div>
    }
  `,
})
export class Conjuntos implements OnInit {
  private readonly api = inject(PlataformaApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly columnas = ['nombre', 'nit', 'ciudad', 'etapa', 'acciones'];
  protected readonly conjuntos = signal<Conjunto[]>([]);
  protected readonly enOperacion = computed(
    () => this.conjuntos().filter((c) => c.etapa === 'EN_OPERACION').length,
  );
  protected readonly tabla = new FiltroTabla<Conjunto>(this.conjuntos, [
    { clave: 'nombre', titulo: 'Nombre', valor: (c) => c.nombre, filtro: 'texto' },
    { clave: 'nit', titulo: 'NIT', valor: (c) => c.nit, filtro: 'texto' },
    { clave: 'ciudad', titulo: 'Ciudad', valor: (c) => c.ciudad },
    { clave: 'etapa', titulo: 'Etapa', valor: (c) => this.nombreEtapa(c) },
  ]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  protected nombreEtapa(conjunto: Conjunto): string {
    return conjunto.etapa === 'EN_OPERACION' ? 'En operación' : 'Configuración inicial';
  }

  protected iniciales(nombre: string): string {
    const partes = nombre.trim().split(/\s+/).filter(Boolean);
    return partes.length >= 2
      ? `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase()
      : (partes[0]?.slice(0, 2).toUpperCase() ?? 'TC');
  }

  async ngOnInit(): Promise<void> {
    await this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.conjuntos.set(await this.api.conjuntos());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected crear(): void {
    this.dialogo
      .open(DialogoConjunto, { width: '560px' })
      .afterClosed()
      .subscribe((creado) => {
        if (creado) void this.cargar();
      });
  }

  protected invitar(conjunto: Conjunto): void {
    this.dialogo.open(DialogoInvitarAdministrador, { width: '480px', data: conjunto });
  }
}
