import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { ComunidadApi } from '../../core/api/comunidad-api';
import { GestionApi } from '../../core/api/gestion-api';
import type {
  EstadoReserva,
  FranjaOcupada,
  MedioPagoEgreso,
  Reserva,
  ReservaPorteria,
  RestriccionZonas,
  TramoDevolucion,
  ZonaComun,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_RESERVA } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../parqueaderos/estado-celda';
import { NOMBRE_MEDIO_PAGO_EGRESO } from '../transparencia/etiquetas-transparencia';
import { abrirDescarga } from '../../shared/descargas';
import { describirPolitica, estimarDevolucion, textoDevolucion } from './devolucion';
import { unidadesHabitadas, unidadesPropias } from '../visitas/unidades-propias';
import { VALIDACION } from '../../shared/validacion';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { CampoArchivo } from '../../shared/campo-archivo';

/** Días que muestra el calendario de ocupación de una zona. */
const DIAS_CALENDARIO = 14;

interface DiaOcupacion {
  readonly fecha: string;
  readonly franjas: FranjaOcupada[];
}

/**
 * Reservas de zonas comunes. El residente consulta la ocupación y reserva (el servidor valida
 * horario, cruces, capacidad y mora); la administración aprueba o rechaza las pendientes y
 * portería ve las del día.
 */
@Component({
  selector: 'tc-reservas',
  imports: [
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    RouterLink,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Zonas comunes</h1>
    @if (restricciones().length > 0) {
      <section aria-labelledby="restricciones" class="tc-aviso mb-6 max-w-4xl">
        <h2 id="restricciones" class="m-0 text-base">
          {{ veTodas() ? 'Unidades con restricción por sanción' : 'Restricción por sanción' }}
        </h2>
        <ul class="m-0 mt-1 pl-5">
          @for (r of restricciones(); track r.procesoId) {
            <li>
              {{ r.unidadEtiqueta }} no puede reservar zonas comunes no esenciales del
              {{ r.desde | date: 'dd/MM/yyyy' }} al {{ r.hasta | date: 'dd/MM/yyyy' }} ·
              <a [routerLink]="['/convivencia', r.procesoId]">{{ r.radicado }}</a>
            </li>
          }
        </ul>
        @if (!veTodas()) {
          <p class="m-0 mt-1 text-sm">Las zonas esenciales se siguen reservando con normalidad.</p>
        }
      </section>
    }
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esGuarda()) {
      <section aria-labelledby="hoy" class="mb-8">
        <h2 id="hoy" class="text-lg">Reservas de hoy</h2>
        <ul class="m-0 max-w-4xl list-none p-0">
          @for (r of delDia(); track r.id) {
            <li class="border-0 border-b border-solid border-[var(--mat-sys-outline-variant)] py-2">
              <strong>{{ r.zonaNombre }}</strong> · {{ r.horaInicio.slice(0, 5) }}–{{
                r.horaFin.slice(0, 5)
              }}
              · {{ r.unidadEtiqueta }} · {{ r.asistentes }} asistentes
            </li>
          } @empty {
            <li>No hay reservas confirmadas para hoy.</li>
          }
        </ul>
      </section>
    }

    @if (zonas().length > 0) {
      <section aria-labelledby="ocupacion" class="mb-8 max-w-4xl">
        <h2 id="ocupacion" class="text-lg">Disponibilidad</h2>
        <mat-form-field class="w-full max-w-sm">
          <mat-label>Zona</mat-label>
          <mat-select [value]="zonaId()" (selectionChange)="zonaId.set($event.value)">
            @for (z of zonas(); track z.id) {
              <mat-option [value]="z.id">{{ z.nombre }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        @if (zona(); as z) {
          <p class="m-0 text-sm">
            Abre de {{ z.horarioApertura.slice(0, 5) }} a {{ z.horarioCierre.slice(0, 5) }} · máximo
            {{ z.maxHoras }} {{ z.maxHoras === 1 ? 'hora' : 'horas' }} · hasta
            {{ z.capacidad }} personas · se reserva con hasta {{ z.anticipacionDias }} días de
            anticipación
            @if (z.valorAlquiler > 0) {
              · alquiler {{ pesos(z.valorAlquiler) }}
            }
            @if (z.requiereAprobacion || z.valorAlquiler > 0) {
              · requiere aprobación de la administración
            }
            @if (z.esencial) {
              · zona esencial
            }
          </p>
          @if (z.descripcion) {
            <p class="mt-1 whitespace-pre-line text-sm">{{ z.descripcion }}</p>
          }
          <ul
            class="mt-2 grid list-none grid-cols-2 gap-2 p-0 sm:grid-cols-4 lg:grid-cols-7"
            aria-label="Ocupación por día"
          >
            @for (d of calendario(); track d.fecha) {
              <li
                class="rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-2 text-sm"
              >
                <strong class="block">{{ d.fecha | date: 'EEE d MMM' }}</strong>
                @for (f of d.franjas; track $index) {
                  <span class="block" [class.font-medium]="f.propia">
                    {{ f.horaInicio.slice(0, 5) }}–{{ f.horaFin.slice(0, 5) }}
                    {{
                      f.propia ? '(tuya)' : f.estado === 'PENDIENTE_PAGO' ? '(por confirmar)' : ''
                    }}
                  </span>
                } @empty {
                  <span class="block">Libre</span>
                }
              </li>
            }
          </ul>
        }
      </section>
    }

    @if (unidades().length > 0 && zona()) {
      <section aria-labelledby="reservar" class="mb-8 max-w-2xl">
        <h2 id="reservar" class="text-lg">Reservar {{ zona()?.nombre }}</h2>
        <form [formGroup]="formulario" (ngSubmit)="reservar()" class="flex flex-col gap-1">
          @if (unidades().length > 1) {
            <mat-form-field>
              <mat-label>Unidad</mat-label>
              <mat-select formControlName="unidadId">
                @for (u of unidades(); track u.id) {
                  <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <div class="flex flex-wrap gap-3">
            <mat-form-field class="flex-1">
              <mat-label>Fecha</mat-label>
              <input matInput type="date" formControlName="fecha" [min]="hoy" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Desde</mat-label>
              <input matInput type="time" formControlName="horaInicio" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Hasta</mat-label>
              <input matInput type="time" formControlName="horaFin" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="w-32">
              <mat-label>Asistentes</mat-label>
              <input matInput type="number" formControlName="asistentes" min="1" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-form-field>
            <mat-label>Observaciones (opcional)</mat-label>
            <textarea matInput formControlName="observaciones" rows="2" maxlength="1000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-checkbox formControlName="aceptoReglamento"
            >Acepto el reglamento de uso de la zona</mat-checkbox
          >
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Reservar</button>
          </div>
        </form>
      </section>
    }

    @if (esAdmin()) {
      <section aria-labelledby="devoluciones" class="mb-8 max-w-5xl">
        <h2 id="devoluciones" class="text-lg">Devoluciones pendientes</h2>
        <ul class="m-0 list-none p-0">
          @for (r of devolucionesPendientes(); track r.id) {
            <li
              class="flex flex-wrap items-center gap-x-3 gap-y-1 border-0 border-b border-solid border-[var(--mat-sys-outline-variant)] py-2"
            >
              <span class="min-w-0 flex-1">
                <strong>{{ pesos(r.devolucion?.valor ?? 0) }}</strong> · {{ r.zonaNombre }} del
                {{ r.fecha | date: 'dd/MM/yyyy' }} · {{ r.unidadEtiqueta }} ({{
                  r.solicitanteNombre
                }})
                <span class="block text-sm"
                  >{{ r.devolucion?.porcentaje }} % de {{ pesos(r.valor) }} · cancelada el
                  {{ r.devolucion?.creadaEn | date: 'dd/MM/yyyy HH:mm' }} ·
                  {{ r.devolucion?.motivo }}</span
                >
              </span>
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="abrirPago(r)"
              >
                Marcar pagada
              </button>
            </li>
          } @empty {
            <li class="py-2">No hay devoluciones pendientes.</li>
          }
        </ul>
        @if (pagando(); as r) {
          <form
            [formGroup]="pago"
            (ngSubmit)="registrarPago(r)"
            class="mt-3 flex flex-col gap-1 rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3"
            aria-label="Pago de la devolución"
          >
            <p class="m-0 mb-2">
              Devolución de <strong>{{ pesos(r.devolucion?.valor ?? 0) }}</strong> a
              {{ r.solicitanteNombre }} ({{ r.unidadEtiqueta }})
            </p>
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
              <mat-form-field>
                <mat-label>Medio</mat-label>
                <mat-select formControlName="medio">
                  @for (m of medios; track m[0]) {
                    <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Fecha del pago</mat-label>
                <input matInput type="date" formControlName="fecha" [max]="hoy" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Referencia</mat-label>
                <input matInput formControlName="referencia" maxlength="200" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <tc-campo-archivo
              etiqueta="Soporte (opcional)"
              accept="application/pdf,image/jpeg,image/png"
              [(archivo)]="soporte"
            />
            <div class="mt-2 flex flex-wrap gap-2">
              <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar pago</button>
              <button mat-button type="button" (click)="pagando.set(null)">Cancelar</button>
            </div>
          </form>
        }
      </section>
    }

    @if (puedeListar()) {
      <section aria-labelledby="listado">
        <div class="flex flex-wrap items-center gap-3">
          <h2 id="listado" class="m-0 flex-1 text-lg">
            {{ veTodas() ? 'Reservas del conjunto' : 'Mis reservas' }}
          </h2>
          <mat-form-field subscriptSizing="dynamic" class="w-56">
            <mat-label>Estado</mat-label>
            <mat-select [value]="filtroEstado()" (selectionChange)="filtroEstado.set($event.value)">
              <mat-option [value]="null">Todos</mat-option>
              @for (e of listaEstados; track e) {
                <mat-option [value]="e">{{ estados[e] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        </div>
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por zona, unidad o solicitante" />
        <div
          class="tc-tabla-contenedor mt-2"
          role="region"
          aria-label="Reservas"
          tabindex="0"
        >
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="zona" [tabla]="tabla">Zona</th>
                <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="valor" [tabla]="tabla">Valor</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (r of tabla.filas(); track r.id) {
                <tr>
                  <td>{{ r.zonaNombre }}</td>
                  <td>
                    {{ r.fecha | date: 'dd/MM/yyyy' }} {{ r.horaInicio.slice(0, 5) }}–{{
                      r.horaFin.slice(0, 5)
                    }}
                  </td>
                  <td>
                    {{ r.unidadEtiqueta }}<br /><span class="text-sm"
                      >{{ r.solicitanteNombre }} · {{ r.asistentes }} asistentes</span
                    >
                  </td>
                  <td>
                    {{ r.valor > 0 ? pesos(r.valor) : '—' }}
                    @if (r.devolucion; as d) {
                      <br /><span class="text-sm">{{ textoDevolucion(d) }}</span>
                      @if (d.estado === 'PAGADA') {
                        <span class="block text-sm"
                          >{{ medioPago(d.medio) }} del {{ d.fechaPago | date: 'dd/MM/yyyy' }}
                          @if (d.referencia) {
                            · ref. {{ d.referencia }}
                          }
                        </span>
                        @if (d.tieneSoporte) {
                          <button mat-button type="button" (click)="verSoporte(r)">Soporte</button>
                        }
                      }
                    }
                  </td>
                  <td>
                    {{ estados[r.estado] }}
                    @if (r.motivo) {
                      <br /><span class="text-sm">{{ r.motivo }}</span>
                    }
                  </td>
                  <td class="whitespace-nowrap">
                    @if (esAdmin() && r.estado === 'PENDIENTE_PAGO') {
                      <button
                        mat-flat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="resolver(r, true)"
                      >
                        Aprobar
                      </button>
                      <button
                        mat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="resolver(r, false)"
                      >
                        Rechazar
                      </button>
                    }
                    @if (cancelable(r)) {
                      <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar(r)">
                        Cancelar
                      </button>
                    }
                  </td>
                </tr>
              } @empty {
                @if (listado().length === 0) {
                  <tr>
                    <td colspan="6">Sin reservas en los próximos 31 días.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
        </div>
      </section>
    }
  `,
})
export class Reservas {
  private readonly api = inject(ComunidadApi);
  private readonly gestion = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly estados = NOMBRE_ESTADO_RESERVA;
  protected readonly listaEstados = Object.keys(NOMBRE_ESTADO_RESERVA) as EstadoReserva[];
  protected readonly pesos = pesos;
  protected readonly textoDevolucion = textoDevolucion;
  protected readonly medios = Object.entries(NOMBRE_MEDIO_PAGO_EGRESO) as [
    MedioPagoEgreso,
    string,
  ][];
  protected readonly hoy = aFechaLocal(new Date());
  /** Reserva y cancela quien vive en la unidad; el propietario no residente solo consulta. */
  protected readonly unidades = unidadesHabitadas();
  private readonly propias = unidadesPropias();
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly esGuarda = computed(() => this.sesion.tieneRol('GUARD'));
  protected readonly veTodas = computed(() => this.sesion.tieneRol('ADMIN', 'CONSEJO'));
  /** La administración y el consejo ven todas las reservas; los demás, solo las de sus unidades. */
  protected readonly puedeListar = computed(() => this.veTodas() || this.propias().length > 0);

  protected readonly zonas = signal<ZonaComun[]>([]);
  protected readonly restricciones = signal<RestriccionZonas[]>([]);
  protected readonly zonaId = signal<string | null>(null);
  protected readonly zona = computed(
    () => this.zonas().find((z) => z.id === this.zonaId()) ?? null,
  );
  protected readonly ocupacion = signal<FranjaOcupada[]>([]);
  protected readonly filtroEstado = signal<EstadoReserva | null>(null);
  protected readonly listado = signal<Reserva[]>([]);
  protected readonly tabla = new FiltroTabla<Reserva>(
    this.listado,
    [
      { clave: 'zona', titulo: 'Zona', valor: (r) => r.zonaNombre },
      { clave: 'fecha', titulo: 'Fecha', valor: (r) => `${r.fecha}T${r.horaInicio}`, filtro: 'ninguno' },
      { clave: 'unidad', titulo: 'Unidad', valor: (r) => r.unidadEtiqueta, filtro: 'texto' },
      { clave: 'valor', titulo: 'Valor', valor: (r) => (r.valor > 0 ? r.valor : null), filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (r) => NOMBRE_ESTADO_RESERVA[r.estado] },
    ],
    (r) => `${r.solicitanteNombre} ${r.motivo ?? ''}`,
  );
  protected readonly delDia = signal<ReservaPorteria[]>([]);
  /** Política de devolución del conjunto, para avisar cuánto se devuelve al cancelar. */
  private readonly politica = signal<TramoDevolucion[]>([]);
  protected readonly devolucionesPendientes = signal<Reserva[]>([]);
  /** Reserva cuya devolución se está registrando como pagada. */
  protected readonly pagando = signal<Reserva | null>(null);
  protected soporte: File | null = null;
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    fecha: ['', Validators.required],
    horaInicio: ['', Validators.required],
    horaFin: ['', Validators.required],
    asistentes: [1, [Validators.required, Validators.min(1)]],
    observaciones: [''],
    aceptoReglamento: [false, Validators.requiredTrue],
  });

  protected readonly pago = inject(NonNullableFormBuilder).group({
    medio: ['TRANSFERENCIA' as MedioPagoEgreso, Validators.required],
    fecha: ['', Validators.required],
    referencia: ['', [Validators.required, Validators.maxLength(200)]],
  });

  protected readonly calendario = computed<DiaOcupacion[]>(() => {
    const inicio = new Date(`${this.hoy}T00:00:00`);
    return Array.from({ length: DIAS_CALENDARIO }, (_, i) => {
      const fecha = aFechaLocal(
        new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + i),
      );
      return { fecha, franjas: this.ocupacion().filter((f) => f.fecha === fecha) };
    });
  });

  constructor() {
    effect(() => {
      const unidades = this.unidades();
      if (
        unidades.length > 0 &&
        !unidades.some((u) => u.id === this.formulario.controls.unidadId.value)
      ) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
    });
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargarZonas());
    });
    effect(() => {
      const estado = this.filtroEstado();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargarListado(estado));
    });
    effect(() => {
      const zonaId = this.zonaId();
      if (zonaId) untracked(() => void this.cargarOcupacion(zonaId));
    });
  }

  private hasta(): string {
    const inicio = new Date(`${this.hoy}T00:00:00`);
    return aFechaLocal(
      new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + DIAS_CALENDARIO - 1),
    );
  }

  private async cargarZonas(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [zonas, delDia, restricciones, politica] = await Promise.all([
        this.api.zonas(),
        this.esGuarda() ? this.api.reservasDelDia() : Promise.resolve([]),
        this.puedeListar() ? this.gestion.restricciones() : Promise.resolve([]),
        this.puedeListar() ? this.api.politicaDevolucion() : Promise.resolve([]),
      ]);
      this.zonas.set(zonas.filter((z) => z.activa));
      this.delDia.set(delDia);
      this.restricciones.set(restricciones);
      this.politica.set(politica);
      if (!this.zonas().some((z) => z.id === this.zonaId()))
        this.zonaId.set(this.zonas()[0]?.id ?? null);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async cargarListado(estado: EstadoReserva | null): Promise<void> {
    if (!this.puedeListar()) return;
    try {
      const [listado, pendientes] = await Promise.all([
        this.api.reservas({ estado: estado ?? undefined }),
        this.esAdmin() ? this.api.devoluciones('PENDIENTE') : Promise.resolve([]),
      ]);
      this.listado.set(listado);
      this.devolucionesPendientes.set(pendientes);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async cargarOcupacion(zonaId: string): Promise<void> {
    try {
      this.ocupacion.set(await this.api.ocupacion(zonaId, this.hoy, this.hasta()));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected cancelable(r: Reserva): boolean {
    if (r.estado !== 'PENDIENTE_PAGO' && r.estado !== 'CONFIRMADA') return false;
    if (this.esAdmin()) return true;
    return this.unidades().some((u) => u.id === r.unidadId) && r.fecha >= this.hoy;
  }

  protected async reservar(): Promise<void> {
    const zona = this.zona();
    if (!zona) return;
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      const reserva = await this.api.reservar({
        zonaId: zona.id,
        unidadId: v.unidadId,
        fecha: v.fecha,
        horaInicio: v.horaInicio,
        horaFin: v.horaFin,
        asistentes: Number(v.asistentes),
        observaciones: v.observaciones.trim() || null,
        aceptoReglamento: v.aceptoReglamento,
      });
      this.formulario.reset({ unidadId: v.unidadId, asistentes: 1 });
      this.avisos.open(
        reserva.estado === 'CONFIRMADA'
          ? 'Reserva confirmada.'
          : 'Reserva enviada a la administración para aprobación.',
        'Cerrar',
        { duration: 5000 },
      );
    });
  }

  protected async resolver(r: Reserva, aprobar: boolean): Promise<void> {
    let motivo: string | null = null;
    if (!aprobar) {
      motivo = await pedirTexto(this.dialogo, {
        titulo: 'Rechazar reserva',
        etiqueta: 'Motivo (se envía al residente)',
        accion: 'Rechazar',
        obligatorio: true,
      });
      if (motivo === null) return;
    }
    await this.ejecutar(() => this.api.resolverReserva(r.id, aprobar, motivo));
  }

  /** Lo que se devolvería al cancelar ahora una reserva pagada (el servidor lo confirma). */
  private avisoDevolucion(r: Reserva): string | undefined {
    if (!r.pagadaEn) return undefined;
    if (this.esAdmin()) {
      return `Si la administración cancela, se devuelve todo el alquiler (${this.pesos(r.valor)}).`;
    }
    const inicio = new Date(`${r.fecha}T${r.horaInicio}`);
    const estimada = estimarDevolucion(this.politica(), r.valor, inicio, new Date());
    if (!estimada) return undefined;
    const politica = `Política de devolución: ${describirPolitica(this.politica())}.`;
    return estimada.valor > 0
      ? `Si cancelas ahora se te devolverán ${this.pesos(estimada.valor)} (${estimada.porcentaje} %). ${politica}`
      : `Si cancelas ahora no hay devolución del alquiler. ${politica}`;
  }

  protected medioPago(medio: MedioPagoEgreso | null): string {
    return medio ? NOMBRE_MEDIO_PAGO_EGRESO[medio] : 'Pago';
  }

  protected async verSoporte(r: Reserva): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.soporteDevolucion(r.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected abrirPago(r: Reserva): void {
    this.soporte = null;
    this.pago.reset({ medio: 'TRANSFERENCIA', fecha: this.hoy, referencia: '' });
    this.pagando.set(r);
  }

  protected async registrarPago(r: Reserva): Promise<void> {
    if (this.pago.invalid) {
      this.pago.markAllAsTouched();
      return;
    }
    const v = this.pago.getRawValue();
    await this.ejecutar(async () => {
      await this.api.pagarDevolucion(
        r.id,
        { medio: v.medio, fecha: v.fecha, referencia: v.referencia.trim() },
        this.soporte,
      );
      this.pagando.set(null);
      this.avisos.open('Devolución registrada como pagada.', 'Cerrar', { duration: 5000 });
    });
  }

  protected async cancelar(r: Reserva): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Cancelar reserva',
      descripcion: this.avisoDevolucion(r),
      etiqueta: this.esAdmin() ? 'Motivo (se envía al residente)' : 'Motivo (opcional)',
      accion: 'Cancelar reserva',
      obligatorio: this.esAdmin(),
    });
    if (motivo === null) return;
    await this.ejecutar(() => this.api.cancelarReserva(r.id, motivo || null));
  }

  private async ejecutar(accion: () => Promise<unknown>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      const zonaId = this.zonaId();
      await Promise.all([
        this.cargarListado(this.filtroEstado()),
        zonaId ? this.cargarOcupacion(zonaId) : Promise.resolve(),
      ]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
