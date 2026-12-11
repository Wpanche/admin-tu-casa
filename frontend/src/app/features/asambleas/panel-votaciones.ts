import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AsambleasApi } from '../../core/api/asambleas-api';
import type {
  DetalleAsamblea,
  MayoriaVotacion,
  MiUnidadAsamblea,
  VotacionAsamblea,
} from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import {
  NOMBRE_ESTADO_VOTACION,
  NOMBRE_MAYORIA,
  formatearPeso,
  formatearPorcentaje,
  proporcion,
  puntosDelOrden,
} from './etiquetas-asambleas';

interface PropuestaVoto {
  readonly votacionId: string;
  readonly opcion: number;
  readonly unidadIds: string[];
}

const CLASE_ESTADO: Record<VotacionAsamblea['estado'], string> = {
  PREPARADA: 'tc-info',
  ABIERTA: 'tc-espera',
  CERRADA: 'tc-ok',
};

/**
 * Votaciones de la asamblea: la administración las prepara, las abre (si hay quórum) y las
 * cierra; cada propietario o apoderado presente vota por sus unidades (todas igual o distinto
 * por unidad, siempre con confirmación); la mesa registra el voto de quien registró en el
 * salón. El conteo se ve en vivo.
 */
@Component({
  selector: 'tc-panel-votaciones',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    Vacio,
    VALIDACION,
  ],
  template: `
    @let d = detalle();
    @if (decisiones().length === 0) {
      <tc-vacio icono="how_to_vote">
        @if (esAdmin()) {
          Aún no hay votaciones. Prepara las preguntas del orden del día para abrirlas en la
          reunión.
        } @else {
          Aún no hay votaciones.
        }
      </tc-vacio>
    }
    <ol class="m-0 flex list-none flex-col gap-3 p-0">
      @for (v of decisiones(); track v.id) {
        <li class="tc-tarjeta m-0">
          <div class="flex flex-wrap items-baseline gap-x-3">
            <h3 class="m-0 flex-1 text-base font-medium">{{ v.orden }}. {{ v.enunciado }}</h3>
            <span class="tc-pastilla" [class]="claseEstado[v.estado]">{{
              estadosVotacion[v.estado]
            }}</span>
          </div>
          <p class="tc-secundario m-0 text-sm">
            {{ mayorias[v.mayoria] }}
            @if (v.quorumApertura !== null) {
              · quórum al abrir {{ porcentaje(v.quorumApertura) }}
            }
            @if (v.quorumCierre !== null) {
              · al cerrar {{ porcentaje(v.quorumCierre) }}
            }
          </p>

          @if (v.estado !== 'PREPARADA') {
            <ul
              class="m-0 mt-3 flex list-none flex-col gap-2 p-0"
              [attr.aria-label]="'Conteo de ' + v.enunciado"
            >
              @for (c of v.conteo; track $index) {
                <li>
                  <div class="flex flex-wrap items-baseline gap-x-2 text-sm">
                    <span class="flex-1" [class.font-medium]="v.opcionGanadora === $index">{{
                      c.opcion
                    }}</span>
                    <span class="tc-num"
                      >{{ peso(c.peso) }} · {{ c.unidades }}
                      {{ c.unidades === 1 ? 'unidad' : 'unidades' }}</span
                    >
                  </div>
                  <div class="tc-barra-voto" aria-hidden="true">
                    <span [style.width.%]="ancho(c.peso, v.base)"></span>
                  </div>
                </li>
              }
            </ul>
            <p class="m-0 mt-2 text-sm" role="status">
              {{ v.votosEmitidos }} {{ v.votosEmitidos === 1 ? 'voto' : 'votos' }}.
              @if (v.estado === 'CERRADA') {
                @if (v.sinQuorumAlCierre) {
                  <strong>No se adoptó decisión: no había quórum al cerrar la votación.</strong>
                } @else if (v.decisionAdoptada && v.opcionGanadora !== null) {
                  <strong>Decisión adoptada: {{ v.opciones[v.opcionGanadora] }}.</strong>
                } @else {
                  <strong>No se adoptó decisión</strong>
                  (ninguna opción alcanzó {{ v.mayoria === 'SIMPLE' ? 'más de' : '' }}
                  {{ peso(v.umbral) }}).
                }
              } @else {
                La mayoría exige {{ v.mayoria === 'SIMPLE' ? 'más de' : 'al menos' }}
                {{ peso(v.umbral) }}.
              }
            </p>
          }

          @if (v.estado === 'ABIERTA') {
            @let pendientes = porVotar(v);
            @let p = propuesta();
            @if (p && p.votacionId === v.id) {
              <div
                class="tc-aviso mt-3 flex flex-wrap items-center gap-2"
                role="group"
                [attr.aria-label]="'Confirmar el voto en ' + v.enunciado"
              >
                <span class="flex-1 text-sm"
                  >Vas a votar «{{ v.opciones[p.opcion] }}» por {{ etiquetasDe(p.unidadIds) }}. El
                  voto no se cambia.</span
                >
                <button mat-button type="button" [disabled]="ocupado()" (click)="descartar()">
                  Volver
                </button>
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="confirmar(v)">
                  Confirmar voto
                </button>
              </div>
            } @else if (pendientes.length > 0) {
              @if (porUnidad() === v.id) {
                <ul
                  class="m-0 mt-3 flex list-none flex-col gap-2 p-0"
                  [attr.aria-label]="'Voto por unidad en ' + v.enunciado"
                >
                  @for (m of pendientes; track m.unidadId) {
                    <li class="flex flex-wrap items-center gap-2">
                      <span class="min-w-24 text-sm">{{ m.unidad }}:</span>
                      @for (o of v.opciones; track $index) {
                        <button
                          mat-stroked-button
                          type="button"
                          [disabled]="ocupado()"
                          [attr.aria-label]="o + ' por ' + m.unidad"
                          (click)="proponer(v, $index, [m])"
                        >
                          {{ o }}
                        </button>
                      }
                    </li>
                  }
                </ul>
                <button mat-button type="button" class="mt-1" (click)="porUnidad.set(null)">
                  Votar igual por todas
                </button>
              } @else {
                <div class="mt-3 flex flex-wrap items-center gap-2">
                  <span class="text-sm">Tu voto ({{ etiquetas(pendientes) }}):</span>
                  @for (o of v.opciones; track $index) {
                    <button
                      mat-stroked-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="proponer(v, $index, pendientes)"
                    >
                      {{ o }}
                    </button>
                  }
                  @if (pendientes.length > 1) {
                    <button mat-button type="button" (click)="porUnidad.set(v.id)">
                      Votar distinto por unidad
                    </button>
                  }
                </div>
              }
            } @else if (votadas(v).length > 0) {
              <p class="tc-aviso m-0 mt-3 text-sm">
                Votaste por {{ etiquetasVotadas(v) }}. El voto no se cambia.
              </p>
            }
          }

          @if (esAdmin()) {
            <div class="mt-3 flex flex-wrap justify-end gap-2">
              @if (v.estado === 'PREPARADA' && d.asamblea.estado === 'EN_CURSO') {
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="abrir(v)">
                  Abrir votación
                </button>
              }
              @if (v.estado === 'ABIERTA') {
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="cerrar(v)">
                  Cerrar votación
                </button>
              }
            </div>
            @if (v.estado === 'ABIERTA' && sinVoto(v).length > 0) {
              <form
                class="mt-2 flex flex-wrap gap-x-3"
                [formGroup]="mesa"
                (ngSubmit)="votoMesa(v)"
                [attr.aria-label]="'Voto de la mesa en ' + v.enunciado"
              >
                <mat-form-field class="min-w-40 flex-1">
                  <mat-label>Unidad presente</mat-label>
                  <mat-select formControlName="unidadId">
                    @for (a of sinVoto(v); track a.unidadId) {
                      <mat-option [value]="a.unidadId">{{ a.unidad }}</mat-option>
                    }
                  </mat-select>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field class="min-w-40 flex-1">
                  <mat-label>Opción</mat-label>
                  <mat-select formControlName="opcion">
                    @for (o of v.opciones; track $index) {
                      <mat-option [value]="$index">{{ o }}</mat-option>
                    }
                  </mat-select>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <button mat-stroked-button type="submit" [disabled]="ocupado()">
                  Registrar voto
                </button>
              </form>
            }
          }
        </li>
      }
    </ol>

    @if (esAdmin() && (d.asamblea.estado === 'CONVOCADA' || d.asamblea.estado === 'EN_CURSO')) {
      <section class="mt-4 max-w-3xl" aria-labelledby="titulo-nueva-votacion">
        <h3 id="titulo-nueva-votacion" class="tc-titulo-seccion">Preparar una votación</h3>
        <form [formGroup]="nueva" (ngSubmit)="crear()" class="flex flex-col">
          <mat-form-field>
            <mat-label>Pregunta</mat-label>
            <input matInput formControlName="enunciado" maxlength="500" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Opciones</mat-label>
              <textarea matInput formControlName="opciones" rows="3"></textarea>
              <mat-hint>Una por línea, de 2 a 10</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Mayoría</mat-label>
              <mat-select formControlName="mayoria">
                @for (m of opcionesMayoria; track m[0]) {
                  <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
                }
              </mat-select>
              <mat-hint
                >La calificada aplica a reformas del reglamento y otras del art. 46</mat-hint
              >
            </mat-form-field>
          </div>
          <div class="mt-2 flex justify-end">
            <button mat-flat-button type="submit" [disabled]="ocupado()">Preparar votación</button>
          </div>
        </form>
      </section>
    }
  `,
  styles: `
    .tc-barra-voto {
      height: 0.5rem;
      margin-top: 0.25rem;
      border-radius: 999px;
      background: var(--mat-sys-surface-container-highest);
      overflow: hidden;
    }

    .tc-barra-voto > span {
      display: block;
      height: 100%;
      border-radius: inherit;
      background: var(--mat-sys-primary);
    }
  `,
})
export class PanelVotaciones {
  readonly detalle = input.required<DetalleAsamblea>();
  readonly esAdmin = input(false);
  readonly cambio = output<void>();

  private readonly api = inject(AsambleasApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly claseEstado = CLASE_ESTADO;
  protected readonly estadosVotacion = NOMBRE_ESTADO_VOTACION;
  protected readonly mayorias = NOMBRE_MAYORIA;
  protected readonly opcionesMayoria = Object.entries(NOMBRE_MAYORIA) as [
    MayoriaVotacion,
    string,
  ][];
  protected readonly porcentaje = formatearPorcentaje;
  protected readonly ocupado = signal(false);
  /** Voto elegido que espera confirmación (opción y unidades por las que se vota). */
  protected readonly propuesta = signal<PropuestaVoto | null>(null);
  /** Votación en la que el usuario vota distinto por cada unidad. */
  protected readonly porUnidad = signal<string | null>(null);

  private readonly sistema = computed(() => this.detalle().asamblea.sistemaVotacion);
  /** La elección del consejo tiene su propia pestaña. */
  protected readonly decisiones = computed(() =>
    this.detalle().votaciones.filter((v) => v.tipo !== 'ELECCION_CONSEJO'),
  );
  /** Mis unidades presentes que no di en poder: con ellas voto. */
  private readonly misPresentes = computed(() =>
    this.detalle().misUnidades.filter((m) => m.presente && !m.poderOtorgadoId),
  );

  protected readonly nueva = this.fb.group({
    enunciado: ['', [Validators.required, Validators.maxLength(500)]],
    opciones: ['Sí\nNo', Validators.required],
    mayoria: ['SIMPLE' as MayoriaVotacion],
  });

  protected readonly mesa = this.fb.group({
    unidadId: ['', Validators.required],
    opcion: [null as number | null, Validators.required],
  });

  protected peso(valor: number): string {
    return formatearPeso(valor, this.sistema());
  }

  protected ancho(valor: number, base: number): number {
    return proporcion(valor, base);
  }

  protected porVotar(v: VotacionAsamblea): MiUnidadAsamblea[] {
    return this.misPresentes().filter((m) => v.misVotos[m.unidadId] === undefined);
  }

  protected votadas(v: VotacionAsamblea): MiUnidadAsamblea[] {
    return this.detalle().misUnidades.filter((m) => v.misVotos[m.unidadId] !== undefined);
  }

  protected etiquetas(unidades: MiUnidadAsamblea[]): string {
    return unidades.map((m) => m.unidad).join(', ');
  }

  protected etiquetasVotadas(v: VotacionAsamblea): string {
    return this.votadas(v)
      .map((m) => `${m.unidad}: ${v.opciones[v.misVotos[m.unidadId]]}`)
      .join(', ');
  }

  protected etiquetasDe(unidadIds: string[]): string {
    const ids = new Set(unidadIds);
    return this.etiquetas(this.misPresentes().filter((m) => ids.has(m.unidadId)));
  }

  /**
   * Unidades presentes sin voto en esta votación que registró la mesa en el salón. Quien
   * asiste desde la app vota desde la app: la mesa no vota por esa unidad.
   */
  protected sinVoto(v: VotacionAsamblea): { unidadId: string; unidad: string }[] {
    const votaron = new Set(
      this.detalle()
        .votos.filter((x) => x.votacionId === v.id)
        .map((x) => x.unidadId),
    );
    return this.detalle()
      .asistencias.filter(
        (a) => a.retiroEn === null && a.origen === 'MESA' && !votaron.has(a.unidadId),
      )
      .map((a) => ({ unidadId: a.unidadId, unidad: a.unidad }));
  }

  private async ejecutar(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 4000 });
      this.cambio.emit();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async crear(): Promise<void> {
    if (this.nueva.invalid) return;
    const v = this.nueva.getRawValue();
    const listo = await this.ejecutar(
      () =>
        this.api.crearVotacion(this.detalle().asamblea.id, {
          enunciado: v.enunciado.trim(),
          opciones: puntosDelOrden(v.opciones),
          mayoria: v.mayoria,
        }),
      'Votación preparada',
    );
    if (listo) this.nueva.reset({ enunciado: '', opciones: 'Sí\nNo', mayoria: 'SIMPLE' });
  }

  protected abrir(v: VotacionAsamblea): Promise<boolean> {
    return this.ejecutar(
      () => this.api.abrirVotacion(this.detalle().asamblea.id, v.id),
      'Votación abierta',
    );
  }

  protected cerrar(v: VotacionAsamblea): Promise<boolean> {
    return this.ejecutar(
      () => this.api.cerrarVotacion(this.detalle().asamblea.id, v.id),
      'Votación cerrada',
    );
  }

  /** Elegir una opción no vota: primero se confirma por cuáles unidades. */
  protected proponer(v: VotacionAsamblea, opcion: number, unidades: MiUnidadAsamblea[]): void {
    this.propuesta.set({ votacionId: v.id, opcion, unidadIds: unidades.map((m) => m.unidadId) });
  }

  protected descartar(): void {
    this.propuesta.set(null);
  }

  protected async confirmar(v: VotacionAsamblea): Promise<void> {
    const p = this.propuesta();
    if (!p || p.votacionId !== v.id) return;
    const listo = await this.ejecutar(
      () => this.api.votar(this.detalle().asamblea.id, v.id, p.opcion, p.unidadIds),
      `Voto registrado: ${v.opciones[p.opcion]}`,
    );
    if (listo) this.propuesta.set(null);
  }

  protected async votoMesa(v: VotacionAsamblea): Promise<void> {
    if (this.mesa.invalid) return;
    const { unidadId, opcion } = this.mesa.getRawValue();
    if (opcion === null) return;
    const listo = await this.ejecutar(
      () => this.api.registrarVotoMesa(this.detalle().asamblea.id, v.id, unidadId, opcion),
      'Voto de la mesa registrado',
    );
    if (listo) this.mesa.reset({ unidadId: '', opcion: null });
  }
}
