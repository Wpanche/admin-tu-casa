import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import type { FichaUnidad as Ficha, TipoCorrespondencia, VisitaPorteria } from '../../core/api/tipos';
import {
  ICONO_CORRESPONDENCIA,
  NOMBRE_ESTADO_TRASTEO,
  NOMBRE_ESTADO_VISITA,
  NOMBRE_TIPO_CORRESPONDENCIA,
  NOMBRE_TIPO_RESIDENTE,
  NOMBRE_TIPO_TRASTEO,
} from '../../shared/etiquetas';
import { AccionesPorteria } from './acciones-porteria';

/** Ficha de una unidad en portería: residentes, vehículos, visitas, correspondencia y trasteos. */
@Component({
  selector: 'tc-ficha-unidad',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  template: `
    @let f = ficha();
    <header class="flex flex-wrap items-center gap-2">
      <h2 class="m-0 flex-1 text-xl">{{ f.unidad.torreBloque }} {{ f.unidad.numero }}</h2>
      <button mat-flat-button type="button" (click)="acciones.llamar(f.unidad.id)"><mat-icon>call</mat-icon> Llamar</button>
      <button mat-stroked-button type="button" (click)="ejecutar(acciones.visitanteSinAutorizacion(f.unidad))">
        <mat-icon>person_add</mat-icon> Visitante sin autorización
      </button>
      <button mat-stroked-button type="button" (click)="ejecutar(acciones.accesoManual(f.unidad))">
        <mat-icon>delivery_dining</mat-icon> Domicilio o proveedor
      </button>
    </header>

    <section class="mt-3" aria-label="Recibir correspondencia">
      <h3 class="m-0 text-base">Recibir correspondencia</h3>
      <div class="mt-1 flex flex-wrap gap-2">
        @for (t of tiposCorrespondencia; track t) {
          <button mat-stroked-button type="button" (click)="ejecutar(acciones.recibirCorrespondencia(f.unidad, t))">
            <mat-icon>{{ iconos[t] }}</mat-icon> {{ nombresCorrespondencia[t] }}
          </button>
        }
      </div>
    </section>

    <div class="mt-4 grid gap-4 md:grid-cols-2">
      <section>
        <h3 class="m-0 text-base">Residentes</h3>
        <ul class="m-0 pl-5">
          @for (r of f.residentes; track $index) {
            <li>{{ r.nombre }}{{ r.tipo ? ' · ' + tiposResidente[r.tipo] : '' }}</li>
          } @empty {
            <li>Sin residentes registrados.</li>
          }
        </ul>
        <h3 class="mb-0 mt-3 text-base">Vehículos</h3>
        <ul class="m-0 pl-5">
          @for (v of f.vehiculos; track v.id) {
            <li><strong class="font-mono">{{ v.placa }}</strong> {{ v.marcaColor ?? '' }}</li>
          } @empty {
            <li>Sin vehículos.</li>
          }
        </ul>
      </section>

      <section>
        <h3 class="m-0 text-base">Visitas autorizadas</h3>
        <ul class="m-0 list-none p-0">
          @for (v of f.visitas; track v.id) {
            <li class="flex items-center gap-2 py-1">
              <span class="flex-1">
                {{ v.nombreVisitante }} · {{ estadosVisita[v.estado] }}
                <span class="text-sm opacity-70">hasta {{ v.fechaFin | date: 'dd/MM HH:mm' }}</span>
              </span>
              <button mat-button type="button" (click)="validar(v)">Validar</button>
            </li>
          } @empty {
            <li>Sin visitas vigentes.</li>
          }
        </ul>
        <h3 class="mb-0 mt-3 text-base">Correspondencia en portería</h3>
        <ul class="m-0 list-none p-0">
          @for (c of pendientes(); track c.id) {
            <li class="flex items-center gap-2 py-1">
              <mat-icon aria-hidden="true">{{ iconos[c.tipo] }}</mat-icon>
              <span class="flex-1">
                {{ nombresCorrespondencia[c.tipo] }} {{ c.remitente ? '· ' + c.remitente : '' }}
                <span class="text-sm opacity-70">{{ c.fechaRecepcion | date: 'dd/MM HH:mm' }}</span>
              </span>
              <button mat-button type="button" (click)="ejecutar(acciones.entregarCorrespondencia(c))">Entregar</button>
            </li>
          } @empty {
            <li>Nada pendiente.</li>
          }
        </ul>
        @if (f.trasteos.length > 0) {
          <h3 class="mb-0 mt-3 text-base">Trasteos</h3>
          <ul class="m-0 pl-5">
            @for (t of f.trasteos; track t.id) {
              <li>
                {{ tiposTrasteo[t.tipo] }} · {{ t.fecha | date: 'dd/MM' }} {{ t.horaInicio.slice(0, 5) }}–{{ t.horaFin.slice(0, 5) }}
                · {{ estadosTrasteo[t.estado] }}
              </li>
            }
          </ul>
        }
      </section>
    </div>
  `,
})
export class FichaUnidad {
  readonly ficha = input.required<Ficha>();
  readonly cambio = output<void>();

  protected readonly acciones = inject(AccionesPorteria);
  protected readonly tiposCorrespondencia = Object.keys(NOMBRE_TIPO_CORRESPONDENCIA) as TipoCorrespondencia[];
  protected readonly iconos = ICONO_CORRESPONDENCIA;
  protected readonly nombresCorrespondencia = NOMBRE_TIPO_CORRESPONDENCIA;
  protected readonly tiposResidente = NOMBRE_TIPO_RESIDENTE;
  protected readonly estadosVisita = NOMBRE_ESTADO_VISITA;
  protected readonly estadosTrasteo = NOMBRE_ESTADO_TRASTEO;
  protected readonly tiposTrasteo = NOMBRE_TIPO_TRASTEO;
  protected readonly pendientes = computed(() => this.ficha().correspondencia.filter((c) => c.estado === 'EN_PORTERIA'));

  protected async validar(visita: VisitaPorteria): Promise<void> {
    await this.ejecutar(this.acciones.abrirVisita(visita, 'BUSQUEDA_UNIDAD'));
  }

  protected async ejecutar(accion: Promise<boolean>): Promise<void> {
    if (await accion) this.cambio.emit();
  }
}
