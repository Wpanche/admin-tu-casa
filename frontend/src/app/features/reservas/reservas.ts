import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { MatTimepickerModule } from '@angular/material/timepicker';
import { DatePipe, NgTemplateOutlet } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import {
  AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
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
import { pagarReserva } from './dialogo-pago-reserva';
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
import { porcentajeTexto } from '../../shared/formato';

/** Días que muestra el calendario de ocupación de una zona. */
const DIAS_CALENDARIO = 14;

interface DiaOcupacion {
  readonly fecha: string;
  readonly franjas: FranjaOcupada[];
  /** Dentro de la anticipación con que se reserva la zona. */
  readonly reservable: boolean;
}

/** Icono según el nombre de la zona (gimnasio, salón, piscina…). */
export function iconoZona(nombre: string): string {
  const n = nombre
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
  const reglas: [RegExp, string][] = [
    [/gym|gimnasio/, 'fitness_center'],
    [/piscina|pool/, 'pool'],
    [/bbq|asador|parrilla/, 'outdoor_grill'],
    [/cancha|futbol|tenis|squash|baloncesto|deport/, 'sports_soccer'],
    [/salon|social|comunal|evento|fiesta/, 'celebration'],
    [/juego|infantil|ninos/, 'toys'],
    [/sauna|turco|spa|jacuzzi/, 'hot_tub'],
    [/cowork|estudio|biblioteca|lectura/, 'menu_book'],
    [/terraza|kiosco|jardin|parque/, 'deck'],
  ];
  return reglas.find(([patron]) => patron.test(n))?.[1] ?? 'event_seat';
}

/** `HH:mm` de lo que entrega el selector de hora (texto `HH:mm[:ss]` o una fecha). */
function hora(valor: unknown): string {
  if (valor instanceof Date) {
    return `${String(valor.getHours()).padStart(2, '0')}:${String(valor.getMinutes()).padStart(2, '0')}`;
  }
  return typeof valor === 'string' ? valor.slice(0, 5) : '';
}

/**
 * Reservas de zonas comunes. El residente consulta la ocupación y reserva (el servidor valida
 * horario, cruces, capacidad y mora); la administración aprueba o rechaza las pendientes y
 * portería ve las del día.
 */
@Component({
  selector: 'tc-reservas',
  imports: [
    SELECTOR_FECHA,
    MatTimepickerModule,
    CampoArchivo,
    DatePipe,
    NgTemplateOutlet,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    RouterLink,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  styles: `
    .tc-zonas {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(14rem, 1fr));
      gap: 0.75rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-zona {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      width: 100%;
      min-height: 4.5rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
      background: var(--mat-sys-surface-container-lowest);
      color: inherit;
      font: inherit;
      text-align: start;
      cursor: pointer;
    }
    .tc-zona:hover {
      background: var(--mat-sys-surface-container-low);
    }
    .tc-zona:focus-visible,
    .tc-dia:focus-visible {
      outline: 2px solid var(--mat-sys-primary);
      outline-offset: 2px;
    }
    .tc-zona-elegida {
      border: 2px solid var(--mat-sys-primary);
      background: var(--mat-sys-surface-container-low);
    }
    .tc-zona-icono {
      display: grid;
      flex: none;
      place-items: center;
      width: 2.5rem;
      height: 2.5rem;
      border-radius: 0.75rem;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-zona-texto {
      display: grid;
      flex: 1;
      min-width: 0;
    }
    .tc-zona-nombre {
      font: var(--mat-sys-title-medium);
      overflow-wrap: anywhere;
    }
    .tc-zona-marca {
      flex: none;
      color: var(--mat-sys-primary);
    }
    .tc-reglas {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(10rem, 1fr));
      gap: 0.75rem 1.5rem;
      margin: 0 0 1rem;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font-variant-numeric: tabular-nums;
      }
    }
    .tc-paso {
      margin: 1.5rem 0 0.5rem;
      font: var(--mat-sys-title-medium);
    }
    .tc-dias {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(7.5rem, 1fr));
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-dia {
      display: block;
      width: 100%;
      height: 100%;
      padding: 0.75rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
      background: var(--mat-sys-surface-container-low);
      color: inherit;
      font: inherit;
      text-align: start;
    }
    button.tc-dia:not(:disabled) {
      cursor: pointer;
    }
    button.tc-dia:not(:disabled):hover {
      background: var(--mat-sys-surface-container);
    }
    .tc-dia:disabled {
      opacity: 0.6;
    }
    .tc-dia-elegido {
      border: 2px solid var(--mat-sys-primary);
      background: var(--mat-sys-surface-container-lowest);
    }
    .tc-resumen {
      margin: 0.5rem 0;
      padding: 0.75rem 1rem;
      border-radius: 0.75rem;
      background: var(--mat-sys-surface-container-low);
      font: var(--mat-sys-body-large);
    }
  `,
  template: `
    <header class="tc-encabezado">
      <div class="tc-encabezado-texto">
        <h1 class="tc-titulo-pagina">Zonas comunes</h1>
        <p class="tc-lema">
          Consulta la disponibilidad de cada zona y reserva el horario que necesitas.
        </p>
      </div>
    </header>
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
      <section aria-labelledby="hoy" class="tc-panel">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>today</mat-icon></span>
          <h2 id="hoy">Reservas de hoy</h2>
        </div>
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
      <section aria-labelledby="elegir-zona" class="tc-panel max-w-5xl">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>meeting_room</mat-icon></span>
          <h2 id="elegir-zona">{{ puedeReservar() ? '1. Elige la zona' : 'Zonas' }}</h2>
        </div>
        <ul class="tc-zonas" aria-labelledby="elegir-zona">
          @for (z of zonas(); track z.id) {
            <li>
              <button
                type="button"
                class="tc-zona"
                [class.tc-zona-elegida]="z.id === zonaId()"
                [attr.aria-pressed]="z.id === zonaId()"
                (click)="elegirZona(z.id)"
              >
                <span class="tc-zona-icono" aria-hidden="true"
                  ><mat-icon>{{ iconoZona(z.nombre) }}</mat-icon></span
                >
                <span class="tc-zona-texto">
                  <span class="tc-zona-nombre">{{ z.nombre }}</span>
                  <span class="tc-secundario text-sm"
                    >{{ z.horarioApertura.slice(0, 5) }}–{{ z.horarioCierre.slice(0, 5) }} ·
                    {{ z.valorAlquiler > 0 ? pesos(z.valorAlquiler) : 'Sin costo' }}</span
                  >
                </span>
                @if (z.id === zonaId()) {
                  <mat-icon class="tc-zona-marca" aria-hidden="true">check_circle</mat-icon>
                }
              </button>
            </li>
          }
        </ul>
      </section>
    }

    @if (zona(); as z) {
      <section aria-labelledby="zona-elegida" class="tc-panel max-w-5xl">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"
            ><mat-icon>{{ iconoZona(z.nombre) }}</mat-icon></span
          >
          <h2 id="zona-elegida">{{ z.nombre }}</h2>
          @if (z.esencial) {
            <span class="tc-pastilla tc-info">Zona esencial</span>
          }
        </div>
        <dl class="tc-reglas">
          <div>
            <dt>Horario</dt>
            <dd>
              {{ z.horarioApertura.slice(0, 5) }} a {{ z.horarioCierre.slice(0, 5) }}
              {{ z.horarioCierre <= z.horarioApertura ? 'del día siguiente' : '' }}
            </dd>
          </div>
          <div>
            <dt>Máximo por reserva</dt>
            <dd>{{ z.maxHoras }} {{ z.maxHoras === 1 ? 'hora' : 'horas' }}</dd>
          </div>
          <div>
            <dt>Capacidad</dt>
            <dd>{{ z.capacidad }} {{ z.capacidad === 1 ? 'persona' : 'personas' }}</dd>
          </div>
          <div>
            <dt>Se reserva</dt>
            <dd>
              hasta {{ z.anticipacionDias }} {{ z.anticipacionDias === 1 ? 'día' : 'días' }} antes
            </dd>
          </div>
          <div>
            <dt>Costo</dt>
            <dd>{{ z.valorAlquiler > 0 ? pesos(z.valorAlquiler) : 'Sin costo' }}</dd>
          </div>
          <div>
            <dt>Aprobación</dt>
            <dd>
              {{
                z.requiereAprobacion || z.valorAlquiler > 0
                  ? 'La aprueba la administración'
                  : 'Queda confirmada al reservar'
              }}
            </dd>
          </div>
        </dl>
        @if (z.descripcion) {
          <div class="tc-nota">
            <mat-icon>rule</mat-icon>
            <div>
              <p class="m-0 font-medium">Reglamento de uso</p>
              <p class="m-0 whitespace-pre-line">{{ z.descripcion }}</p>
            </div>
          </div>
        }

        <h3 id="disponibilidad" class="tc-paso">
          {{ puedeReservar() ? '2. Elige el día' : 'Disponibilidad' }}
        </h3>
        <ul class="tc-dias" [attr.aria-label]="'Disponibilidad de ' + z.nombre + ' por día'">
          @for (d of calendario(); track d.fecha) {
            <li>
              @if (puedeReservar()) {
                <button
                  type="button"
                  class="tc-dia"
                  [class.tc-dia-elegido]="d.fecha === fechaElegida()"
                  [attr.aria-pressed]="d.fecha === fechaElegida()"
                  [disabled]="!d.reservable"
                  (click)="elegirDia(d.fecha)"
                >
                  <ng-container *ngTemplateOutlet="contenidoDia; context: { $implicit: d }" />
                </button>
              } @else {
                <div class="tc-dia">
                  <ng-container *ngTemplateOutlet="contenidoDia; context: { $implicit: d }" />
                </div>
              }
            </li>
          }
        </ul>
        <ng-template #contenidoDia let-d>
          <strong class="block">{{ $any(d).fecha | date: 'EEE d MMM' }}</strong>
          @if (!$any(d).reservable) {
            <span class="tc-secundario text-sm">Aún no se reserva</span>
          } @else {
            @for (f of $any(d).franjas; track $index) {
              <span class="block text-sm" [class.font-medium]="f.propia">
                {{ f.horaInicio.slice(0, 5) }}–{{ f.horaFin.slice(0, 5) }}
                {{
                  f.propia ? '(tuya)' : f.estado !== 'CONFIRMADA' ? '(por confirmar)' : 'ocupado'
                }}
              </span>
            } @empty {
              <span class="tc-pastilla tc-ok mt-1">Libre</span>
            }
          }
        </ng-template>

        @if (puedeReservar()) {
          <h3 id="reservar" class="tc-paso">3. Completa la reserva de {{ z.nombre }}</h3>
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
              <mat-form-field class="min-w-40 flex-1">
                <mat-label>Fecha</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorFecha1"
                  formControlName="fecha"
                  [min]="hoy"
                  [max]="ultimoDia()"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
                <mat-datepicker #selectorFecha1 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="min-w-32 flex-1">
                <mat-label>Desde</mat-label>
                <input matInput [matTimepicker]="selectorHora1" formControlName="horaInicio" />
                <mat-timepicker-toggle
                  matIconSuffix
                  [for]="selectorHora1"
                  aria-label="Elegir la hora"
                />
                <mat-timepicker #selectorHora1 interval="30m" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="min-w-32 flex-1">
                <mat-label>Hasta</mat-label>
                <input matInput [matTimepicker]="selectorHora2" formControlName="horaFin" />
                <mat-timepicker-toggle
                  matIconSuffix
                  [for]="selectorHora2"
                  aria-label="Elegir la hora"
                />
                <mat-timepicker #selectorHora2 interval="30m" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-32">
                <mat-label>Asistentes</mat-label>
                <input
                  matInput
                  type="number"
                  formControlName="asistentes"
                  min="1"
                  [max]="z.capacidad"
                />
                <mat-hint>Hasta {{ z.capacidad }}</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-form-field>
              <mat-label>Observaciones (opcional)</mat-label>
              <textarea
                matInput
                formControlName="observaciones"
                rows="2"
                maxlength="1000"
              ></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-checkbox formControlName="aceptoReglamento"
              >Acepto el reglamento de uso de {{ z.nombre }}</mat-checkbox
            >
            @if (resumen(); as r) {
              <p class="tc-resumen" aria-live="polite">{{ r }}</p>
            }
            <div>
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Reservar {{ z.nombre }}
              </button>
            </div>
          </form>
        }
      </section>
    }

    @if (esAdmin()) {
      <section aria-labelledby="devoluciones" class="tc-panel max-w-5xl">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>currency_exchange</mat-icon></span>
          <h2 id="devoluciones">Devoluciones pendientes</h2>
        </div>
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
                <span class="tc-secundario block"
                  >{{ pct(r.devolucion?.porcentaje ?? 0) }} de {{ pesos(r.valor) }} ·
                  {{ r.estado === 'RECHAZADA' ? 'rechazada' : 'cancelada' }} el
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
                <mat-select
                  formControlName="medio"
                  (selectionChange)="pago.controls.referencia.updateValueAndValidity()"
                >
                  @for (m of medios; track m[0]) {
                    <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Fecha del pago</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorFecha2"
                  formControlName="fecha"
                  [max]="hoy"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
                <mat-datepicker #selectorFecha2 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>{{
                  pago.controls.medio.value === 'EFECTIVO' ? 'Referencia (opcional)' : 'Referencia'
                }}</mat-label>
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
      <section aria-labelledby="listado" class="tc-panel">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>event_note</mat-icon></span>
          <h2 id="listado" class="flex-1">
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
        <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Reservas" tabindex="0">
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
                    {{ r.unidadEtiqueta }}<br /><span class="tc-secundario"
                      >{{ r.solicitanteNombre }} · {{ r.asistentes }} asistentes</span
                    >
                  </td>
                  <td>
                    {{ r.valor > 0 ? pesos(r.valor) : '—' }}
                    @if (r.devolucion; as d) {
                      <br /><span class="tc-secundario">{{ textoDevolucion(d) }}</span>
                      @if (d.estado === 'PAGADA') {
                        <span class="tc-secundario block"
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
                    @if (r.estado === 'APROBADA' && r.pagoReportadoEn) {
                      <br /><span class="tc-pastilla tc-info mt-1">Pago por verificar</span>
                      @if (r.pagoReferencia) {
                        <span class="tc-secundario block"
                          >Transferencia {{ r.pagoReferencia }}</span
                        >
                      }
                    } @else if (r.estado === 'APROBADA' && r.pagoDevueltoMotivo) {
                      <br /><span class="tc-pastilla tc-mal mt-1">Pago no verificado</span>
                      <span class="tc-secundario block">{{ r.pagoDevueltoMotivo }}</span>
                    }
                    @if (r.motivo) {
                      <br /><span class="tc-secundario">{{ r.motivo }}</span>
                    }
                  </td>
                  <td class="whitespace-nowrap">
                    @if (puedePagar(r)) {
                      <button
                        mat-flat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="pagar(r)"
                      >
                        <mat-icon>payments</mat-icon> Pagar
                      </button>
                    }
                    @if (r.pagoReportadoEn) {
                      <button mat-button type="button" (click)="verComprobante(r)">
                        <mat-icon>receipt_long</mat-icon> Comprobante
                      </button>
                    }
                    @if (esAdmin() && r.estado === 'PENDIENTE_PAGO') {
                      <button
                        mat-flat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="resolver(r, true)"
                      >
                        Aprobar
                      </button>
                    }
                    @if (esAdmin() && r.estado === 'APROBADA' && r.pagoReportadoEn) {
                      <button
                        mat-flat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="resolver(r, true)"
                      >
                        Confirmar pago
                      </button>
                      <button
                        mat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="devolverPago(r)"
                      >
                        Devolver pago
                      </button>
                    }
                    @if (esAdmin() && (r.estado === 'PENDIENTE_PAGO' || r.estado === 'APROBADA')) {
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
  protected readonly pct = porcentajeTexto;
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
      {
        clave: 'fecha',
        titulo: 'Fecha',
        valor: (r) => `${r.fecha}T${r.horaInicio}`,
        filtro: 'ninguno',
      },
      { clave: 'unidad', titulo: 'Unidad', valor: (r) => r.unidadEtiqueta, filtro: 'texto' },
      {
        clave: 'valor',
        titulo: 'Valor',
        valor: (r) => (r.valor > 0 ? r.valor : null),
        filtro: 'ninguno',
      },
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
    // En efectivo no hay transacción ni consignación que citar: la referencia es opcional.
    referencia: [
      '',
      [
        (c: AbstractControl) =>
          c.parent?.get('medio')?.value === 'EFECTIVO' ? null : Validators.required(c),
        Validators.maxLength(200),
      ],
    ],
  });

  protected readonly iconoZona = iconoZona;
  /** Reserva quien vive en una unidad; la administración y portería solo consultan. */
  protected readonly puedeReservar = computed(() => this.unidades().length > 0);
  private readonly valores = toSignal(this.formulario.valueChanges, {
    initialValue: this.formulario.getRawValue(),
  });
  protected readonly fechaElegida = computed(() => this.valores().fecha ?? '');
  /** Último día que se puede reservar la zona elegida (su anticipación). */
  protected readonly ultimoDia = computed(() => {
    const zona = this.zona();
    if (!zona) return this.hoy;
    const inicio = new Date(`${this.hoy}T00:00:00`);
    return aFechaLocal(
      new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + zona.anticipacionDias),
    );
  });

  protected readonly calendario = computed<DiaOcupacion[]>(() => {
    const inicio = new Date(`${this.hoy}T00:00:00`);
    const ultimo = this.ultimoDia();
    return Array.from({ length: DIAS_CALENDARIO }, (_, i) => {
      const fecha = aFechaLocal(
        new Date(inicio.getFullYear(), inicio.getMonth(), inicio.getDate() + i),
      );
      return {
        fecha,
        franjas: this.ocupacion().filter((f) => f.fecha === fecha),
        reservable: fecha <= ultimo,
      };
    });
  });

  /** «Vas a reservar GYM el viernes 18 de diciembre de 07:00 a 09:00 para 2 personas.» */
  protected readonly resumen = computed(() => {
    const zona = this.zona();
    const v = this.valores();
    const desde = hora(v.horaInicio);
    const hasta = hora(v.horaFin);
    if (!zona || !v.fecha || !desde || !hasta) return null;
    const dia = new Intl.DateTimeFormat('es-CO', {
      weekday: 'long',
      day: 'numeric',
      month: 'long',
    }).format(new Date(`${v.fecha}T00:00:00`));
    const personas = Number(v.asistentes) || 1;
    return `Vas a reservar ${zona.nombre} el ${dia} de ${desde} a ${hasta} para ${personas} ${personas === 1 ? 'persona' : 'personas'}.`;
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

  protected elegirZona(id: string): void {
    this.zonaId.set(id);
    // La fecha elegida puede quedar fuera de la anticipación de la nueva zona.
    const fecha = this.formulario.controls.fecha.value;
    if (fecha && fecha > this.ultimoDia()) this.formulario.controls.fecha.setValue('');
  }

  protected elegirDia(fecha: string): void {
    this.formulario.controls.fecha.setValue(fecha);
    this.formulario.controls.fecha.markAsTouched();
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

  /** Quien vive en la unidad paga el alquiler pendiente; si ya lo reportó, espera la revisión. */
  protected puedePagar(r: Reserva): boolean {
    return (
      r.estado === 'APROBADA' &&
      r.valor > 0 &&
      !r.pagoReportadoEn &&
      r.fecha >= this.hoy &&
      this.unidades().some((u) => u.id === r.unidadId)
    );
  }

  protected async pagar(r: Reserva): Promise<void> {
    const actualizada = await pagarReserva(this.dialogo, this.api, r);
    if (!actualizada) return;
    this.avisos.open(
      'Comprobante enviado. Te avisaremos cuando la administración lo verifique.',
      'Cerrar',
      {
        duration: 6000,
      },
    );
    await this.ejecutar(async () => undefined);
  }

  protected async verComprobante(r: Reserva): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.comprobantePagoReserva(r.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async devolverPago(r: Reserva): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Devolver el pago',
      etiqueta: 'Por qué no se pudo verificar (se envía al residente)',
      accion: 'Devolver pago',
      obligatorio: true,
    });
    if (motivo === null) return;
    await this.ejecutar(() => this.api.devolverPagoReserva(r.id, motivo));
  }

  protected cancelable(r: Reserva): boolean {
    if (!['PENDIENTE_PAGO', 'APROBADA', 'CONFIRMADA'].includes(r.estado)) return false;
    if (this.esAdmin()) return true;
    return this.unidades().some((u) => u.id === r.unidadId) && r.fecha >= this.hoy;
  }

  protected async reservar(): Promise<void> {
    const zona = this.zona();
    if (!zona) return;
    const v = this.formulario.getRawValue();
    let creada = null as Reserva | null; // se asigna dentro de la acción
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
      creada = reserva;
      this.avisos.open(
        reserva.estado === 'CONFIRMADA'
          ? 'Reserva confirmada.'
          : reserva.estado === 'APROBADA'
            ? 'Reserva apartada. Paga el alquiler y envía el comprobante para confirmarla.'
            : reserva.valor > 0
              ? 'Reserva enviada a la administración. Cuando la apruebe, podrás pagarla.'
              : 'Reserva enviada a la administración para aprobación.',
        'Cerrar',
        { duration: 6000 },
      );
    });
    // Con alquiler, el pago se ofrece de una vez: la reserva vence si no se paga a tiempo.
    if (creada?.estado === 'APROBADA' && creada.valor > 0) await this.pagar(creada);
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
      ? `Si cancelas ahora se te devolverán ${this.pesos(estimada.valor)} (${porcentajeTexto(estimada.porcentaje)}). ${politica}`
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
        { medio: v.medio, fecha: v.fecha, referencia: v.referencia.trim() || null },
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
