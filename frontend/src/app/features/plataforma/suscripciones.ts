import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { SuscripcionesApi } from '../../core/api/suscripciones-api';
import type { EstadoSuscripcion, MetricasPlataforma, Suscripcion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_SUSCRIPCION, NOMBRE_PERIODICIDAD } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

const ESTADOS: readonly EstadoSuscripcion[] = [
  'PRUEBA',
  'ACTIVA',
  'EN_MORA',
  'SUSPENDIDA',
  'CANCELADA',
];

/** SUPER_ADMIN: métricas globales de la plataforma y la lista de suscripciones de los conjuntos. */
@Component({
  selector: 'tc-suscripciones',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Suscripciones</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (metricas(); as m) {
      <section aria-label="Métricas de la plataforma" class="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Conjuntos activos</p>
          <p class="m-0 text-2xl" data-metrica="conjuntos">{{ m.conjuntosActivos }}</p>
        </article>
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Viviendas en conjuntos activos</p>
          <p class="m-0 text-2xl">{{ m.viviendasTotales }}</p>
        </article>
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Ingreso recurrente mensual</p>
          <p class="m-0 text-2xl">{{ pesos(m.ingresosRecurrentesMensuales) }}</p>
        </article>
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Saldo vencido</p>
          <p class="m-0 text-2xl">{{ pesos(m.saldoVencido) }}</p>
        </article>
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Recaudado este mes</p>
          <p class="m-0 text-2xl">{{ pesos(m.recaudadoMes) }}</p>
        </article>
        <article class="tc-tarjeta">
          <p class="m-0 text-sm">Suscripciones por estado</p>
          <ul class="m-0 list-none p-0 text-sm">
            @for (e of estados; track e) {
              <li>{{ nombresEstado[e] }}: {{ m.suscripciones[e] ?? 0 }}</li>
            }
            <li data-metrica="sin-suscripcion">Sin suscripción: {{ m.sinSuscripcion.length }}</li>
          </ul>
        </article>
      </section>

      @if (m.sinSuscripcion.length > 0) {
        <section class="mt-6" aria-labelledby="sin-suscripcion">
          <h2 id="sin-suscripcion" class="text-lg">Conjuntos sin suscripción</h2>
          <p class="text-sm">
            Están en prueba desde su creación. Al terminar la prueba, su administración queda en
            solo lectura hasta que crees la suscripción desde el conjunto.
          </p>
          <ul class="m-0 list-none p-0">
            @for (c of m.sinSuscripcion; track c.id) {
              <li class="flex flex-wrap items-center gap-2">
                <a mat-button [routerLink]="['/plataforma/conjuntos', c.id]">{{ c.nombre }}</a>
                @if (c.graciaHasta) {
                  <span class="tc-pastilla" [class.tc-mal]="c.graciaHasta < hoy">
                    {{ c.graciaHasta < hoy ? 'Prueba terminada el' : 'En prueba hasta el' }}
                    {{ c.graciaHasta | date: 'dd/MM/yyyy' }}
                  </span>
                }
              </li>
            }
          </ul>
        </section>
      }
    }

    <section class="mt-6" aria-labelledby="lista-suscripciones">
      <h2 id="lista-suscripciones" class="text-lg">Conjuntos suscritos</h2>
      <p class="text-sm">
        Para crear una suscripción entra al conjunto desde
        <a routerLink="/plataforma/conjuntos">Conjuntos</a>.
      </p>
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar conjunto" />
      <div class="tc-tabla-contenedor" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="conjunto" [tabla]="tabla">Conjunto</th>
              <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
              <th scope="col" tcColumna="periodicidad" [tabla]="tabla">Periodicidad</th>
              <th scope="col" tcColumna="inicio" [tabla]="tabla">Inicio</th>
              <th scope="col" tcColumna="finPrueba" [tabla]="tabla">Fin de la prueba</th>
              <th scope="col"><span class="sr-only">Acciones</span></th>
            </tr>
          </thead>
          <tbody>
            @for (s of tabla.filas(); track s.id) {
              <tr>
                <td>{{ s.conjuntoNombre }}</td>
                <td>{{ nombresEstado[s.estado] }}</td>
                <td>{{ nombresPeriodicidad[s.periodicidad] }}</td>
                <td>{{ s.fechaInicio | date: 'dd/MM/yyyy' }}</td>
                <td>{{ s.finPrueba ? (s.finPrueba | date: 'dd/MM/yyyy') : '—' }}</td>
                <td>
                  <a mat-button [routerLink]="['/plataforma/conjuntos', s.conjuntoId]">Ver</a>
                </td>
              </tr>
            } @empty {
              @if (suscripciones().length === 0) {
                <tr>
                  <td colspan="6">Aún no hay suscripciones.</td>
                </tr>
              }
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Suscripciones implements OnInit {
  private readonly api = inject(SuscripcionesApi);
  protected readonly pesos = pesos;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly estados = ESTADOS;
  protected readonly nombresEstado = NOMBRE_ESTADO_SUSCRIPCION;
  protected readonly nombresPeriodicidad = NOMBRE_PERIODICIDAD;
  protected readonly metricas = signal<MetricasPlataforma | null>(null);
  protected readonly suscripciones = signal<Suscripcion[]>([]);
  protected readonly tabla = new FiltroTabla<Suscripcion>(this.suscripciones, [
    { clave: 'conjunto', titulo: 'Conjunto', valor: (s) => s.conjuntoNombre, filtro: 'texto' },
    { clave: 'estado', titulo: 'Estado', valor: (s) => NOMBRE_ESTADO_SUSCRIPCION[s.estado] },
    { clave: 'periodicidad', titulo: 'Periodicidad', valor: (s) => NOMBRE_PERIODICIDAD[s.periodicidad] },
    { clave: 'inicio', titulo: 'Inicio', valor: (s) => s.fechaInicio, filtro: 'ninguno' },
    { clave: 'finPrueba', titulo: 'Fin de la prueba', valor: (s) => s.finPrueba, filtro: 'ninguno' },
  ]);
  protected readonly cargando = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      const [metricas, suscripciones] = await Promise.all([
        this.api.metricas(),
        this.api.suscripciones(),
      ]);
      this.metricas.set(metricas);
      this.suscripciones.set(suscripciones);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }
}
