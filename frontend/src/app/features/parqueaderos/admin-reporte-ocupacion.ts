import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ParqueaderosApi, type Periodo } from '../../core/api/parqueaderos-api';
import type { ReporteOcupacion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AdminPeriodo } from './admin-periodo';
import { formatearMinutos } from './residente-formato';

interface UsoHora {
  readonly hora: number;
  readonly residentes: number;
  readonly visitantes: number;
}

/** Geometría del gráfico (unidades del viewBox). */
const ANCHO_HORA = 30;
const BARRA = 12;
const MARGEN_IZQ = 36;
const MARGEN_SUP = 8;
const ALTO = 160;
const MARGEN_INF = 24;

/** Completa las 24 horas (las horas sin uso no vienen en la respuesta). */
export function usoDeLas24Horas(uso: readonly UsoHora[]): UsoHora[] {
  const porHora = new Map(uso.map((u) => [u.hora, u]));
  return Array.from(
    { length: 24 },
    (_, hora) => porHora.get(hora) ?? { hora, residentes: 0, visitantes: 0 },
  );
}

/** Reporte de ocupación: uso por hora (residentes y visitantes), celdas más usadas y tiempos excedidos. */
@Component({
  selector: 'tc-admin-reporte-ocupacion',
  imports: [DatePipe, MatProgressBarModule, AdminPeriodo],
  template: `
    <div class="flex flex-col gap-2 pt-4">
      <tc-admin-periodo (consultar)="consultar($event)" />
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (reporte(); as r) {
        <section aria-labelledby="uso-hora-titulo">
          <h2 id="uso-hora-titulo" class="mb-1 text-lg">Uso por hora del día</h2>
          <p class="m-0 text-sm">
            Ocupaciones activas en cada hora, sumadas en todo el periodo ({{
              r.desde | date: 'dd/MM/yyyy'
            }}
            – {{ r.hasta | date: 'dd/MM/yyyy' }}).
          </p>
          <div class="mt-2 flex flex-wrap gap-4 text-sm" aria-hidden="true">
            <span class="inline-flex items-center gap-1">
              <span
                class="inline-block h-3 w-3 rounded-sm"
                style="background: var(--mat-sys-primary)"
              ></span
              >Residentes
            </span>
            <span class="inline-flex items-center gap-1">
              <span
                class="inline-block h-3 w-3 rounded-sm"
                style="background: var(--mat-sys-tertiary)"
              ></span
              >Visitantes
            </span>
          </div>
          <div class="overflow-x-auto">
            <svg
              [attr.viewBox]="'0 0 ' + anchoSvg + ' ' + altoSvg"
              class="block w-full min-w-[36rem]"
              role="img"
              aria-labelledby="grafico-titulo grafico-desc"
            >
              <title id="grafico-titulo">Uso por hora: residentes y visitantes</title>
              <desc id="grafico-desc">{{ descripcion() }}</desc>
              @for (g of guias(); track g.valor) {
                <line
                  [attr.x1]="margenIzq"
                  [attr.x2]="anchoSvg"
                  [attr.y1]="g.y"
                  [attr.y2]="g.y"
                  stroke="var(--mat-sys-outline-variant)"
                  stroke-width="1"
                />
                <text
                  [attr.x]="margenIzq - 4"
                  [attr.y]="g.y + 4"
                  text-anchor="end"
                  font-size="10"
                  fill="currentColor"
                >
                  {{ g.valor }}
                </text>
              }
              @for (u of uso(); track u.hora) {
                <rect
                  [attr.x]="xHora(u.hora) + 2"
                  [attr.y]="y(u.residentes)"
                  [attr.width]="barra"
                  [attr.height]="alto(u.residentes)"
                  rx="2"
                  fill="var(--mat-sys-primary)"
                >
                  <title>{{ u.hora }}:00 · residentes: {{ u.residentes }}</title>
                </rect>
                <rect
                  [attr.x]="xHora(u.hora) + 2 + barra + 2"
                  [attr.y]="y(u.visitantes)"
                  [attr.width]="barra"
                  [attr.height]="alto(u.visitantes)"
                  rx="2"
                  fill="var(--mat-sys-tertiary)"
                >
                  <title>{{ u.hora }}:00 · visitantes: {{ u.visitantes }}</title>
                </rect>
                @if (u.hora % 3 === 0) {
                  <text
                    [attr.x]="xHora(u.hora) + anchoHora / 2"
                    [attr.y]="altoSvg - 6"
                    text-anchor="middle"
                    font-size="10"
                    fill="currentColor"
                  >
                    {{ u.hora }}h
                  </text>
                }
              }
            </svg>
          </div>
          <details class="mt-2">
            <summary class="cursor-pointer">Ver los datos en tabla</summary>
            <div class="overflow-x-auto">
              <table class="tc-tabla w-full">
                <caption class="sr-only">
                  Uso por hora del día
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Hora</th>
                    <th scope="col">Residentes</th>
                    <th scope="col">Visitantes</th>
                  </tr>
                </thead>
                <tbody>
                  @for (u of uso(); track u.hora) {
                    <tr>
                      <th scope="row">{{ u.hora }}:00 – {{ u.hora }}:59</th>
                      <td>{{ u.residentes }}</td>
                      <td>{{ u.visitantes }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </details>
        </section>

        <section aria-labelledby="mas-usadas-titulo">
          <h2 id="mas-usadas-titulo" class="mb-1 mt-4 text-lg">Celdas más usadas</h2>
          @if (r.celdasMasUsadas.length === 0) {
            <p>No hubo ocupaciones en el periodo.</p>
          } @else {
            <div class="overflow-x-auto">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Celda</th>
                    <th scope="col">Ocupaciones</th>
                    <th scope="col">Tiempo total</th>
                  </tr>
                </thead>
                <tbody>
                  @for (c of r.celdasMasUsadas; track c.parqueaderoId) {
                    <tr>
                      <td>{{ c.codigo }}</td>
                      <td>{{ c.ocupaciones }}</td>
                      <td>{{ minutos(c.minutos) }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>

        <section aria-labelledby="excesos-titulo">
          <h2 id="excesos-titulo" class="mb-1 mt-4 text-lg">Visitantes que excedieron el tiempo</h2>
          @if (r.excesos.length === 0) {
            <p>Ningún visitante excedió el tiempo permitido en el periodo.</p>
          } @else {
            <div class="overflow-x-auto">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Celda</th>
                    <th scope="col">Unidad visitada</th>
                    <th scope="col">Placa</th>
                    <th scope="col">Ingreso</th>
                    <th scope="col">Debía salir</th>
                    <th scope="col">Salida</th>
                  </tr>
                </thead>
                <tbody>
                  @for (e of r.excesos; track e.ocupacionId) {
                    <tr>
                      <td>{{ e.codigo }}</td>
                      <td>{{ e.unidadEtiqueta }}</td>
                      <td>{{ e.placa ?? '—' }}</td>
                      <td>{{ e.inicio | date: 'dd/MM/yyyy HH:mm' }}</td>
                      <td>{{ e.finPrevisto | date: 'dd/MM/yyyy HH:mm' }}</td>
                      <td>
                        {{ e.fin ? (e.fin | date: 'dd/MM/yyyy HH:mm') : 'Sigue en la celda' }}
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>
      }
    </div>
  `,
})
export class AdminReporteOcupacion {
  private readonly api = inject(ParqueaderosApi);

  protected readonly anchoHora = ANCHO_HORA;
  protected readonly barra = BARRA;
  protected readonly margenIzq = MARGEN_IZQ;
  protected readonly anchoSvg = MARGEN_IZQ + 24 * ANCHO_HORA;
  protected readonly altoSvg = MARGEN_SUP + ALTO + MARGEN_INF;
  protected readonly minutos = formatearMinutos;

  protected readonly reporte = signal<ReporteOcupacion | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  private consulta = 0;

  protected readonly uso = computed(() => usoDeLas24Horas(this.reporte()?.usoPorHora ?? []));
  private readonly maximo = computed(() =>
    Math.max(1, ...this.uso().flatMap((u) => [u.residentes, u.visitantes])),
  );
  protected readonly guias = computed(() => {
    const max = this.maximo();
    const valores = [...new Set([0, Math.round(max / 2), max])];
    return valores.map((valor) => ({ valor, y: this.y(valor) }));
  });
  protected readonly descripcion = computed(() => {
    const uso = this.uso();
    const pico = (campo: 'residentes' | 'visitantes'): string => {
      const mayor = uso.reduce((a, b) => (b[campo] > a[campo] ? b : a), uso[0]);
      return mayor[campo] === 0 ? 'sin uso' : `pico a las ${mayor.hora}:00 con ${mayor[campo]}`;
    };
    return `Barras por hora de 0 a 23. Residentes: ${pico('residentes')}. Visitantes: ${pico('visitantes')}.`;
  });

  protected xHora(hora: number): number {
    return MARGEN_IZQ + hora * ANCHO_HORA;
  }

  protected alto(valor: number): number {
    return (valor / this.maximo()) * ALTO;
  }

  protected y(valor: number): number {
    return MARGEN_SUP + ALTO - this.alto(valor);
  }

  protected async consultar(periodo: Periodo): Promise<void> {
    const consulta = ++this.consulta;
    this.cargando.set(true);
    this.error.set('');
    try {
      const reporte = await this.api.reporteOcupacion(periodo);
      if (consulta === this.consulta) this.reporte.set(reporte);
    } catch (error) {
      if (consulta === this.consulta) this.error.set(mensajeDeError(error));
    } finally {
      if (consulta === this.consulta) this.cargando.set(false);
    }
  }
}
