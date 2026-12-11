import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  input,
  signal,
  untracked,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { RouterLink } from '@angular/router';
import { AsambleasApi } from '../../core/api/asambleas-api';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { ErrorApi } from '../../core/api/tipos';
import type { DetalleAsamblea, Unidad } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { EventosService, recargarCon } from '../../core/tiempo-real/eventos.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  CLASE_ESTADO_ASAMBLEA,
  NOMBRE_ESTADO_ASAMBLEA,
  NOMBRE_MODALIDAD,
  NOMBRE_REPRESENTACION,
  NOMBRE_SISTEMA,
  NOMBRE_TIPO_ASAMBLEA,
  formatearPorcentaje,
  proporcion,
} from './etiquetas-asambleas';
import { PanelAsistencia } from './panel-asistencia';
import { PanelEleccionConsejo } from './panel-eleccion-consejo';
import { PanelPoderes } from './panel-poderes';
import { PanelVotaciones } from './panel-votaciones';
import { CampoArchivo } from '../../shared/campo-archivo';

/**
 * Una asamblea: convocatoria y orden del día, quórum en vivo, mis unidades (asistencia y
 * poderes), votaciones con su conteo y, para la administración, la mesa de la reunión.
 */
@Component({
  selector: 'tc-asamblea-detalle',
  imports: [
    CampoArchivo,
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MatTabsModule,
    PanelAsistencia,
    PanelEleccionConsejo,
    PanelPoderes,
    PanelVotaciones,
  ],
  template: `
    <a mat-button routerLink="/asambleas" class="-ml-3">
      <mat-icon aria-hidden="true">arrow_back</mat-icon> Asambleas
    </a>
    @if (cargando() && !detalle()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (detalle(); as d) {
      @let a = d.asamblea;
      <header class="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h1 class="m-0 flex-1 text-2xl">{{ a.titulo }}</h1>
        <span class="tc-pastilla" [class]="claseEstado[a.estado]">{{ estados[a.estado] }}</span>
      </header>
      <p class="tc-secundario mt-1">
        Asamblea {{ tipos[a.tipo].toLowerCase() }}
        @if (a.convocatoria === 'SEGUNDA') {
          de segunda convocatoria
        }
        · {{ a.fechaHora | date: "EEEE d 'de' MMMM 'de' y, h:mm a" }} ·
        {{ modalidades[a.modalidad] }}
      </p>
      @if (a.motivoCancelacion) {
        <p class="tc-alerta">Cancelada: {{ a.motivoCancelacion }}</p>
      }

      <div class="grid gap-4 lg:grid-cols-2">
        <section class="tc-tarjeta m-0" aria-labelledby="titulo-convocatoria">
          <h2 id="titulo-convocatoria" class="tc-titulo-seccion mt-0">Convocatoria</h2>
          <dl class="tc-datos">
            @if (a.lugar) {
              <dt>Lugar</dt>
              <dd>{{ a.lugar }}</dd>
            }
            @if (a.enlaceReunion) {
              <dt>Videollamada</dt>
              <dd>
                <a [href]="a.enlaceReunion" target="_blank" rel="noopener">{{ a.enlaceReunion }}</a>
              </dd>
            }
            <dt>Votación</dt>
            <dd>{{ sistemas[a.sistemaVotacion] }}</dd>
            <dt>Poderes por persona</dt>
            <dd>{{ a.maxPoderes ?? 'Sin límite' }}</dd>
            <dt>Espera para declararla sin quórum</dt>
            <dd data-testid="tolerancia-quorum">
              {{ a.minutosToleranciaQuorum }} minutos después de la hora convocada
            </dd>
            <dt>Retención de poderes escaneados</dt>
            <dd data-testid="retencion-poderes">
              {{ a.aniosRetencionPoderes }} años desde la fecha de la asamblea
            </dd>
            <dt>Convocó</dt>
            <dd>{{ a.convocadaPor }}, {{ a.convocadaEn | date: 'dd/MM/yyyy' }}</dd>
          </dl>
          <h3 class="mb-1 mt-3 text-base font-medium">Orden del día</h3>
          <ol class="m-0 pl-5">
            @for (p of a.ordenDelDia; track $index) {
              <li>{{ p }}</li>
            }
          </ol>
        </section>

        <section class="tc-tarjeta m-0" aria-labelledby="titulo-quorum">
          <h2 id="titulo-quorum" class="tc-titulo-seccion mt-0">Quórum</h2>
          <p class="m-0 text-3xl font-medium" aria-live="polite">
            {{ porcentaje(d.quorum.porcentaje) }}
          </p>
          <p class="tc-secundario m-0 text-sm">
            {{ d.quorum.unidadesPresentes }} de {{ d.quorum.unidadesTotal }} unidades presentes o
            representadas
          </p>
          <div class="tc-barra-quorum" aria-hidden="true">
            <span [style.width.%]="anchoQuorum()"></span>
            <i class="tc-marca-mitad"></i>
          </div>
          <p class="m-0 mt-2 text-sm" role="status">
            @if (a.convocatoria === 'SEGUNDA') {
              Segunda convocatoria: decide con al menos dos propietarios o apoderados distintos ({{
                d.quorum.representantes
              }}
              presentes).
            } @else if (d.quorum.deliberatorio) {
              Hay quórum para deliberar y decidir (más del 50 % del coeficiente).
            } @else {
              Aún no hay quórum: se necesita más del 50 % del coeficiente.
            }
          </p>

          @if (d.misUnidades.length > 0) {
            <h3 class="mb-1 mt-4 text-base font-medium">Tus unidades</h3>
            <ul class="m-0 list-none p-0 text-sm">
              @for (m of d.misUnidades; track m.unidadId) {
                <li class="flex flex-wrap gap-x-2">
                  <span class="font-medium">{{ m.unidad }}</span>
                  <span class="tc-secundario">{{ representaciones[m.representacion] }}</span>
                  @if (m.poderOtorgadoA) {
                    <span>· la representa {{ m.poderOtorgadoA }}</span>
                  } @else if (m.presente) {
                    <span>· presente</span>
                  } @else if (a.estado === 'EN_CURSO') {
                    <span>· sin registrar</span>
                  }
                </li>
              }
            </ul>
            @if (a.estado === 'EN_CURSO' && a.modalidad !== 'PRESENCIAL') {
              <div class="mt-3 flex flex-wrap gap-2">
                @if (porRegistrar()) {
                  <button mat-flat-button type="button" [disabled]="ocupado()" (click)="asistir()">
                    Registrar mi asistencia
                  </button>
                }
                @if (registradoPorMi()) {
                  <button
                    mat-stroked-button
                    type="button"
                    [disabled]="ocupado()"
                    (click)="retirarme()"
                  >
                    Retirarme
                  </button>
                }
              </div>
            }
          }
        </section>
      </div>

      @if (esAdmin()) {
        <div class="mt-4 flex flex-wrap gap-2" role="group" aria-label="Acciones de la asamblea">
          @switch (a.estado) {
            @case ('CONVOCADA') {
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="iniciar()">
                Instalar la reunión
              </button>
              <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">
                Cancelar asamblea
              </button>
            }
            @case ('EN_CURSO') {
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="cerrar()">
                Cerrar asamblea
              </button>
              @if (a.convocatoria === 'PRIMERA' && !d.quorum.deliberatorio) {
                <button mat-button type="button" [disabled]="ocupado()" (click)="sinQuorum()">
                  Declarar sin quórum
                </button>
              }
            }
            @case ('SIN_QUORUM') {
              @if (d.segundaConvocatoriaId) {
                <a mat-stroked-button [routerLink]="['/asambleas', d.segundaConvocatoriaId]"
                  >Ver la segunda reunión</a
                >
              } @else if (a.convocatoria === 'PRIMERA') {
                <a mat-flat-button routerLink="/asambleas" [queryParams]="{ previa: a.id }"
                  >Convocar la segunda reunión</a
                >
              }
            }
            @case ('CERRADA') {
              @if (!a.tieneActa) {
                <tc-campo-archivo
                  etiqueta="Acta firmada"
                  accept="application/pdf"
                  ayuda="Se adjunta al elegirla y no se puede reemplazar."
                  [(archivo)]="actaElegida"
                  (archivoChange)="adjuntarActa($event)"
                />
              }
            }
          }
        </div>
      }
      @if (a.tieneActa) {
        <button mat-stroked-button type="button" class="mt-3" (click)="verActa()">
          <mat-icon aria-hidden="true">description</mat-icon> Ver el acta
        </button>
      }

      <mat-tab-group class="mt-4" mat-stretch-tabs="false" animationDuration="0ms">
        <mat-tab label="Votaciones">
          <div class="pt-4">
            <tc-panel-votaciones [detalle]="d" [esAdmin]="esAdmin()" (cambio)="recargar()" />
          </div>
        </mat-tab>
        @if (
          a.eligeConsejo || (esAdmin() && (a.estado === 'CONVOCADA' || a.estado === 'EN_CURSO'))
        ) {
          <mat-tab label="Elección del consejo">
            <div class="pt-4">
              <tc-panel-eleccion-consejo
                [detalle]="d"
                [esAdmin]="esAdmin()"
                (cambio)="recargar()"
              />
            </div>
          </mat-tab>
        }
        <mat-tab label="Poderes">
          <div class="pt-4">
            <tc-panel-poderes
              [detalle]="d"
              [esAdmin]="esAdmin()"
              [unidades]="unidades()"
              (cambio)="recargar()"
            />
          </div>
        </mat-tab>
        @if (d.esControl && a.estado !== 'CONVOCADA') {
          <mat-tab label="Asistencia">
            <div class="pt-4">
              <tc-panel-asistencia
                [detalle]="d"
                [esAdmin]="esAdmin()"
                [unidades]="unidades()"
                (cambio)="recargar()"
              />
            </div>
          </mat-tab>
        }
      </mat-tab-group>
    }
  `,
  styles: `
    .tc-datos {
      display: grid;
      grid-template-columns: max-content 1fr;
      gap: 0.25rem 1rem;
      margin: 0;
    }

    .tc-datos dt {
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-datos dd {
      margin: 0;
      overflow-wrap: anywhere;
    }

    .tc-barra-quorum {
      position: relative;
      height: 0.75rem;
      margin-top: 0.5rem;
      border-radius: 999px;
      background: var(--mat-sys-surface-container-highest);
    }

    .tc-barra-quorum > span {
      display: block;
      height: 100%;
      border-radius: inherit;
      background: var(--mat-sys-primary);
      transition: width 300ms ease;
    }

    .tc-marca-mitad {
      position: absolute;
      inset-block: -0.25rem;
      left: 50%;
      width: 2px;
      background: var(--mat-sys-on-surface);
    }

    @media (prefers-reduced-motion: reduce) {
      .tc-barra-quorum > span {
        transition: none;
      }
    }
  `,
})
export class AsambleaDetalle {
  readonly asambleaId = input.required<string>();

  private readonly api = inject(AsambleasApi);
  private readonly conjunto = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  protected readonly actaElegida = signal<File | null>(null);

  protected readonly tipos = NOMBRE_TIPO_ASAMBLEA;
  protected readonly estados = NOMBRE_ESTADO_ASAMBLEA;
  protected readonly claseEstado = CLASE_ESTADO_ASAMBLEA;
  protected readonly modalidades = NOMBRE_MODALIDAD;
  protected readonly sistemas = NOMBRE_SISTEMA;
  protected readonly representaciones = NOMBRE_REPRESENTACION;
  protected readonly porcentaje = formatearPorcentaje;

  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly detalle = signal<DetalleAsamblea | null>(null);
  protected readonly unidades = signal<Unidad[]>([]);
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));

  protected readonly anchoQuorum = computed(() => {
    const q = this.detalle()?.quorum;
    return q ? proporcion(q.coeficientePresente, q.coeficienteTotal) : 0;
  });
  protected readonly porRegistrar = computed(() =>
    (this.detalle()?.misUnidades ?? []).some((m) => !m.presente && !m.poderOtorgadoId),
  );
  protected readonly registradoPorMi = computed(() =>
    (this.detalle()?.misUnidades ?? []).some((m) => m.origen === 'APP' && !m.poderOtorgadoId),
  );

  constructor() {
    effect(() => {
      const id = this.asambleaId();
      untracked(() => void this.cargar(id));
    });
    effect(() => {
      if (this.esAdmin()) untracked(() => void this.cargarUnidades());
    });
    recargarCon(inject(EventosService), inject(DestroyRef), () => this.recargar(), 'ASAMBLEA');
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    try {
      this.detalle.set(await this.api.detalle(id));
      this.error.set('');
    } catch (error) {
      this.error.set(
        error instanceof ErrorApi && error.estado === 403
          ? 'Las asambleas son para los propietarios y sus apoderados.'
          : mensajeDeError(error),
      );
    } finally {
      this.cargando.set(false);
    }
  }

  private async cargarUnidades(): Promise<void> {
    try {
      this.unidades.set(await this.conjunto.unidades());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected recargar(): void {
    void this.cargar(this.asambleaId());
  }

  private async ejecutar(accion: () => Promise<unknown>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 4000 });
      this.recargar();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected iniciar(): Promise<void> {
    return this.ejecutar(
      () => this.api.iniciar(this.asambleaId()),
      'Reunión instalada. Se avisó a los propietarios.',
    );
  }

  protected cerrar(): Promise<void> {
    return this.ejecutar(() => this.api.cerrar(this.asambleaId()), 'Asamblea cerrada');
  }

  protected sinQuorum(): Promise<void> {
    return this.ejecutar(
      () => this.api.declararSinQuorum(this.asambleaId()),
      'Quedó la constancia de la asamblea sin quórum',
    );
  }

  protected async cancelar(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Cancelar asamblea',
      etiqueta: 'Motivo',
      descripcion: 'Se avisa a todos los propietarios con este motivo.',
      accion: 'Cancelar asamblea',
    });
    if (motivo) {
      await this.ejecutar(() => this.api.cancelar(this.asambleaId(), motivo), 'Asamblea cancelada');
    }
  }

  protected asistir(): Promise<void> {
    return this.ejecutar(
      () => this.api.registrarMiAsistencia(this.asambleaId()),
      'Asistencia registrada: ya cuentas en el quórum',
    );
  }

  protected retirarme(): Promise<void> {
    return this.ejecutar(() => this.api.retirarme(this.asambleaId()), 'Retiro registrado');
  }

  protected async adjuntarActa(archivo: File | null): Promise<void> {
    if (!archivo) return;
    await this.ejecutar(() => this.api.adjuntarActa(this.asambleaId(), archivo), 'Acta adjunta');
    this.actaElegida.set(null);
  }

  protected async verActa(): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.acta(this.asambleaId())).url);
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
