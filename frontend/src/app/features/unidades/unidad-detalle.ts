import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { type MatSlideToggleChange, MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type {
  Mascota,
  Ocupante,
  PeriodoResidencia,
  ResidenciaUnidad,
  TipoAdjuntoMascota,
  TipoResidente,
  Trasteo,
  Unidad,
  Vehiculo,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { unidadesHabitadas } from '../visitas/unidades-propias';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_RESIDENTE, NOMBRE_TIPO_UNIDAD, NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import {
  CLASE_ESTADO_VEHICULO,
  DialogoDocumentosVehiculo,
  NOMBRE_ESTADO_VEHICULO,
  type DatosDocumentosVehiculo,
} from '../registros/dialogo-documentos-vehiculo';
import { DialogoMascota, type DatosDialogoMascota } from './dialogo-mascota';
import { DialogoOcupante, type DatosDialogoOcupante } from './dialogo-ocupante';
import { DialogoTraspaso, type DatosDialogoTraspaso } from './dialogo-traspaso';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { DialogoResidencia, type DatosDialogoResidencia } from './dialogo-residencia';
import { DialogoFinArriendo, type DatosDialogoFinArriendo } from './dialogo-fin-arriendo';
import { DialogoVehiculo, type DatosDialogoVehiculo } from './dialogo-vehiculo';
import {
  DialogoTrasteoEntrada,
  type DatosDialogoTrasteoEntrada,
} from '../trasteos/dialogo-trasteo-entrada';
import { aFechaLocal } from '../../shared/fechas';
import { motivoDePeriodo } from './residencia';
import { MatTooltipModule } from '@angular/material/tooltip';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { coeficienteLegible } from '../../shared/coeficientes';

/** Una unidad: sus ocupantes, quién vive en ella (con el historial), sus vehículos y sus mascotas. */
@Component({
  selector: 'tc-unidad-detalle',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MatSlideToggleModule,
    MatTooltipModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <a mat-button routerLink="/unidades"><mat-icon>arrow_back</mat-icon> Unidades</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (unidad(); as u) {
      <header class="tc-encabezado">
        <div class="tc-encabezado-texto">
          <h1 class="tc-titulo-pagina">{{ u.torreBloque }} · {{ u.numero }}</h1>
          <p class="tc-lema">{{ tiposUnidad[u.tipo] }} · coeficiente {{ coeficiente(u.coeficiente) }}</p>
        </div>
      </header>
      @if (soloConsulta()) {
        <p class="tc-aviso max-w-3xl" role="note">
          Consulta en solo lectura. Los ocupantes, vehículos y mascotas los gestionan la
          administración y los residentes de la unidad.
        </p>
      }

      <section class="tc-panel" aria-labelledby="ocupantes">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>group</mat-icon></span>
          <h2 id="ocupantes">Ocupantes</h2>
          <div class="tc-acciones">
            @if (esAdmin() && propietariosVigentes() > 0) {
              <button mat-stroked-button type="button" (click)="traspasar()">Traspasar propiedad</button>
            }
            @if (tiposInvitables().length > 0) {
              <button mat-flat-button type="button" (click)="invitar()">
                <mat-icon>person_add</mat-icon> Invitar ocupante
              </button>
            }
          </div>
        </div>
        @if (ocupantes().length === 0) {
          <p class="tc-nota m-0">La unidad no tiene ocupantes registrados.</p>
        } @else {
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col">Nombre</th>
                  <th scope="col">Tipo</th>
                  <th scope="col">Desde</th>
                  @if (hayFamiliares()) {
                    <th scope="col">Ve finanzas</th>
                  }
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                @for (o of ocupantes(); track o.membresiaId) {
                  <tr>
                    <td>
                      {{ o.nombreCompleto }}
                      @if (o.email) {
                        <span class="tc-secundario block">{{ o.email }}</span>
                      }
                    </td>
                    <td>
                      {{ tiposResidente[o.tipoResidente!] }}
                      @if (o.tipoResidente === 'PROPIETARIO' && !o.resideEnUnidad) {
                        <span class="tc-secundario">(no reside)</span>
                      }
                      @if (periodoPorConfirmar(o.membresiaId)) {
                        <span class="tc-pastilla tc-espera">Residencia por confirmar</span>
                      }
                      @if (o.hogarDeId) {
                        <span class="tc-secundario block">Hogar de {{ nombreTitular(o.hogarDeId) }}</span>
                      }
                    </td>
                    <td class="whitespace-nowrap">
                      {{ o.fechaInicio | date: 'dd/MM/yyyy' }}
                      @if (o.fechaFin) {
                        – {{ o.fechaFin | date: 'dd/MM/yyyy' }}
                      }
                    </td>
                    @if (hayFamiliares()) {
                      <td>
                        @if (o.tipoResidente === 'FAMILIAR') {
                          <mat-slide-toggle
                            [checked]="o.veFinanzas"
                            [disabled]="!esTitularDe(o)"
                            (change)="cambiarVeFinanzas(o, $event.checked)"
                            [aria-label]="'Ver información financiera: ' + o.nombreCompleto"
                          />
                        }
                      </td>
                    }
                    <td class="whitespace-nowrap text-right">
                      @if (esAdmin() && o.tipoResidente === 'PROPIETARIO') {
                        <button mat-button type="button" (click)="cambiarResidencia(o)">Cambiar residencia</button>
                      }
                      @if (puedeAgendarEntrada(o)) {
                        <button mat-button type="button" (click)="agendarEntrada(o)">Agendar trasteo de entrada</button>
                      }
                      @if (puedeProrrogar(o)) {
                        <button mat-button type="button" (click)="prorrogar(o)">Prorrogar arriendo</button>
                      }
                      @if (puedeTerminar(o)) {
                        <button mat-button type="button" (click)="terminar(o)">
                          {{ o.tipoResidente === 'ARRENDATARIO' ? 'Terminar arriendo' : 'Retirar' }}
                        </button>
                      }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      @if (residencia(); as r) {
        <section class="tc-panel" aria-labelledby="residencia">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"><mat-icon>home</mat-icon></span>
            <h2 id="residencia">Residencia</h2>
          </div>
          @for (p of r.porConfirmar; track p.id) {
            <div class="tc-nota tc-nota-atencion mb-3 flex flex-wrap items-center justify-between gap-2" role="note">
              <span>Terminó el arriendo: confirma si {{ p.nombreCompleto }} vuelve a vivir en la unidad.</span>
              @if (esAdmin() && ocupantePorMembresia(p.membresiaId); as o) {
                <button mat-stroked-button type="button" (click)="cambiarResidencia(o)">Confirmar residencia</button>
              }
            </div>
          }
          @if (r.residentes.length === 0) {
            <p class="m-0">Nadie figura como residente.</p>
          } @else {
            <p class="m-0">
              <span class="tc-rotulo">Viven ahora:</span>
              @for (o of r.residentes; track o.membresiaId; let ultimo = $last) {
                {{ o.nombreCompleto }}
                <span class="tc-secundario"
                  >({{ tiposResidente[o.tipoResidente!]
                  }}{{ o.hogarDeId ? ', hogar de ' + nombreTitular(o.hogarDeId) : '' }})</span
                >{{ ultimo ? '' : ',' }}
              }
            </p>
          }
          <details class="tc-plegable mt-3">
            <summary>Historial de residencia ({{ r.historial.length }})</summary>
            <div class="mt-3">
              @if (r.historial.length > 0) {
                <tc-barra-tabla [tabla]="tablaHistorial" etiqueta="Buscar persona o motivo" />
              }
              <div class="tc-tabla-contenedor" tabindex="0">
                <table class="tc-tabla w-full">
                  <thead>
                    <tr>
                      <th scope="col" tcColumna="persona" [tabla]="tablaHistorial">Persona</th>
                      <th scope="col" tcColumna="estado" [tabla]="tablaHistorial">Estado</th>
                      <th scope="col" tcColumna="desde" [tabla]="tablaHistorial">Desde</th>
                      <th scope="col" tcColumna="hasta" [tabla]="tablaHistorial">Hasta</th>
                      <th scope="col" tcColumna="motivo" [tabla]="tablaHistorial">Motivo</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (p of tablaHistorial.filas(); track p.id) {
                      <tr>
                        <td>
                          {{ p.nombreCompleto }}
                          <span class="tc-secundario block">{{ tiposResidente[p.tipoResidente] }}</span>
                        </td>
                        <td>{{ p.reside ? 'Vive en la unidad' : 'No reside' }}</td>
                        <td>{{ p.desde | date: 'dd/MM/yyyy' }}</td>
                        <td>{{ p.hasta ? (p.hasta | date: 'dd/MM/yyyy') : 'Vigente' }}</td>
                        <td>{{ motivo(p) }}</td>
                      </tr>
                    } @empty {
                      @if (r.historial.length === 0) {
                        <tr>
                          <td colspan="5">Sin cambios de residencia registrados.</td>
                        </tr>
                      }
                    }
                  </tbody>
                </table>
              </div>
            </div>
          </details>
        </section>
      }

      <section class="tc-panel" aria-labelledby="vehiculos">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>directions_car</mat-icon></span>
          <h2 id="vehiculos">Vehículos</h2>
          @if (puedeRegistrarVehiculo()) {
            <button mat-flat-button type="button" (click)="registrarVehiculo()">
              <mat-icon>add</mat-icon> Registrar vehículo
            </button>
          }
        </div>
        @if (vehiculos().length > 0) {
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col">Placa</th>
                  <th scope="col">Tipo</th>
                  <th scope="col">Marca y color</th>
                  <th scope="col">Estado</th>
                  <th scope="col">Sorteo</th>
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                @for (v of vehiculos(); track v.id) {
                  <tr>
                    <td><strong>{{ v.placa }}</strong></td>
                    <td>{{ tiposVehiculo[v.tipo] }}</td>
                    <td>{{ v.marcaColor ?? '—' }}</td>
                    <td><span class="tc-pastilla" [class]="clasesEstadoVehiculo[v.estado]">{{ estadosVehiculo[v.estado] }}</span></td>
                    <td>
                      @if (puedeRegistrarVehiculo()) {
                        <mat-slide-toggle
                          [checked]="v.solicitaParqueadero"
                          (change)="solicitarParqueadero(v, $event)"
                          [aria-label]="'Inscribir ' + v.placa + ' en el sorteo de parqueaderos'"
                          >En el sorteo</mat-slide-toggle
                        >
                      } @else if (v.solicitaParqueadero) {
                        <span class="tc-pastilla tc-info">En el sorteo</span>
                      } @else {
                        —
                      }
                    </td>
                    <td class="whitespace-nowrap text-right">
                      <!-- Los documentos (licencia, SOAT…) no son para los órganos de control: el API responde 404. -->
                      @if (!soloConsulta()) {
                        <button mat-button type="button" (click)="documentosVehiculo(v)" [attr.aria-label]="'Documentos de ' + v.placa">
                          Documentos
                        </button>
                      }
                      @if (puedeEditar()) {
                        <button mat-button type="button" (click)="retirarVehiculo(v)" [attr.aria-label]="'Retirar ' + v.placa">
                          Retirar
                        </button>
                      }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          @if (puedeRegistrarVehiculo()) {
            <p class="tc-nota mb-0 mt-3" role="note">
              Activa «En el sorteo» en los vehículos que pidan celda: solo participan los aprobados y
              cada unidad inscribe hasta el cupo de cada tipo que fijan la administración y el consejo.
            </p>
          }
        } @else {
          <p class="tc-nota m-0">Sin vehículos registrados.</p>
        }
        @if (!puedeRegistrarVehiculo() && puedeEditar()) {
          <p class="tc-nota mb-0 mt-3" role="note">
            El registro de vehículos es para quien vive en la unidad: si no vives en ella, quien la
            habita registra los suyos.
          </p>
        }
      </section>

      <section class="tc-panel" aria-labelledby="mascotas">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>pets</mat-icon></span>
          <h2 id="mascotas">Mascotas</h2>
          @if (puedeEditar()) {
            <button mat-flat-button type="button" (click)="editarMascota(null)">
              <mat-icon>add</mat-icon> Registrar mascota
            </button>
          }
        </div>
        @if (mascotas().length === 0) {
          <p class="tc-nota m-0">Sin mascotas registradas.</p>
        } @else {
          <ul class="tc-mascotas">
            @for (m of mascotas(); track m.id) {
              <li class="tc-mascota">
                <div class="tc-mascota-datos">
                  <p class="tc-mascota-nombre">{{ m.nombre }}</p>
                  <p class="tc-secundario">
                    {{ m.especie }}{{ m.raza ? ' · ' + m.raza : '' }}
                    @if (m.potencialmentePeligrosa) {
                      · potencialmente peligrosa
                    }
                  </p>
                  <p>Vacunas vigentes hasta {{ (m.vacunasVigentesHasta | date: 'dd/MM/yyyy') ?? '—' }}</p>
                  @if (m.potencialmentePeligrosa) {
                    <p>Póliza vence {{ (m.polizaVence | date: 'dd/MM/yyyy') ?? '—' }}</p>
                  }
                </div>
                @for (adj of adjuntos(m); track adj.tipo) {
                  <div class="tc-adjunto">
                    <span class="tc-adjunto-nombre">{{ adj.nombre }}</span>
                    @if (adj.archivo && soloConsulta()) {
                      <span class="tc-secundario">Cargado</span>
                    } @else if (adj.archivo) {
                      <button
                        mat-button
                        type="button"
                        (click)="descargar(m, adj.tipo)"
                        [attr.aria-label]="'Ver ' + adj.nombre + ' de ' + m.nombre"
                      >
                        <mat-icon>visibility</mat-icon> Ver
                      </button>
                    } @else {
                      <span class="tc-secundario">Sin cargar</span>
                    }
                    @if (puedeEditar()) {
                      <label class="tc-archivo inline-flex cursor-pointer items-center gap-1">
                        <mat-icon>upload</mat-icon> {{ adj.archivo ? 'Reemplazar' : 'Subir' }}
                        <span class="sr-only">{{ adj.nombre }} de {{ m.nombre }}</span>
                        <input type="file" class="sr-only" accept="application/pdf,image/jpeg,image/png" (change)="adjuntar(m, adj.tipo, $event)" />
                      </label>
                    }
                  </div>
                }
                @if (puedeEditar()) {
                  <div class="tc-mascota-pie">
                    <button mat-button type="button" (click)="editarMascota(m)">Editar</button>
                    <button mat-button type="button" (click)="retirarMascota(m)">Retirar</button>
                  </div>
                }
              </li>
            }
          </ul>
        }
      </section>
    }
  `,
  styles: `
    .tc-rotulo {
      font-weight: 600;
    }
    .tc-plegable > summary {
      cursor: pointer;
      width: fit-content;
      font: var(--mat-sys-title-small);
      color: var(--mat-sys-primary);
    }
    .tc-mascotas {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
      gap: 0.75rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-mascota {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      padding: 1rem 1rem 0.5rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
    }
    .tc-adjunto {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.25rem 0.5rem;
    }
    .tc-adjunto-nombre {
      flex: 1 1 auto;
      font: var(--mat-sys-body-medium);
    }
    .tc-adjunto-nombre::first-letter {
      text-transform: uppercase;
    }
    .tc-mascota-pie {
      display: flex;
      justify-content: flex-end;
      gap: 0.25rem;
      margin-top: auto;
      padding-top: 0.5rem;
      border-top: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-mascota-datos p {
      margin: 0;
    }
    .tc-mascota-nombre {
      font: var(--mat-sys-title-medium);
      font-weight: 650;
    }
    .tc-archivo {
      color: var(--mat-sys-primary);
      font: var(--mat-sys-label-large);
      padding: 0 0.75rem;
      min-height: 2.5rem;
      border-radius: 1.25rem;
    }
    .tc-archivo:focus-within {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
  `,
})
export class UnidadDetalle {
  protected readonly coeficiente = coeficienteLegible;
  readonly unidadId = input.required<string>();

  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly registrosApi = inject(RegistrosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tiposUnidad = NOMBRE_TIPO_UNIDAD;
  protected readonly tiposResidente = NOMBRE_TIPO_RESIDENTE;
  protected readonly tiposVehiculo = NOMBRE_TIPO_VEHICULO;
  protected readonly unidad = signal<Unidad | null>(null);
  protected readonly ocupantes = signal<Ocupante[]>([]);
  /** Solo para la administración y los propietarios de la unidad. */
  protected readonly residencia = signal<ResidenciaUnidad | null>(null);
  private readonly historial = computed<PeriodoResidencia[]>(() => this.residencia()?.historial ?? []);
  protected readonly tablaHistorial = new FiltroTabla<PeriodoResidencia>(
    this.historial,
    [
      { clave: 'persona', titulo: 'Persona', valor: (p) => p.nombreCompleto, filtro: 'texto' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => (p.reside ? 'Vive en la unidad' : 'No reside') },
      { clave: 'desde', titulo: 'Desde', valor: (p) => p.desde, filtro: 'ninguno' },
      { clave: 'hasta', titulo: 'Hasta', valor: (p) => p.hasta, filtro: 'ninguno' },
      { clave: 'motivo', titulo: 'Motivo', valor: (p) => this.motivo(p) },
    ],
    (p) => this.tiposResidente[p.tipoResidente],
  );
  protected readonly vehiculos = signal<Vehiculo[]>([]);
  protected readonly mascotas = signal<Mascota[]>([]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  /** «Ve finanzas» solo aplica a los familiares: sin ellos la columna sobra. */
  protected readonly hayFamiliares = computed(() =>
    this.ocupantes().some((o) => o.tipoResidente === 'FAMILIAR'),
  );
  protected readonly estadosVehiculo = NOMBRE_ESTADO_VEHICULO;
  protected readonly clasesEstadoVehiculo = CLASE_ESTADO_VEHICULO;
  private readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);
  /** Mis membresías de residente en esta unidad. */
  private readonly propias = computed(() => this.ocupantes().filter((o) => o.usuarioId === this.usuarioId()));
  private readonly titularPropio = computed(() =>
    this.propias().find(
      (o) => o.tipoResidente === 'ARRENDATARIO' || (o.tipoResidente === 'PROPIETARIO' && o.resideEnUnidad),
    ),
  );
  private readonly esPropietario = computed(() => this.propias().some((o) => o.tipoResidente === 'PROPIETARIO'));
  protected readonly puedeEditar = computed(() => this.esAdmin() || this.propias().length > 0);
  /**
   * Los órganos de control (consejo, auditor, revisor fiscal) consultan la ficha sin cambiar
   * nada ni abrir los documentos de vehículos o los adjuntos de mascotas.
   */
  protected readonly soloConsulta = computed(
    () =>
      !!this.unidad() &&
      !this.esAdmin() &&
      !this.sesion
        .membresiasActivas()
        .some((m) => m.rol === 'RESIDENT' && m.unidadId === this.unidadId()),
  );
  private readonly habitadas = unidadesHabitadas();
  /** Los vehículos los registra quien vive en la unidad (o la administración). */
  protected readonly puedeRegistrarVehiculo = computed(
    () => this.esAdmin() || this.habitadas().some((u) => u.id === this.unidadId()),
  );

  protected readonly tiposInvitables = computed<TipoResidente[]>(() => {
    if (this.esAdmin()) return ['PROPIETARIO', 'ARRENDATARIO', 'FAMILIAR'];
    const tipos: TipoResidente[] = [];
    if (this.esPropietario()) tipos.push('ARRENDATARIO');
    if (this.titularPropio()) tipos.push('FAMILIAR');
    return tipos;
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar(this.unidadId());
    });
  }

  private async cargar(unidadId: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [unidad, ocupantes, vehiculos, mascotas] = await Promise.all([
        this.conjuntoApi.unidad(unidadId),
        this.conjuntoApi.ocupantes(unidadId),
        this.registrosApi.vehiculos(unidadId),
        this.registrosApi.mascotas(unidadId),
      ]);
      this.unidad.set(unidad);
      this.ocupantes.set(ocupantes);
      const usuarioId = this.usuarioId();
      const esPropietario = ocupantes.some((o) => o.usuarioId === usuarioId && o.tipoResidente === 'PROPIETARIO');
      this.residencia.set(this.esAdmin() || esPropietario ? await this.conjuntoApi.residencia(unidadId) : null);
      this.vehiculos.set(vehiculos);
      this.mascotas.set(mascotas);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private recargar(): Promise<void> {
    return this.cargar(this.unidadId());
  }

  protected nombreTitular(membresiaId: string): string {
    return this.ocupantes().find((o) => o.membresiaId === membresiaId)?.nombreCompleto ?? '—';
  }

  protected ocupantePorMembresia(membresiaId: string): Ocupante | undefined {
    return this.ocupantes().find((o) => o.membresiaId === membresiaId);
  }

  protected periodoPorConfirmar(membresiaId: string): boolean {
    return this.residencia()?.porConfirmar.some((p) => p.membresiaId === membresiaId) ?? false;
  }

  protected motivo(p: PeriodoResidencia): string {
    return motivoDePeriodo(p);
  }

  protected async cambiarResidencia(o: Ocupante): Promise<void> {
    const periodoVigente = this.residencia()?.historial.find((p) => p.membresiaId === o.membresiaId && !p.hasta);
    const ref = this.dialogo.open<DialogoResidencia, DatosDialogoResidencia, boolean>(DialogoResidencia, {
      data: { propietario: o, periodoVigente },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Residencia actualizada.', 'Cerrar', { duration: 4000 });
      await this.recargar();
    }
  }

  protected esTitularDe(o: Ocupante): boolean {
    const titular = this.titularPropio();
    return !!titular && titular.tipoResidente === 'PROPIETARIO' && o.hogarDeId === titular.membresiaId;
  }

  /** Toda unidad conserva al menos un propietario: el último solo sale con un traspaso. */
  protected readonly propietariosVigentes = computed(
    () => this.ocupantes().filter((o) => o.tipoResidente === 'PROPIETARIO').length,
  );

  protected puedeTerminar(o: Ocupante): boolean {
    if (o.tipoResidente === 'PROPIETARIO') {
      if (this.propietariosVigentes() <= 1) return false;
      if (this.esAdmin()) return true;
      // Quien no vive en la unidad no retira al copropietario que sí vive en ella (lo hace la
      // administración).
      const esPropio = o.usuarioId === this.usuarioId();
      const habita = this.propias().some((p) => p.resideEnUnidad);
      return this.esPropietario() && (esPropio || !o.resideEnUnidad || habita);
    }
    if (this.esAdmin()) return true;
    const propios = new Set(this.propias().map((p) => p.membresiaId));
    return (
      propios.has(o.membresiaId) ||
      (o.tipoResidente === 'ARRENDATARIO' && this.esPropietario()) ||
      (o.tipoResidente === 'FAMILIAR' && !!o.hogarDeId && propios.has(o.hogarDeId))
    );
  }

  protected async invitar(): Promise<void> {
    const hogares = this.ocupantes().filter(
      (o) => o.tipoResidente === 'ARRENDATARIO' || (o.tipoResidente === 'PROPIETARIO' && o.resideEnUnidad),
    );
    const ref = this.dialogo.open<DialogoOcupante, DatosDialogoOcupante, Ocupante>(DialogoOcupante, {
      data: { unidadId: this.unidadId(), tipos: this.tiposInvitables(), hogares, esAdmin: this.esAdmin() },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Invitación enviada.', 'Cerrar', { duration: 4000 });
      await this.recargar();
    }
  }

  /** La renovación del contrato: el propietario de la unidad o la administración. */
  protected puedeProrrogar(o: Ocupante): boolean {
    return o.tipoResidente === 'ARRENDATARIO' && (this.esAdmin() || this.esPropietario());
  }

  /**
   * El arrendatario cuyo arriendo aún no empieza no tiene acceso: su trasteo de entrada lo agenda
   * a su nombre la administración o un propietario de la unidad.
   */
  protected puedeAgendarEntrada(o: Ocupante): boolean {
    return (
      o.tipoResidente === 'ARRENDATARIO' &&
      o.fechaInicio > aFechaLocal(new Date()) &&
      (this.esAdmin() || this.esPropietario())
    );
  }

  protected async agendarEntrada(o: Ocupante): Promise<void> {
    const unidad = this.unidad();
    if (!unidad) return;
    const ref = this.dialogo.open<DialogoTrasteoEntrada, DatosDialogoTrasteoEntrada, Trasteo>(DialogoTrasteoEntrada, {
      data: {
        unidadId: this.unidadId(),
        etiquetaUnidad: `${unidad.torreBloque} ${unidad.numero}`,
        arrendatario: o,
      },
      width: '44rem',
      maxWidth: 'calc(100vw - 2rem)',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open(`Trasteo de entrada agendado a nombre de ${o.nombreCompleto}.`, 'Cerrar', { duration: 4000 });
    }
  }

  protected async prorrogar(o: Ocupante): Promise<void> {
    const ref = this.dialogo.open<DialogoFinArriendo, DatosDialogoFinArriendo, Ocupante>(DialogoFinArriendo, {
      data: { arrendatario: o },
      width: '30rem',
      maxWidth: 'calc(100vw - 2rem)',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Fecha de fin del arriendo actualizada.', 'Cerrar', { duration: 4000 });
      await this.recargar();
    }
  }

  protected async terminar(o: Ocupante): Promise<void> {
    const hogar = this.ocupantes().filter((h) => h.hogarDeId === o.membresiaId);
    const conHogar = hogar.length > 0 ? ` Con ${o.nombreCompleto} salen también: ${hogar.map((h) => h.nombreCompleto).join(', ')}.` : '';
    const arriendo = o.tipoResidente === 'ARRENDATARIO';
    const confirmado = await confirmar(this.dialogo, {
      titulo: arriendo ? 'Terminar arriendo' : `Retirar a ${o.nombreCompleto}`,
      mensaje:
        `${o.nombreCompleto} deja de ser ${this.tiposResidente[o.tipoResidente!].toLowerCase()} de la unidad desde hoy.` +
        conHogar +
        (arriendo
          ? ' Se dan de baja los vehículos y mascotas registrados durante el arriendo (sus celdas quedan libres), se cancelan sus visitas y reservas sin pago y pierde el acceso a la unidad. Su trasteo de salida sigue en pie y conserva el acceso a «Mis datos».'
          : ' Se desactivan los vehículos que registró y pierde el acceso si no tiene otra unidad.'),
      accion: arriendo ? 'Terminar arriendo' : 'Retirar',
    });
    if (!confirmado) return;
    await this.accion(() => this.conjuntoApi.terminarOcupante(o.membresiaId), 'Ocupante retirado.');
  }

  protected async traspasar(): Promise<void> {
    const unidad = this.unidad();
    if (!unidad) return;
    const ref = this.dialogo.open<DialogoTraspaso, DatosDialogoTraspaso, Ocupante[]>(DialogoTraspaso, {
      data: { unidadId: this.unidadId(), etiquetaUnidad: `${unidad.torreBloque} ${unidad.numero}`, ocupantes: this.ocupantes() },
      width: '44rem',
      maxWidth: 'calc(100vw - 2rem)',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Traspaso registrado: se invitó a los nuevos propietarios.', 'Cerrar', { duration: 5000 });
      await this.recargar();
    }
  }

  protected async cambiarVeFinanzas(o: Ocupante, valor: boolean): Promise<void> {
    await this.accion(() => this.conjuntoApi.cambiarVeFinanzas(o.membresiaId, valor), 'Permiso actualizado.');
  }

  /** Registra el vehículo y sigue de una vez con sus documentos, que la administración revisa. */
  protected async registrarVehiculo(): Promise<void> {
    const ref = this.dialogo.open<DialogoVehiculo, DatosDialogoVehiculo, Vehiculo>(DialogoVehiculo, {
      data: { unidadId: this.unidadId() },
      width: '30rem',
      maxWidth: 'calc(100vw - 2rem)',
    });
    const vehiculo = await firstValueFrom(ref.afterClosed());
    if (!vehiculo) return;
    this.vehiculos.update((lista) => [...lista, vehiculo]);
    await this.documentosVehiculo(vehiculo);
  }

  protected async documentosVehiculo(v: Vehiculo): Promise<void> {
    const ref = this.dialogo.open<DialogoDocumentosVehiculo, DatosDocumentosVehiculo, Vehiculo>(
      DialogoDocumentosVehiculo,
      {
        data: { vehiculo: v, revisa: this.esAdmin(), edita: this.puedeRegistrarVehiculo() },
        width: '44rem',
        maxWidth: 'calc(100vw - 2rem)',
      },
    );
    const actualizado = await firstValueFrom(ref.afterClosed());
    if (actualizado) this.vehiculos.update((lista) => lista.map((x) => (x.id === actualizado.id ? actualizado : x)));
  }

  protected async solicitarParqueadero(v: Vehiculo, cambio: MatSlideToggleChange): Promise<void> {
    const solicita = cambio.checked;
    try {
      const actualizado = await this.registrosApi.solicitarParqueadero(v.id, solicita);
      this.vehiculos.update((lista) => lista.map((x) => (x.id === actualizado.id ? actualizado : x)));
      this.avisos.open(
        solicita ? `${v.placa} quedó inscrito en el sorteo.` : `${v.placa} salió del sorteo.`,
        'Cerrar',
        { duration: 4000 },
      );
    } catch (error) {
      // El vehículo no cambió: el interruptor vuelve a como estaba.
      cambio.source.checked = !solicita;
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async retirarVehiculo(v: Vehiculo): Promise<void> {
    await this.accion(() => this.registrosApi.retirarVehiculo(v.id), 'Vehículo retirado.');
  }

  protected adjuntos(m: Mascota): { tipo: TipoAdjuntoMascota; nombre: string; archivo: unknown }[] {
    const lista: { tipo: TipoAdjuntoMascota; nombre: string; archivo: unknown }[] = [
      { tipo: 'VACUNAS', nombre: 'carné de vacunas', archivo: m.carneVacunas },
    ];
    if (m.potencialmentePeligrosa) lista.push({ tipo: 'POLIZA', nombre: 'póliza', archivo: m.poliza });
    return lista;
  }

  protected async editarMascota(mascota: Mascota | null): Promise<void> {
    const ref = this.dialogo.open<DialogoMascota, DatosDialogoMascota, Mascota>(DialogoMascota, {
      data: { unidadId: this.unidadId(), mascota },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) await this.recargar();
  }

  protected async retirarMascota(m: Mascota): Promise<void> {
    await this.accion(() => this.registrosApi.retirarMascota(m.id), 'Mascota retirada.');
  }

  protected async adjuntar(m: Mascota, tipo: TipoAdjuntoMascota, evento: Event): Promise<void> {
    const archivo = (evento.target as HTMLInputElement).files?.[0];
    if (!archivo) return;
    await this.accion(() => this.registrosApi.adjuntarAMascota(m.id, tipo, archivo), 'Soporte cargado.');
  }

  protected async descargar(m: Mascota, tipo: TipoAdjuntoMascota): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.registrosApi.descargaAdjuntoMascota(m.id, tipo)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async accion(ejecutar: () => Promise<unknown>, mensaje: string): Promise<void> {
    try {
      await ejecutar();
      this.avisos.open(mensaje, 'Cerrar', { duration: 4000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
    await this.recargar();
  }
}
