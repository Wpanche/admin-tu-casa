import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Conjunto } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { DialogoConjunto } from './dialogo-conjunto';
import { DialogoInvitarAdministrador } from './dialogo-invitar-administrador';

/** SUPER_ADMIN: conjuntos de la plataforma. */
@Component({
  selector: 'tc-conjuntos',
  imports: [MatTableModule, MatButtonModule, MatProgressBarModule, RouterLink, TABLA_FILTRABLE],
  template: `
    <div class="flex items-center justify-between gap-2">
      <h1 class="text-2xl">Conjuntos</h1>
      <button mat-flat-button type="button" (click)="crear()">Nuevo conjunto</button>
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && !error() && conjuntos().length === 0) {
      <p>Aún no hay conjuntos registrados.</p>
    }
    @if (conjuntos().length > 0) {
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar conjunto por nombre, NIT o ciudad" />
      <div class="tc-tabla-contenedor" role="region" aria-label="Conjuntos" tabindex="0">
      <table mat-table [dataSource]="tabla.filas()">
        <ng-container matColumnDef="nombre">
          <th mat-header-cell *matHeaderCellDef tcColumna="nombre" [tabla]="tabla">Nombre</th>
          <td mat-cell *matCellDef="let c">{{ c.nombre }}</td>
        </ng-container>
        <ng-container matColumnDef="nit">
          <th mat-header-cell *matHeaderCellDef tcColumna="nit" [tabla]="tabla">NIT</th>
          <td mat-cell *matCellDef="let c">{{ c.nit }}</td>
        </ng-container>
        <ng-container matColumnDef="ciudad">
          <th mat-header-cell *matHeaderCellDef tcColumna="ciudad" [tabla]="tabla">Ciudad</th>
          <td mat-cell *matCellDef="let c">{{ c.ciudad }}</td>
        </ng-container>
        <ng-container matColumnDef="etapa">
          <th mat-header-cell *matHeaderCellDef tcColumna="etapa" [tabla]="tabla">Etapa</th>
          <td mat-cell *matCellDef="let c">{{ nombreEtapa(c) }}</td>
        </ng-container>
        <ng-container matColumnDef="acciones">
          <th mat-header-cell *matHeaderCellDef><span class="sr-only">Acciones</span></th>
          <td mat-cell *matCellDef="let c">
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
