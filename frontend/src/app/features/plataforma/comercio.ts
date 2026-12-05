import { Component, inject, OnInit, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { PlataformaComercioApi } from '../../core/api/comercio-api';
import type {
  CategoriaComercio,
  PlanPublicidad,
  ReportePublicacion,
  Tienda,
  UbicacionConjunto,
} from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { type DecisionReporte, ListaReportes } from '../comercio/lista-reportes';
import { CategoriasPlataforma } from './comercio/categorias-plataforma';
import { PlanesPlataforma } from './comercio/planes-plataforma';
import { TiendasPlataforma } from './comercio/tiendas-plataforma';
import { UbicacionesPlataforma } from './comercio/ubicaciones-plataforma';

/**
 * SUPER_ADMIN: comercio vecinal. Tiendas cercanas con sus pautas pagadas a tuCasa, planes de
 * publicidad, categorías, ubicación de los conjuntos y reportes de la comunidad sobre tiendas.
 */
@Component({
  selector: 'tc-comercio-plataforma',
  imports: [
    MatProgressBarModule,
    MatTabsModule,
    CategoriasPlataforma,
    ListaReportes,
    PlanesPlataforma,
    TiendasPlataforma,
    UbicacionesPlataforma,
  ],
  template: `
    <h1 class="tc-titulo-pagina">Comercio vecinal</h1>
    <p class="tc-secundario mt-2 max-w-3xl">
      Las tiendas pagan a tuCasa por aparecer en los conjuntos dentro del radio de su plan. Cada
      conjunto puede bloquear tiendas, y sus residentes pueden ocultar la tarjeta de publicidad.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Tiendas">
        <ng-template matTabContent>
          <tc-tiendas-plataforma
            [tiendas]="tiendas()"
            [categorias]="categoriasActivas()"
            [planes]="planes()"
            (cambio)="cargar()"
          />
        </ng-template>
      </mat-tab>
      <mat-tab label="Planes">
        <ng-template matTabContent>
          <tc-planes-plataforma [planes]="planes()" (cambio)="cargar()" />
        </ng-template>
      </mat-tab>
      <mat-tab label="Categorías">
        <ng-template matTabContent>
          <tc-categorias-plataforma [categorias]="categorias()" (cambio)="cargar()" />
        </ng-template>
      </mat-tab>
      <mat-tab label="Ubicación de conjuntos">
        <ng-template matTabContent>
          <tc-ubicaciones-plataforma [ubicaciones]="ubicaciones()" (cambio)="cargar()" />
        </ng-template>
      </mat-tab>
      <mat-tab [label]="'Reportes (' + reportes().length + ')'">
        <ng-template matTabContent>
          <div class="pt-4">
            <tc-lista-reportes
              [reportes]="reportes()"
              [ocupado]="ocupado()"
              (decidir)="atender($event)"
            />
          </div>
        </ng-template>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class ComercioPlataforma implements OnInit {
  private readonly api = inject(PlataformaComercioApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly tiendas = signal<Tienda[]>([]);
  protected readonly categorias = signal<CategoriaComercio[]>([]);
  protected readonly categoriasActivas = signal<CategoriaComercio[]>([]);
  protected readonly planes = signal<PlanPublicidad[]>([]);
  protected readonly ubicaciones = signal<UbicacionConjunto[]>([]);
  protected readonly reportes = signal<ReportePublicacion[]>([]);
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  ngOnInit(): void {
    void this.cargar();
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [tiendas, categorias, planes, ubicaciones, reportes] = await Promise.all([
        this.api.tiendas(),
        this.api.categorias(),
        this.api.planes(),
        this.api.ubicaciones(),
        this.api.reportes(true),
      ]);
      this.tiendas.set(tiendas);
      this.categorias.set(categorias);
      this.categoriasActivas.set(categorias.filter((c) => c.activa));
      this.planes.set(planes);
      this.ubicaciones.set(ubicaciones);
      this.reportes.set(reportes);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async atender({ reporte, estado }: DecisionReporte): Promise<void> {
    const respuesta = await pedirTexto(this.dialogo, {
      titulo: estado === 'ATENDIDO' ? 'Atender reporte' : 'Descartar reporte',
      etiqueta: 'Respuesta',
      descripcion:
        estado === 'ATENDIDO'
          ? 'Si la queja procede, suspende la tienda desde «Tiendas».'
          : undefined,
      accion: estado === 'ATENDIDO' ? 'Atender' : 'Descartar',
    });
    if (respuesta === null) return;
    this.ocupado.set(true);
    try {
      await this.api.atenderReporte(reporte.id, estado, respuesta);
      this.aviso.open('Reporte actualizado.', 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
