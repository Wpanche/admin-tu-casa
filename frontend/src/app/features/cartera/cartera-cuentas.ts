import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { CuentaCobro, DetalleCuenta } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos, leerMonto, NOMBRE_ESTADO_CUENTA, periodoDe } from './formato-cartera';
import { registrarConfirmandoDuplicado } from './pago-duplicado';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Vacio } from '../../shared/vacio';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { porcentajeTexto } from '../../shared/formato';

/** Cuentas de cobro por periodo: facturación del mes, detalle con intereses, PDF y pagos en efectivo. */
@Component({
  selector: 'tc-cartera-cuentas',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatTooltipModule,
    Vacio,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      <form class="flex flex-wrap items-center gap-3" (ngSubmit)="cargar()">
        <mat-form-field>
          <mat-label>Periodo</mat-label>
          <input matInput type="month" name="periodo" [(ngModel)]="periodo" />
        </mat-form-field>
        <mat-checkbox name="conSaldo" [(ngModel)]="conSaldo">Solo con saldo</mat-checkbox>
        <button mat-stroked-button type="submit" [disabled]="cargando()">Consultar</button>
      </form>
      @if (esAdmin()) {
        <!-- Solo se factura el mes actual o el anterior: un periodo viejo crea cuentas y correos
             que no se pueden deshacer. -->
        <form class="flex flex-wrap items-center gap-3" (ngSubmit)="facturar()">
          <mat-form-field>
            <mat-label>Mes a facturar</mat-label>
            <input
              matInput
              type="month"
              name="periodoFacturar"
              required
              [min]="mesAnterior"
              [max]="mesActual"
              [(ngModel)]="periodoFacturar"
            />
            <mat-hint>El mes actual o el anterior</mat-hint>
          </mat-form-field>
          <button mat-flat-button type="submit" [disabled]="ocupado() || !periodoFacturable()">
            Facturar {{ periodoFacturar }}
          </button>
        </form>
      }
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (cuentas().length === 0 && !cargando()) {
        <tc-vacio icono="receipt_long">No hay cuentas de cobro con estos filtros.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por unidad o número" />
        <div class="tc-tabla-contenedor max-h-[32rem]" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="numero" [tabla]="tabla">Número</th>
                <th scope="col" tcColumna="vence" [tabla]="tabla">Vence</th>
                <th scope="col" class="tc-num" tcColumna="total" [tabla]="tabla">Total</th>
                <th scope="col" class="tc-num" tcColumna="saldo" [tabla]="tabla">Saldo</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (c of tabla.filas(); track c.id) {
                <tr>
                  <td>{{ c.unidadEtiqueta }}</td>
                  <td>{{ c.numero }}</td>
                  <td>{{ c.fechaVencimiento | date: 'dd/MM/yyyy' }}</td>
                  <td class="tc-num">{{ pesos(c.valorTotal) }}</td>
                  <td class="tc-num">{{ pesos(c.saldoPendiente) }}</td>
                  <td>
                    <span
                      class="tc-pastilla"
                      [class.tc-ok]="c.estado === 'PAGADA'"
                      [class.tc-mal]="c.estado === 'VENCIDA'"
                    >
                      {{ estados[c.estado] }}
                    </span>
                  </td>
                  <td class="whitespace-nowrap">
                    <button
                      mat-icon-button
                      type="button"
                      [attr.aria-label]="'Detalle de ' + c.numero"
                      [matTooltip]="'Detalle de ' + c.numero"
                      (click)="verDetalle(c)"
                    >
                      <mat-icon>info</mat-icon>
                    </button>
                    <button
                      mat-icon-button
                      type="button"
                      [attr.aria-label]="'PDF de ' + c.numero"
                      [matTooltip]="'PDF de ' + c.numero"
                      (click)="pdf(c)"
                    >
                      <mat-icon>picture_as_pdf</mat-icon>
                    </button>
                    @if (esAdmin() && c.saldoPendiente > 0) {
                      <button
                        mat-icon-button
                        type="button"
                        [attr.aria-label]="'Pago en efectivo de ' + c.unidadEtiqueta"
                        [matTooltip]="'Pago en efectivo de ' + c.unidadEtiqueta"
                        (click)="efectivo(c)"
                      >
                        <mat-icon>payments</mat-icon>
                      </button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }

      @if (detalle(); as d) {
        <section
          class="max-w-3xl rounded-lg border border-solid p-3"
          aria-labelledby="detalle-titulo"
        >
          <div class="flex items-center justify-between">
            <h2 id="detalle-titulo" class="m-0 text-lg">
              {{ d.cuenta.numero }} · {{ d.cuenta.unidadEtiqueta }}
            </h2>
            <button
              mat-icon-button
              type="button"
              aria-label="Cerrar detalle"
              matTooltip="Cerrar detalle"
              (click)="detalle.set(null)"
            >
              <mat-icon>close</mat-icon>
            </button>
          </div>
          <h3 class="mb-1 text-base">Conceptos</h3>
          <div class="tc-tabla-contenedor" role="region" aria-label="Conceptos" tabindex="0">
            <table class="tc-tabla w-full">
              <tbody>
                @for (i of d.items; track i.id) {
                  <tr>
                    <th scope="row" class="font-normal">{{ i.descripcion }}</th>
                    <td class="tc-num">{{ pesos(i.valor) }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          @if (d.intereses.length > 0) {
            <h3 class="mb-1 text-base">Intereses de mora</h3>
            <div
              class="tc-tabla-contenedor"
              role="region"
              aria-label="Intereses de mora"
              tabindex="0"
            >
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Mes</th>
                    <th scope="col">Días</th>
                    <th scope="col">Tasa aplicada</th>
                    <th scope="col" class="tc-num">Valor</th>
                  </tr>
                </thead>
                <tbody>
                  @for (i of d.intereses; track i.periodo) {
                    <tr>
                      <td>{{ i.periodo }}{{ i.cerrado ? '' : ' (en curso)' }}</td>
                      <td>{{ i.diasMora }}</td>
                      <td>{{ pct(i.tasaAplicada) }} mensual</td>
                      <td class="tc-num">{{ pesos(i.valor) }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
          @if (d.aplicaciones.length > 0) {
            <h3 class="mb-1 text-base">Pagos aplicados</h3>
            <ul class="m-0">
              @for (a of d.aplicaciones; track a.pagoId) {
                <li>
                  {{ a.fecha | date: 'dd/MM/yyyy' }}: {{ pesos(a.montoInteres) }} a intereses y
                  {{ pesos(a.montoCapital) }} a capital
                </li>
              }
            </ul>
          }
        </section>
      }
    </div>
  `,
})
export class CarteraCuentas implements OnInit {
  protected readonly pct = porcentajeTexto;
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  protected periodo = periodoDe(new Date());
  protected readonly mesActual = periodoDe(new Date());
  protected readonly mesAnterior = periodoDe(
    new Date(new Date().getFullYear(), new Date().getMonth() - 1, 1),
  );
  protected periodoFacturar = this.mesActual;
  protected conSaldo = false;
  protected readonly cuentas = signal<CuentaCobro[]>([]);
  protected readonly tabla = new FiltroTabla<CuentaCobro>(this.cuentas, [
    { clave: 'unidad', titulo: 'Unidad', valor: (c) => c.unidadEtiqueta, filtro: 'texto' },
    { clave: 'numero', titulo: 'Número', valor: (c) => c.numero, filtro: 'texto' },
    { clave: 'vence', titulo: 'Vence', valor: (c) => c.fechaVencimiento, filtro: 'ninguno' },
    { clave: 'total', titulo: 'Total', valor: (c) => c.valorTotal, filtro: 'ninguno' },
    { clave: 'saldo', titulo: 'Saldo', valor: (c) => c.saldoPendiente, filtro: 'ninguno' },
    { clave: 'estado', titulo: 'Estado', valor: (c) => NOMBRE_ESTADO_CUENTA[c.estado] },
  ]);
  protected readonly detalle = signal<DetalleCuenta | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;
  protected readonly estados = NOMBRE_ESTADO_CUENTA;

  ngOnInit(): void {
    void this.cargar();
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.cuentas.set(
        await this.api.cuentas({ periodo: this.periodo || undefined, conSaldo: this.conSaldo }),
      );
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  /** El backend solo factura el mes actual o el anterior (`PERIODO_NO_PERMITIDO`). */
  protected periodoFacturable(): boolean {
    const p = this.periodoFacturar;
    return !!p && p >= this.mesAnterior && p <= this.mesActual;
  }

  protected facturar(): Promise<void> {
    const periodo = this.periodoFacturar;
    if (!this.periodoFacturable()) return Promise.resolve();
    return this.accion(async () => {
      const vista = await this.api.vistaPreviaFacturacion(periodo);
      if (vista.unidadesPorFacturar === 0) {
        this.aviso.open(
          `Todas las unidades ya tienen la cuenta de cobro de ${periodo}.`,
          'Cerrar',
          { duration: 6000 },
        );
        return;
      }
      const unidades =
        vista.unidadesPorFacturar === 1 ? '1 unidad' : `${vista.unidadesPorFacturar} unidades`;
      const confirmado = await confirmar(this.dialogo, {
        titulo: `¿Facturar ${periodo}?`,
        mensaje:
          `Se generará la cuenta de cobro de ${periodo} para ${unidades} y se enviará por correo ` +
          'a sus residentes. Las cuentas emitidas no se pueden anular desde la aplicación.',
        accion: 'Facturar',
      });
      if (!confirmado) return;
      const r = await this.api.facturar(periodo, false);
      this.periodo = periodo;
      this.aviso.open(
        `Periodo ${r.periodo}: ${r.creadas} cuentas nuevas (${r.existentes} ya existían) por ${formatearPesos(r.totalFacturado)}.`,
        'Cerrar',
        { duration: 8000 },
      );
      await this.cargar();
    });
  }

  protected verDetalle(c: CuentaCobro): Promise<void> {
    return this.accion(async () => this.detalle.set(await this.api.detalleCuenta(c.id)));
  }

  protected pdf(c: CuentaCobro): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.pdfCuenta(c.id)));
  }

  protected async efectivo(c: CuentaCobro): Promise<void> {
    const texto = await pedirTexto(this.dialogo, {
      titulo: `Pago en efectivo · ${c.unidadEtiqueta}`,
      descripcion: `Saldo de la cuenta ${c.numero}: ${formatearPesos(c.saldoPendiente)}. El pago queda aprobado y se genera el recibo.`,
      etiqueta: 'Valor recibido en pesos',
      accion: 'Registrar',
    });
    if (texto === null) return;
    const monto = leerMonto(texto);
    if (monto === null) {
      this.error.set('Escribe el valor recibido en pesos, sin decimales.');
      return;
    }
    await this.accion(async () => {
      const pago = await registrarConfirmandoDuplicado(this.dialogo, (confirmarDuplicado) =>
        this.api.registrarEfectivo({
          unidadId: c.unidadId,
          monto,
          fechaPago: aFechaLocal(new Date()),
          referencia: null,
          cuentaCobroId: c.id,
          confirmarDuplicado,
        }),
      );
      if (pago === null) return;
      this.aviso.open(`Pago registrado. Recibo ${pago.recibo ?? ''}`.trim(), 'Cerrar', {
        duration: 5000,
      });
      await this.cargar();
    });
  }

  private async accion(trabajo: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await trabajo();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
