import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ParqueaderosApi, type Periodo } from '../../core/api/parqueaderos-api';
import type { ResumenRecaudo, TurnoCaja } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AdminPeriodo } from './admin-periodo';
import {
  describirEstadoPago,
  formatearMinutos,
  formatearPesos,
  NOMBRE_ESTADO_COBRO,
  NOMBRE_METODO_PAGO,
} from './residente-formato';
import { Vacio } from '../../shared/vacio';
import { guardarArchivo } from '../../shared/descargas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

type LineaRecaudo = ResumenRecaudo['lineas'][number];

/** Recaudo de parqueaderos por periodo: totales por método, detalle, CSV y turnos de caja. */
@Component({
  selector: 'tc-admin-recaudo',
  imports: [DatePipe, MatButtonModule, MatIconModule, MatProgressBarModule, AdminPeriodo, Vacio, TABLA_FILTRABLE],
  template: `
    <div class="flex flex-col gap-2 pt-4">
      <div class="flex flex-wrap items-center gap-3">
        <tc-admin-periodo (consultar)="consultar($event)" />
        <button
          mat-stroked-button
          type="button"
          [disabled]="!periodo() || descargando()"
          (click)="descargarCsv()"
        >
          <mat-icon>download</mat-icon>
          Descargar CSV
        </button>
      </div>
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (resumen(); as r) {
        <section aria-labelledby="totales-titulo">
          <h2 id="totales-titulo" class="mb-1 text-lg">Totales del periodo</h2>
          <dl class="m-0 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            @for (t of totales(); track t.etiqueta) {
              <div class="rounded-lg border border-solid p-3">
                <dt class="text-sm">{{ t.etiqueta }}</dt>
                <dd class="m-0 text-xl font-medium">{{ pesos(t.valor) }}</dd>
              </div>
            }
          </dl>
        </section>

        <section aria-labelledby="lineas-titulo">
          <h2 id="lineas-titulo" class="mb-1 mt-4 text-lg">Cobros ({{ r.lineas.length }})</h2>
          @if (r.lineas.length === 0) {
            <p>No hubo cobros en el periodo.</p>
          } @else {
            <tc-barra-tabla [tabla]="tablaCobros" etiqueta="Buscar por consecutivo, unidad o placa" />
            <div class="tc-tabla-contenedor max-h-[32rem]" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="consecutivo" [tabla]="tablaCobros">Consecutivo</th>
                    <th scope="col" tcColumna="salida" [tabla]="tablaCobros">Salida</th>
                    <th scope="col" tcColumna="celda" [tabla]="tablaCobros">Celda</th>
                    <th scope="col" tcColumna="unidad" [tabla]="tablaCobros">Unidad visitada</th>
                    <th scope="col" tcColumna="placa" [tabla]="tablaCobros">Placa</th>
                    <th scope="col" tcColumna="tiempo" [tabla]="tablaCobros">Tiempo cobrado</th>
                    <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaCobros">Valor</th>
                    <th scope="col" tcColumna="estado" [tabla]="tablaCobros">Estado</th>
                    <th scope="col" tcColumna="pago" [tabla]="tablaCobros">Pago</th>
                    <th scope="col" tcColumna="guarda" [tabla]="tablaCobros">Guarda</th>
                  </tr>
                </thead>
                <tbody>
                  @for (l of tablaCobros.filas(); track l.cobro.id) {
                    <tr>
                      <td>{{ l.cobro.consecutivo }}</td>
                      <td>{{ l.cobro.salida | date: 'dd/MM/yyyy HH:mm' }}</td>
                      <td>{{ l.cobro.parqueaderoCodigo }}</td>
                      <td>{{ l.cobro.unidadEtiqueta }}</td>
                      <td>{{ l.cobro.placa ?? '—' }}</td>
                      <td>{{ minutos(l.cobro.minutosCobrados) }}</td>
                      <td class="tc-num">{{ pesos(l.cobro.valorFinal) }}</td>
                      <td>
                        {{ estadosCobro[l.cobro.estado] }}
                        @if (l.cobro.motivoExoneracion) {
                          <br /><span class="text-sm">{{ l.cobro.motivoExoneracion }}</span>
                        }
                      </td>
                      <td>
                        @if (l.pago; as p) {
                          {{ metodos[p.metodo] }} · {{ estadoPago(p) }}
                          @if (p.referenciaTransferencia) {
                            <br /><span class="text-sm">Ref. {{ p.referenciaTransferencia }}</span>
                          }
                        } @else {
                          —
                        }
                      </td>
                      <td>{{ l.guardaNombre ?? '—' }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>
      }

      @if (turnos(); as ts) {
        <section aria-labelledby="turnos-titulo">
          <h2 id="turnos-titulo" class="mb-1 mt-4 text-lg">Turnos de caja</h2>
          @if (ts.length === 0) {
            <tc-vacio icono="point_of_sale">No hay turnos de caja desde el inicio del periodo.</tc-vacio>
          } @else {
            <tc-barra-tabla [tabla]="tablaTurnos" etiqueta="Buscar por guarda u observaciones" />
            <div class="tc-tabla-contenedor" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="guarda" [tabla]="tablaTurnos">Guarda</th>
                    <th scope="col" tcColumna="apertura" [tabla]="tablaTurnos">Apertura</th>
                    <th scope="col" tcColumna="cierre" [tabla]="tablaTurnos">Cierre</th>
                    <th scope="col" tcColumna="esperado" [tabla]="tablaTurnos">Esperado</th>
                    <th scope="col" tcColumna="entregado" [tabla]="tablaTurnos">Entregado</th>
                    <th scope="col" tcColumna="diferencia" [tabla]="tablaTurnos">Diferencia</th>
                    <th scope="col" tcColumna="recibido" [tabla]="tablaTurnos">Recibido</th>
                    <th scope="col" tcColumna="observaciones" [tabla]="tablaTurnos">Observaciones</th>
                  </tr>
                </thead>
                <tbody>
                  @for (t of tablaTurnos.filas(); track t.id) {
                    <tr>
                      <td>{{ t.guardaNombre }}</td>
                      <td>{{ t.apertura | date: 'dd/MM/yyyy HH:mm' }}</td>
                      <td>{{ t.cierre ? (t.cierre | date: 'dd/MM/yyyy HH:mm') : 'Abierto' }}</td>
                      <td>{{ t.efectivoEsperado === null ? '—' : pesos(t.efectivoEsperado) }}</td>
                      <td>{{ t.efectivoEntregado === null ? '—' : pesos(t.efectivoEntregado) }}</td>
                      <td [class.tc-error]="(t.diferencia ?? 0) !== 0">
                        {{ t.diferencia === null ? '—' : pesos(t.diferencia) }}
                      </td>
                      <td>
                        @if (t.recibidoPorNombre) {
                          {{ t.recibidoPorNombre }} · {{ t.recibidoEn | date: 'dd/MM/yyyy HH:mm' }}
                        } @else if (t.cierre) {
                          Pendiente
                        } @else {
                          —
                        }
                      </td>
                      <td>{{ t.observaciones ?? '—' }}</td>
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
export class AdminRecaudo {
  private readonly api = inject(ParqueaderosApi);

  protected readonly pesos = formatearPesos;
  protected readonly minutos = formatearMinutos;
  protected readonly estadoPago = describirEstadoPago;
  protected readonly estadosCobro = NOMBRE_ESTADO_COBRO;
  protected readonly metodos = NOMBRE_METODO_PAGO;

  protected readonly periodo = signal<Periodo | null>(null);
  protected readonly resumen = signal<ResumenRecaudo | null>(null);
  protected readonly turnos = signal<TurnoCaja[] | null>(null);
  protected readonly cargando = signal(false);
  protected readonly descargando = signal(false);
  protected readonly error = signal('');
  private consulta = 0;

  private readonly lineas = computed<LineaRecaudo[]>(() => this.resumen()?.lineas ?? []);
  protected readonly tablaCobros = new FiltroTabla<LineaRecaudo>(
    this.lineas,
    [
      { clave: 'consecutivo', titulo: 'Consecutivo', valor: (l) => l.cobro.consecutivo, filtro: 'texto' },
      { clave: 'salida', titulo: 'Salida', valor: (l) => l.cobro.salida, filtro: 'ninguno' },
      { clave: 'celda', titulo: 'Celda', valor: (l) => l.cobro.parqueaderoCodigo, filtro: 'texto' },
      { clave: 'unidad', titulo: 'Unidad visitada', valor: (l) => l.cobro.unidadEtiqueta, filtro: 'texto' },
      { clave: 'placa', titulo: 'Placa', valor: (l) => l.cobro.placa ?? '—', filtro: 'texto' },
      { clave: 'tiempo', titulo: 'Tiempo cobrado', valor: (l) => l.cobro.minutosCobrados, filtro: 'ninguno' },
      { clave: 'valor', titulo: 'Valor', valor: (l) => l.cobro.valorFinal, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (l) => this.estadosCobro[l.cobro.estado] },
      {
        clave: 'pago',
        titulo: 'Pago',
        valor: (l) => (l.pago ? `${this.metodos[l.pago.metodo]} · ${this.estadoPago(l.pago)}` : '—'),
      },
      { clave: 'guarda', titulo: 'Guarda', valor: (l) => l.guardaNombre ?? '—' },
    ],
    (l) => `${l.cobro.motivoExoneracion ?? ''} ${l.pago?.referenciaTransferencia ?? ''}`,
  );

  private readonly listaTurnos = computed<TurnoCaja[]>(() => this.turnos() ?? []);
  protected readonly tablaTurnos = new FiltroTabla<TurnoCaja>(this.listaTurnos, [
    { clave: 'guarda', titulo: 'Guarda', valor: (t) => t.guardaNombre },
    { clave: 'apertura', titulo: 'Apertura', valor: (t) => t.apertura, filtro: 'ninguno' },
    { clave: 'cierre', titulo: 'Cierre', valor: (t) => t.cierre, filtro: 'ninguno' },
    { clave: 'esperado', titulo: 'Esperado', valor: (t) => t.efectivoEsperado, filtro: 'ninguno' },
    { clave: 'entregado', titulo: 'Entregado', valor: (t) => t.efectivoEntregado, filtro: 'ninguno' },
    { clave: 'diferencia', titulo: 'Diferencia', valor: (t) => t.diferencia, filtro: 'ninguno' },
    {
      clave: 'recibido',
      titulo: 'Recibido',
      valor: (t) => t.recibidoPorNombre ?? (t.cierre ? 'Pendiente' : '—'),
    },
    { clave: 'observaciones', titulo: 'Observaciones', valor: (t) => t.observaciones ?? '—', filtro: 'texto' },
  ]);

  protected readonly totales = computed(() => {
    const r = this.resumen();
    if (!r) return [];
    return [
      { etiqueta: 'Efectivo', valor: r.totalEfectivo },
      { etiqueta: 'Wompi', valor: r.totalWompi },
      { etiqueta: 'Llave Bre-B conciliada', valor: r.totalLlave },
      { etiqueta: 'Llave Bre-B por conciliar', valor: r.totalLlavePorConciliar },
      { etiqueta: 'Cargado a unidades', valor: r.totalCargadoAUnidades },
      { etiqueta: 'Exonerado', valor: r.totalExonerado },
    ];
  });

  protected async consultar(periodo: Periodo): Promise<void> {
    const consulta = ++this.consulta;
    this.periodo.set(periodo);
    this.cargando.set(true);
    this.error.set('');
    try {
      const [resumen, turnos] = await Promise.all([
        this.api.recaudo(periodo),
        this.api.turnos(periodo.desde),
      ]);
      if (consulta !== this.consulta) return;
      this.resumen.set(resumen);
      this.turnos.set(turnos.filter((t) => new Date(t.apertura) < new Date(periodo.hasta)));
    } catch (error) {
      if (consulta === this.consulta) this.error.set(mensajeDeError(error));
    } finally {
      if (consulta === this.consulta) this.cargando.set(false);
    }
  }

  protected async descargarCsv(): Promise<void> {
    const periodo = this.periodo();
    if (!periodo) return;
    this.descargando.set(true);
    this.error.set('');
    try {
      const csv = await this.api.recaudoCsv(periodo);
      guardarArchivo(
        csv,
        `recaudo-parqueaderos-${periodo.desde.slice(0, 10)}-${periodo.hasta.slice(0, 10)}.csv`,
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.descargando.set(false);
    }
  }
}
