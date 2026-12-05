import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { ComercioApi, type NuevoEmprendimiento } from '../../core/api/comercio-api';
import type { CategoriaComercio, Emprendimiento, ReportePublicacion } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { Vacio } from '../../shared/vacio';
import { FormularioEmprendimiento } from './formulario-emprendimiento';
import { type DecisionReporte, ListaReportes } from './lista-reportes';
import { TarjetaEmprendimiento } from './tarjeta-emprendimiento';

/**
 * Emprendimientos del conjunto y del vecindario, sin costo. Los residentes publican y la
 * administración aprueba; el consejo consulta. La sección existe solo si el consejo la encendió.
 */
@Component({
  selector: 'tc-emprendimientos',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MatTabsModule,
    FormularioEmprendimiento,
    ListaReportes,
    TarjetaEmprendimiento,
    Vacio,
  ],
  template: `
    <div class="flex flex-wrap items-center gap-3">
      <h1 class="tc-titulo-pagina m-0 flex-1">Emprendimientos</h1>
      @if (esResidente() && !publicando()) {
        <button mat-flat-button type="button" (click)="publicando.set(true)">
          <mat-icon aria-hidden="true">add</mat-icon> Publicar emprendimiento
        </button>
      }
    </div>
    <p class="tc-secundario mt-2 max-w-3xl">
      Negocios de los vecinos y del barrio, sin costo. Cada publicación la revisa la administración
      antes de que se vea; el contacto es directo con quien lo atiende.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (publicando()) {
      <section class="tc-tarjeta mb-4 max-w-3xl" aria-labelledby="titulo-publicar">
        <h2 id="titulo-publicar" class="tc-titulo-seccion">Publicar emprendimiento</h2>
        <tc-formulario-emprendimiento
          [categorias]="categorias()"
          [ocupado]="ocupado()"
          (enviar)="publicar($event)"
          (cancelar)="publicando.set(false)"
        />
      </section>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Publicados">
        <ng-template matTabContent>
          @if (publicados().length === 0 && !cargando()) {
            <tc-vacio icono="handshake">Todavía no hay emprendimientos publicados.</tc-vacio>
          }
          <ul class="tc-grilla-emprendimientos">
            @for (e of publicados(); track e.id) {
              <li>
                <tc-tarjeta-emprendimiento [emprendimiento]="e">
                  @if (esAdmin()) {
                    <button mat-button type="button" [disabled]="ocupado()" (click)="pausar(e)">
                      Pausar
                    </button>
                  } @else if (!e.propio) {
                    <button mat-button type="button" [disabled]="ocupado()" (click)="reportar(e)">
                      <mat-icon aria-hidden="true">flag</mat-icon> Reportar
                    </button>
                  }
                </tc-tarjeta-emprendimiento>
              </li>
            }
          </ul>
        </ng-template>
      </mat-tab>
      @if (esResidente()) {
        <mat-tab label="Mis publicaciones">
          <ng-template matTabContent>
            @if (mios().length === 0 && !cargando()) {
              <tc-vacio icono="storefront">
                No has publicado emprendimientos. Usa «Publicar emprendimiento».
              </tc-vacio>
            }
            <ul class="tc-grilla-emprendimientos">
              @for (e of mios(); track e.id) {
                <li>
                  <tc-tarjeta-emprendimiento [emprendimiento]="e" [conEstado]="true">
                    @if (e.estado !== 'RETIRADO' && e.estado !== 'RECHAZADO') {
                      <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(e)">
                        Retirar
                      </button>
                    }
                  </tc-tarjeta-emprendimiento>
                </li>
              }
            </ul>
          </ng-template>
        </mat-tab>
      }
      @if (esAdmin()) {
        <mat-tab [label]="'Por revisar (' + porRevisar().length + ')'">
          <ng-template matTabContent>
            @if (porRevisar().length === 0 && !cargando()) {
              <tc-vacio icono="task_alt">No hay publicaciones por revisar.</tc-vacio>
            }
            <ul class="tc-grilla-emprendimientos">
              @for (e of porRevisar(); track e.id) {
                <li>
                  <tc-tarjeta-emprendimiento [emprendimiento]="e" [conEstado]="true">
                    <button
                      mat-flat-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="aprobar(e)"
                    >
                      Aprobar
                    </button>
                    <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(e)">
                      Rechazar
                    </button>
                  </tc-tarjeta-emprendimiento>
                </li>
              }
            </ul>
          </ng-template>
        </mat-tab>
        <mat-tab [label]="'Reportes (' + reportes().length + ')'">
          <ng-template matTabContent>
            <p class="tc-secundario mt-4 max-w-3xl">
              Con varios reportes de vecinos distintos el emprendimiento se pausa solo. Aprobarlo de
              nuevo lo publica y cierra sus reportes.
            </p>
            <tc-lista-reportes
              [reportes]="reportes()"
              [ocupado]="ocupado()"
              (decidir)="atender($event)"
            />
          </ng-template>
        </mat-tab>
      }
    </mat-tab-group>
  `,
  styles: `
    .tc-grilla-emprendimientos {
      display: grid;
      gap: 0.75rem;
      max-width: 64rem;
      margin: 1rem 0 0;
      padding: 0;
      list-style: none;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr));
    }
  `,
})
export class Emprendimientos {
  private readonly api = inject(ComercioApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly esResidente = computed(() => this.sesion.tieneRol('RESIDENT'));
  protected readonly categorias = signal<CategoriaComercio[]>([]);
  protected readonly publicados = signal<Emprendimiento[]>([]);
  protected readonly mios = signal<Emprendimiento[]>([]);
  protected readonly porRevisar = signal<Emprendimiento[]>([]);
  protected readonly reportes = signal<ReportePublicacion[]>([]);
  protected readonly publicando = signal(false);
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    const ninguno = Promise.resolve([]);
    try {
      const [categorias, publicados, mios, pendientes, pausados, reportes] = await Promise.all([
        this.api.categorias(),
        this.api.emprendimientos('PUBLICADO'),
        this.esResidente() ? this.api.misEmprendimientos() : ninguno,
        this.esAdmin() ? this.api.emprendimientos('PENDIENTE') : ninguno,
        this.esAdmin() ? this.api.emprendimientos('PAUSADO') : ninguno,
        this.esAdmin() ? this.api.reportes(true) : ninguno,
      ]);
      this.categorias.set(categorias);
      this.publicados.set(publicados);
      this.mios.set(mios);
      this.porRevisar.set([...pendientes, ...pausados]);
      this.reportes.set(reportes);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Ejecuta una acción, avisa el resultado y recarga las listas. */
  private async hacer(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 5000 });
      await this.cargar();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async publicar(datos: NuevoEmprendimiento): Promise<void> {
    const enviado = await this.hacer(
      () => this.api.publicar(datos),
      'Emprendimiento enviado. La administración lo revisa antes de publicarlo.',
    );
    if (enviado) this.publicando.set(false);
  }

  protected async aprobar(e: Emprendimiento): Promise<void> {
    await this.hacer(() => this.api.aprobar(e.id), `«${e.nombre}» quedó publicado.`);
  }

  protected async rechazar(e: Emprendimiento): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar «${e.nombre}»`,
      etiqueta: 'Motivo para el emprendedor',
      accion: 'Rechazar',
    });
    if (motivo !== null)
      await this.hacer(() => this.api.rechazar(e.id, motivo), 'Publicación rechazada.');
  }

  protected async pausar(e: Emprendimiento): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Pausar «${e.nombre}»`,
      etiqueta: 'Motivo para el emprendedor',
      descripcion: 'Deja de verse hasta que la administración lo apruebe de nuevo.',
      accion: 'Pausar',
    });
    if (motivo !== null)
      await this.hacer(() => this.api.pausar(e.id, motivo), 'Publicación pausada.');
  }

  protected async retirar(e: Emprendimiento): Promise<void> {
    await this.hacer(() => this.api.retirar(e.id), 'Publicación retirada.');
  }

  protected async reportar(e: Emprendimiento): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Reportar «${e.nombre}»`,
      etiqueta: 'Qué pasó',
      descripcion: 'El reporte llega a la administración; no se muestra quién lo hizo.',
      accion: 'Reportar',
    });
    if (motivo !== null) {
      await this.hacer(
        () => this.api.reportar('EMPRENDIMIENTO', e.id, motivo),
        'Reporte enviado. Gracias por avisar.',
      );
    }
  }

  protected async atender({ reporte, estado }: DecisionReporte): Promise<void> {
    const respuesta = await pedirTexto(this.dialogo, {
      titulo: estado === 'ATENDIDO' ? 'Atender reporte' : 'Descartar reporte',
      etiqueta: 'Respuesta',
      accion: estado === 'ATENDIDO' ? 'Atender' : 'Descartar',
    });
    if (respuesta !== null) {
      await this.hacer(
        () => this.api.atenderReporte(reporte.id, estado, respuesta),
        'Reporte actualizado.',
      );
    }
  }
}
