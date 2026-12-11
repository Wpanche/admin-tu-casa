import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  DestroyRef,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTableModule } from '@angular/material/table';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Solicitud, TipoUnidad } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_SOLICITUD,
  NOMBRE_SECCION,
  NOMBRE_TIPO_SOLICITUD,
  valorLegible,
} from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { tiempoRestante } from '../../shared/tiempo-restante';
import {
  contieneTexto,
  presentarConfiguracion,
  type SeccionPresentada,
} from './presentacion-configuracion';

type Cambio = Solicitud['cambios'][number];

/** Parámetro interno que cambia al pasar a operación; se explica arriba, no en la lista. */
const ETAPA = 'conjunto.etapa';

/**
 * Una solicitud de cambio: qué se vota, los votos del consejo con las acciones arriba y, debajo,
 * el antes y el después; el paso a operación muestra la configuración agrupada por sección.
 */
@Component({
  selector: 'tc-detalle-solicitud',
  imports: [
    DatePipe,
    MatCardModule,
    MatTableModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    TABLA_FILTRABLE,
  ],
  styles: `
    :host {
      display: block;
      min-width: 0;
    }
    .tc-solicitud-cabecera {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
    }
    .tc-cronometro {
      display: inline-flex;
      align-items: center;
      padding: 0.5rem 1rem;
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-cronometro-urgente {
      background: var(--mat-sys-error-container);
      color: var(--mat-sys-on-error-container);
    }
    .tc-cronometro-etiqueta {
      font: var(--mat-sys-label-medium);
    }
    .tc-cronometro-valor {
      font: var(--mat-sys-title-large);
      font-variant-numeric: tabular-nums;
    }
    .tc-solicitud-titulo {
      margin: 0;
      font: var(--mat-sys-title-large);
      text-wrap: pretty;
    }
    .tc-votos {
      margin-top: 1rem;
      padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-surface-container-low);
    }
    .tc-votos h4,
    .tc-revision h4 {
      margin: 0 0 0.5rem;
      font: var(--mat-sys-title-medium);
    }
    .tc-votos-cabecera {
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      justify-content: space-between;
      gap: 0.25rem 1rem;
    }
    .tc-votos-cabecera h4 {
      margin: 0;
    }
    .tc-avance {
      height: 0.375rem;
      margin: 0.5rem 0 0.75rem;
      overflow: hidden;
      border-radius: 999px;
      background: var(--mat-sys-surface-container-highest);
    }
    .tc-avance span {
      display: block;
      height: 100%;
      border-radius: inherit;
      background: var(--mat-sys-primary);
    }
    .tc-lista-votos {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(20rem, 1fr));
      column-gap: 2rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-lista-votos li {
      display: grid;
      grid-template-columns: auto minmax(0, 1fr) auto;
      align-items: center;
      gap: 0.75rem;
      padding: 0.5rem 0;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-iniciales {
      display: grid;
      place-items: center;
      width: 2rem;
      height: 2rem;
      border-radius: 50%;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
      font: var(--mat-sys-label-medium);
    }
    .tc-voto-nombre {
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .tc-acciones {
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 0.5rem;
      margin-top: 1rem;
    }
    .tc-revision {
      margin-top: 1.5rem;
    }
    .tc-grupo {
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-grupo summary {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      min-height: 3rem;
      padding: 0.5rem 0.25rem;
      font: var(--mat-sys-title-small);
      cursor: pointer;
    }
    .tc-grupo summary::-webkit-details-marker {
      display: none;
    }
    .tc-grupo summary {
      list-style: none;
    }
    .tc-flecha {
      transition: transform 150ms ease-out;
    }
    .tc-grupo[open] .tc-flecha {
      transform: rotate(180deg);
    }
    @media (prefers-reduced-motion: reduce) {
      .tc-flecha {
        transition: none;
      }
    }
    .tc-grupo summary:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    .tc-datos {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(18rem, 1fr));
      gap: 0.75rem 1.5rem;
      margin: 0;
      padding: 0.25rem 0.25rem 1rem;
    }
    .tc-datos dt {
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-grupo-fichas {
      padding: 0.25rem 0.25rem 1rem;
    }
    .tc-titulo-fichas {
      margin: 0.5rem 0;
      font: var(--mat-sys-title-small);
    }
    .tc-resumen-fichas {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem 2rem;
      margin: 0 0 0.75rem;
    }
    .tc-resumen-fichas dt,
    .tc-ficha-datos dt {
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-resumen-fichas dd {
      margin: 0;
      font: var(--mat-sys-title-medium);
      font-variant-numeric: tabular-nums;
    }
    .tc-fichas {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(18rem, 1fr));
      gap: 0.75rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-fichas-compactas {
      grid-template-columns: repeat(auto-fill, minmax(10rem, 1fr));
      gap: 0.5rem;
    }
    .tc-ficha {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      padding: 0.75rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-surface-container-lowest);
    }
    .tc-ficha-icono {
      flex: none;
      width: 1.25rem;
      height: 1.25rem;
      font-size: 1.25rem;
      color: var(--mat-sys-primary);
    }
    .tc-ficha-titulo {
      flex: 1 0 auto;
      font: var(--mat-sys-title-small);
      overflow-wrap: anywhere;
    }
    .tc-ficha-cifra {
      font: var(--mat-sys-title-large);
      font-variant-numeric: tabular-nums;
    }
    .tc-ficha-datos {
      display: grid;
      gap: 0.5rem;
      margin: 0.25rem 0 0;
    }
    .tc-ficha-datos dd {
      margin: 0;
    }
    .tc-datos dd {
      margin: 0;
      overflow-wrap: anywhere;
    }
  `,
  template: `
    @let s = solicitud();
    <mat-card appearance="outlined">
      <mat-card-content>
        <header class="tc-solicitud-cabecera">
          <div class="flex flex-wrap items-center gap-2">
            <span class="tc-pastilla" [class]="claseEstado()">{{ estados[s.estado] }}</span>
            <span class="tc-secundario text-sm">{{ tipos[s.tipo] }}</span>
          </div>
          <h3 class="tc-solicitud-titulo">{{ s.motivo }}</h3>
          @if (s.estado === 'PENDIENTE' && s.expiraEn) {
            <div
              class="tc-cronometro mb-1 mt-2 gap-3 self-start"
              [class.tc-cronometro-urgente]="urgente()"
              role="timer"
              [attr.aria-label]="'Tiempo para votar: ' + restante()"
            >
              <mat-icon aria-hidden="true">timer</mat-icon>
              <span class="grid">
                <span class="tc-cronometro-etiqueta">Tiempo para votar</span>
                <span class="tc-cronometro-valor">{{ restante() }}</span>
              </span>
            </div>
          }
          <p class="tc-secundario m-0 text-sm">
            Propuesta por {{ s.propuestaPorNombre }} el
            {{ s.creadaEn | date: "d 'de' MMMM, h:mm a" }}
            @if (s.estado === 'PENDIENTE' && s.expiraEn) {
              · vence el {{ s.expiraEn | date: "d 'de' MMMM, h:mm a" }}
            }
          </p>
        </header>

        @if (s.motivoResolucion) {
          <p class="tc-aviso mt-3 mb-0" role="note">{{ s.motivoResolucion }}</p>
        }

        @if (esPasoAOperacion()) {
          <div class="tc-nota mt-3">
            <mat-icon aria-hidden="true">flag</mat-icon>
            <p class="m-0">
              Si todos los consejeros aprueban, el conjunto pasa de
              <strong>configuración inicial</strong> a <strong>operación</strong>: desde entonces
              cada cambio de configuración necesita el voto del consejo. Abajo está cómo queda
              configurado ({{ datos().length }} datos en {{ presentadas().length }} secciones).
            </p>
          </div>
        }

        @if (s.aprobadores.length > 0) {
          <section class="tc-votos" aria-labelledby="votos-solicitud">
            <div class="tc-votos-cabecera">
              <h4 id="votos-solicitud">Votos del consejo</h4>
              <span class="tc-secundario text-sm">
                {{ aprobaron() }} de {{ s.aprobadores.length }} aprobaron
                @if (s.estado === 'PENDIENTE') {
                  · se necesita la aprobación de todos
                }
              </span>
            </div>
            <div
              class="tc-avance"
              role="progressbar"
              aria-label="Consejeros que aprobaron"
              [attr.aria-valuenow]="aprobaron()"
              aria-valuemin="0"
              [attr.aria-valuemax]="s.aprobadores.length"
            >
              <span [style.width.%]="(aprobaron() / s.aprobadores.length) * 100"></span>
            </div>
            <ul class="tc-lista-votos">
              @for (a of s.aprobadores; track a.usuarioId) {
                <li>
                  <span class="tc-iniciales" aria-hidden="true">{{ iniciales(a.nombre) }}</span>
                  <span class="tc-voto-nombre">
                    {{ a.nombre }}
                    @if (a.usuarioId === usuarioId()) {
                      <span class="tc-secundario text-sm">(tú)</span>
                    }
                    @if (a.votadoEn) {
                      <span class="tc-secundario block text-sm">{{
                        a.votadoEn | date: "d 'de' MMMM, h:mm a"
                      }}</span>
                    }
                    @if (a.voto === 'RECHAZADA' && a.comentario) {
                      <span class="block text-sm">“{{ a.comentario }}”</span>
                    }
                  </span>
                  @if (a.voto === 'APROBADA') {
                    <span class="tc-pastilla tc-ok">Aprobó</span>
                  } @else if (a.voto === 'RECHAZADA') {
                    <span class="tc-pastilla tc-mal">Rechazó</span>
                  } @else {
                    <span class="tc-pastilla">Pendiente</span>
                  }
                </li>
              }
            </ul>
            @if (error()) {
              <p class="tc-error" role="alert">{{ error() }}</p>
            }
            @if (puedeVotar() || puedeCancelar()) {
              <div class="tc-acciones">
                @if (puedeCancelar()) {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">
                    Cancelar solicitud
                  </button>
                }
                @if (puedeVotar()) {
                  <button
                    mat-stroked-button
                    type="button"
                    [disabled]="ocupado()"
                    (click)="rechazar()"
                  >
                    Rechazar
                  </button>
                  <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aprobar()">
                    Aprobar
                  </button>
                }
              </div>
            }
          </section>
        } @else {
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          @if (puedeCancelar()) {
            <div class="tc-acciones">
              <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">
                Cancelar solicitud
              </button>
            </div>
          }
        }

        @if (esPasoAOperacion()) {
          <section class="tc-revision" aria-labelledby="revision-solicitud">
            <h4 id="revision-solicitud">Configuración que se aprueba</h4>
            <mat-form-field class="w-full max-w-md" subscriptSizing="dynamic">
              <mat-label>Buscar un dato</mat-label>
              <mat-icon matIconPrefix aria-hidden="true">search</mat-icon>
              <input matInput [value]="busqueda()" (input)="buscar($event)" />
            </mat-form-field>
            @for (g of secciones(); track g.seccion) {
              <details class="tc-grupo" [open]="busqueda() !== ''">
                <summary>
                  <mat-icon class="tc-flecha" aria-hidden="true">expand_more</mat-icon>
                  <span class="flex-1">{{ g.nombre }}</span>
                  <span class="tc-secundario text-sm font-normal"
                    >{{ g.total }} {{ g.total === 1 ? 'dato' : 'datos' }}</span
                  >
                </summary>
                @if (g.datos.length > 0) {
                  <dl class="tc-datos">
                    @for (d of g.datos; track $index) {
                      <div>
                        <dt>{{ d.etiqueta }}</dt>
                        <dd>{{ d.valor }}</dd>
                      </div>
                    }
                  </dl>
                }
                @for (grupo of g.grupos; track grupo.titulo) {
                  <div class="tc-grupo-fichas">
                    <h5 class="tc-titulo-fichas">{{ grupo.titulo }}</h5>
                    @if (grupo.resumen.length > 0) {
                      <dl class="tc-resumen-fichas">
                        @for (r of grupo.resumen; track r.etiqueta) {
                          <div>
                            <dt>{{ r.etiqueta }}</dt>
                            <dd>{{ r.valor }}</dd>
                          </div>
                        }
                      </dl>
                    }
                    <ul class="tc-fichas" [class.tc-fichas-compactas]="grupo.compactas">
                      @for (f of grupo.fichas; track f.clave) {
                        <li class="tc-ficha">
                          <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                            @if (f.icono) {
                              <mat-icon class="tc-ficha-icono" aria-hidden="true">{{
                                f.icono
                              }}</mat-icon>
                            }
                            <span class="tc-ficha-titulo"
                              >{{ f.titulo }}
                              @if (f.tipo) {
                                <span class="sr-only">({{ f.tipo }})</span>
                              }
                            </span>
                            @for (p of f.pastillas; track p.texto) {
                              <span class="tc-pastilla" [class]="'tc-pastilla ' + p.clase">{{
                                p.texto
                              }}</span>
                            }
                          </div>
                          @if (f.destacado) {
                            <span class="tc-ficha-cifra">{{ f.destacado }}</span>
                          }
                          @if (f.subtitulo) {
                            <span class="tc-secundario text-sm">{{ f.subtitulo }}</span>
                          }
                          @if (f.datos.length > 0) {
                            <dl class="tc-ficha-datos">
                              @for (d of f.datos; track d.etiqueta) {
                                <div>
                                  <dt>{{ d.etiqueta }}</dt>
                                  <dd>{{ d.valor }}</dd>
                                </div>
                              }
                            </dl>
                          }
                        </li>
                      }
                    </ul>
                  </div>
                }
              </details>
            } @empty {
              <p class="tc-secundario">Ningún dato coincide con «{{ busqueda() }}».</p>
            }
          </section>
        } @else {
          <section class="tc-revision" aria-labelledby="cambios-solicitud">
            <h4 id="cambios-solicitud">
              {{
                s.cambios.length === 1
                  ? 'Qué cambia'
                  : 'Qué cambia (' + s.cambios.length + ' datos)'
              }}
            </h4>
            <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar parámetro o valor" />
            <div
              class="tc-tabla-contenedor"
              role="region"
              aria-label="Cambios de la solicitud"
              tabindex="0"
            >
              <table mat-table [dataSource]="tabla.filas()" class="w-full">
                <ng-container matColumnDef="seccion">
                  <th mat-header-cell *matHeaderCellDef tcColumna="seccion" [tabla]="tabla">
                    Sección
                  </th>
                  <td mat-cell *matCellDef="let c">{{ seccion(c) }}</td>
                </ng-container>
                <ng-container matColumnDef="etiqueta">
                  <th mat-header-cell *matHeaderCellDef tcColumna="etiqueta" [tabla]="tabla">
                    Dato
                  </th>
                  <td mat-cell *matCellDef="let c">{{ c.etiqueta }}</td>
                </ng-container>
                <ng-container matColumnDef="anterior">
                  <th mat-header-cell *matHeaderCellDef tcColumna="anterior" [tabla]="tabla">
                    Antes
                  </th>
                  <td mat-cell *matCellDef="let c">{{ legible(c.anterior, c.parametro) }}</td>
                </ng-container>
                <ng-container matColumnDef="nuevo">
                  <th mat-header-cell *matHeaderCellDef tcColumna="nuevo" [tabla]="tabla">
                    Después
                  </th>
                  <td mat-cell *matCellDef="let c" class="font-medium">
                    {{ legible(c.nuevo, c.parametro) }}
                  </td>
                </ng-container>
                <tr mat-header-row *matHeaderRowDef="columnas"></tr>
                <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
              </table>
            </div>
          </section>
        }
      </mat-card-content>
    </mat-card>
  `,
})
export class DetalleSolicitud {
  readonly solicitud = input.required<Solicitud>();
  readonly actualizada = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly conjunto = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly columnas = ['seccion', 'etiqueta', 'anterior', 'nuevo'];
  protected readonly estados = NOMBRE_ESTADO_SOLICITUD;
  protected readonly tipos = NOMBRE_TIPO_SOLICITUD;
  protected seccion(cambio: Cambio): string {
    return NOMBRE_SECCION[cambio.seccion];
  }
  protected readonly legible = valorLegible;
  private readonly cambios = computed<Cambio[]>(() => this.solicitud().cambios);
  protected readonly tabla = new FiltroTabla<Cambio>(this.cambios, [
    { clave: 'seccion', titulo: 'Sección', valor: (c) => this.seccion(c) },
    { clave: 'etiqueta', titulo: 'Parámetro', valor: (c) => c.etiqueta, filtro: 'texto' },
    {
      clave: 'anterior',
      titulo: 'Antes',
      valor: (c) => this.legible(c.anterior, c.parametro),
      filtro: 'texto',
    },
    {
      clave: 'nuevo',
      titulo: 'Después',
      valor: (c) => this.legible(c.nuevo, c.parametro),
      filtro: 'texto',
    },
  ]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly busqueda = signal('');

  protected readonly esPasoAOperacion = computed(
    () => this.solicitud().tipo === 'CONFIGURACION_INICIAL',
  );
  protected readonly datos = computed(() => this.cambios().filter((c) => c.parametro !== ETAPA));
  /** Tipo de cada unidad (vivienda, local…), para el icono de su ficha. */
  private readonly tiposUnidad = signal<ReadonlyMap<string, TipoUnidad>>(new Map());
  private readonly presentadas = computed(() =>
    presentarConfiguracion(this.datos(), this.tiposUnidad()),
  );
  protected readonly secciones = computed(() => {
    const texto = normalizar(this.busqueda());
    return this.presentadas()
      .map((s) => contieneTexto(s, texto, normalizar))
      .filter((s): s is SeccionPresentada => s !== null);
  });
  protected readonly aprobaron = computed(
    () => this.solicitud().aprobadores.filter((a) => a.voto === 'APROBADA').length,
  );

  /** «Ana María Hernández López» → «AH». */
  protected iniciales(nombre: string): string {
    const partes = nombre.trim().split(/\s+/);
    return (
      (partes[0]?.[0] ?? '') +
      (partes.length > 2 ? partes[partes.length - 2][0] : (partes[1]?.[0] ?? ''))
    ).toUpperCase();
  }
  protected readonly claseEstado = computed(() => {
    const estado = this.solicitud().estado;
    if (estado === 'APROBADA') return 'tc-pastilla tc-ok';
    if (estado === 'RECHAZADA') return 'tc-pastilla tc-mal';
    if (estado === 'PENDIENTE') return 'tc-pastilla tc-espera';
    return 'tc-pastilla';
  });

  /** Hora actual, cada segundo, para el cronómetro del vencimiento. */
  private readonly ahora = signal(Date.now());
  private readonly faltan = computed(() => {
    const expira = this.solicitud().expiraEn;
    return expira ? new Date(expira).getTime() - this.ahora() : 0;
  });
  protected readonly restante = computed(() => tiempoRestante(this.faltan()));
  /** Menos de un día para votar. */
  protected readonly urgente = computed(() => this.faltan() < 24 * 3600 * 1000);

  constructor() {
    const reloj = setInterval(() => this.ahora.set(Date.now()), 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(reloj));
    effect(() => {
      if (this.esPasoAOperacion() && this.tiposUnidad().size === 0) void this.cargarTipos();
    });
  }

  private async cargarTipos(): Promise<void> {
    try {
      const unidades = await this.conjunto.unidades();
      this.tiposUnidad.set(new Map(unidades.map((u) => [u.id, u.tipo])));
    } catch {
      // Sin la lista de unidades, las fichas salen sin icono.
    }
  }

  protected buscar(evento: Event): void {
    this.busqueda.set((evento.target as HTMLInputElement).value.trim());
  }

  protected readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);

  protected readonly puedeVotar = computed(() => {
    const s = this.solicitud();
    return (
      s.estado === 'PENDIENTE' &&
      this.sesion.tieneRol('CONSEJO') &&
      s.aprobadores.some((a) => a.usuarioId === this.usuarioId() && a.voto === null)
    );
  });

  protected readonly puedeCancelar = computed(
    () =>
      this.solicitud().estado === 'PENDIENTE' &&
      this.solicitud().propuestaPorId === this.usuarioId(),
  );

  protected async aprobar(): Promise<void> {
    await this.ejecutar(
      () => this.api.votar(this.solicitud().id, 'APROBADA', null),
      'Voto registrado.',
    );
  }

  protected async rechazar(): Promise<void> {
    const comentario = await pedirTexto(this.dialogo, {
      titulo: 'Rechazar solicitud',
      etiqueta: 'Motivo del rechazo',
      descripcion: 'Un solo rechazo rechaza la solicitud completa.',
      accion: 'Rechazar',
    });
    if (comentario === null) return;
    await this.ejecutar(
      () => this.api.votar(this.solicitud().id, 'RECHAZADA', comentario),
      'Solicitud rechazada.',
    );
  }

  protected async cancelar(): Promise<void> {
    await this.ejecutar(() => this.api.cancelar(this.solicitud().id), 'Solicitud cancelada.');
  }

  private async ejecutar(accion: () => Promise<Solicitud>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const resultado = await accion();
      this.avisos.open(
        resultado.estado === 'APROBADA' ? 'Solicitud aprobada y aplicada.' : mensaje,
        'Cerrar',
        { duration: 5000 },
      );
      this.actualizada.emit(resultado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}

function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}
