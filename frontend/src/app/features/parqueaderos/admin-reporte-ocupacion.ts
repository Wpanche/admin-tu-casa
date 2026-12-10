import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ParqueaderosApi, type Periodo } from '../../core/api/parqueaderos-api';
import type { ReporteOcupacion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AdminPeriodo } from './admin-periodo';
import { GraficoUsoHora, type UsoHora } from './grafico-uso-hora';
import { formatearMinutos } from './residente-formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

type CeldaMasUsada = ReporteOcupacion['celdasMasUsadas'][number];
type ExcesoTiempo = ReporteOcupacion['excesos'][number];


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
  imports: [DatePipe, MatProgressBarModule, AdminPeriodo, GraficoUsoHora, TABLA_FILTRABLE],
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
          <div class="mt-2 overflow-x-auto">
            <tc-grafico-uso-hora class="block min-w-[30rem]" [uso]="uso()" />
          </div>
          <details class="mt-2">
            <summary class="cursor-pointer">Ver los datos en tabla</summary>
            <div class="tc-tabla-contenedor" tabindex="0">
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
            <tc-barra-tabla [tabla]="tablaCeldas" etiqueta="Buscar celda" />
            <div class="tc-tabla-contenedor" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="celda" [tabla]="tablaCeldas">Celda</th>
                    <th scope="col" tcColumna="ocupaciones" [tabla]="tablaCeldas">Ocupaciones</th>
                    <th scope="col" tcColumna="tiempo" [tabla]="tablaCeldas">Tiempo total</th>
                  </tr>
                </thead>
                <tbody>
                  @for (c of tablaCeldas.filas(); track c.parqueaderoId) {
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
            <tc-barra-tabla [tabla]="tablaExcesos" etiqueta="Buscar por celda, unidad o placa" />
            <div class="tc-tabla-contenedor" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="celda" [tabla]="tablaExcesos">Celda</th>
                    <th scope="col" tcColumna="unidad" [tabla]="tablaExcesos">Unidad visitada</th>
                    <th scope="col" tcColumna="placa" [tabla]="tablaExcesos">Placa</th>
                    <th scope="col" tcColumna="ingreso" [tabla]="tablaExcesos">Ingreso</th>
                    <th scope="col" tcColumna="previsto" [tabla]="tablaExcesos">Debía salir</th>
                    <th scope="col" tcColumna="salida" [tabla]="tablaExcesos">Salida</th>
                  </tr>
                </thead>
                <tbody>
                  @for (e of tablaExcesos.filas(); track e.ocupacionId) {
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

  protected readonly minutos = formatearMinutos;

  protected readonly reporte = signal<ReporteOcupacion | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  private consulta = 0;

  protected readonly uso = computed(() => usoDeLas24Horas(this.reporte()?.usoPorHora ?? []));

  private readonly celdasMasUsadas = computed<CeldaMasUsada[]>(() => this.reporte()?.celdasMasUsadas ?? []);
  protected readonly tablaCeldas = new FiltroTabla<CeldaMasUsada>(this.celdasMasUsadas, [
    { clave: 'celda', titulo: 'Celda', valor: (c) => c.codigo, filtro: 'texto' },
    { clave: 'ocupaciones', titulo: 'Ocupaciones', valor: (c) => c.ocupaciones, filtro: 'ninguno' },
    { clave: 'tiempo', titulo: 'Tiempo total', valor: (c) => c.minutos, filtro: 'ninguno' },
  ]);

  private readonly excesos = computed<ExcesoTiempo[]>(() => this.reporte()?.excesos ?? []);
  protected readonly tablaExcesos = new FiltroTabla<ExcesoTiempo>(this.excesos, [
    { clave: 'celda', titulo: 'Celda', valor: (e) => e.codigo, filtro: 'texto' },
    { clave: 'unidad', titulo: 'Unidad visitada', valor: (e) => e.unidadEtiqueta, filtro: 'texto' },
    { clave: 'placa', titulo: 'Placa', valor: (e) => e.placa ?? '—', filtro: 'texto' },
    { clave: 'ingreso', titulo: 'Ingreso', valor: (e) => e.inicio, filtro: 'ninguno' },
    { clave: 'previsto', titulo: 'Debía salir', valor: (e) => e.finPrevisto, filtro: 'ninguno' },
    { clave: 'salida', titulo: 'Salida', valor: (e) => e.fin, filtro: 'ninguno' },
  ]);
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
