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

/** Descarga un archivo generado en memoria con el nombre indicado. */
function guardarArchivo(contenido: Blob, nombre: string): void {
  const url = URL.createObjectURL(contenido);
  const enlace = document.createElement('a');
  enlace.href = url;
  enlace.download = nombre;
  enlace.rel = 'noopener';
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Recaudo de parqueaderos por periodo: totales por método, detalle, CSV y turnos de caja. */
@Component({
  selector: 'tc-admin-recaudo',
  imports: [DatePipe, MatButtonModule, MatIconModule, MatProgressBarModule, AdminPeriodo, Vacio],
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
            <div class="max-h-[32rem] overflow-auto">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Consecutivo</th>
                    <th scope="col">Salida</th>
                    <th scope="col">Celda</th>
                    <th scope="col">Unidad visitada</th>
                    <th scope="col">Placa</th>
                    <th scope="col">Tiempo cobrado</th>
                    <th scope="col" class="tc-num">Valor</th>
                    <th scope="col">Estado</th>
                    <th scope="col">Pago</th>
                    <th scope="col">Guarda</th>
                  </tr>
                </thead>
                <tbody>
                  @for (l of r.lineas; track l.cobro.id) {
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
            <div class="overflow-x-auto">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Guarda</th>
                    <th scope="col">Apertura</th>
                    <th scope="col">Cierre</th>
                    <th scope="col">Esperado</th>
                    <th scope="col">Entregado</th>
                    <th scope="col">Diferencia</th>
                    <th scope="col">Recibido</th>
                    <th scope="col">Observaciones</th>
                  </tr>
                </thead>
                <tbody>
                  @for (t of ts; track t.id) {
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
