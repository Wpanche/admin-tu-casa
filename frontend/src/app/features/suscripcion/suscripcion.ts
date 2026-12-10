import { DatePipe, LowerCasePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { SuscripcionesApi } from '../../core/api/suscripciones-api';
import type { FacturaSuscripcion, SuscripcionConjunto } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_FACTURA_SUSCRIPCION,
  NOMBRE_ESTADO_SUSCRIPCION,
  NOMBRE_PERIODICIDAD,
} from '../../shared/etiquetas';
import { pesos } from '../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

/** Administración y órganos de control: estado de la suscripción del conjunto y sus facturas. */
@Component({
  selector: 'tc-suscripcion',
  imports: [DatePipe, LowerCasePipe, MatButtonModule, MatProgressBarModule, TABLA_FILTRABLE],
  template: `
    <h1 class="text-2xl">Suscripción a tuCasa</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (datos(); as d) {
      @if (d.estado && d.periodicidad) {
        <p>
          Estado: <strong data-estado>{{ nombresEstado[d.estado] }}</strong> · pago
          {{ nombresPeriodicidad[d.periodicidad] | lowercase }}
          @if (d.finPrueba && d.estado === 'PRUEBA') {
            · prueba gratuita hasta el {{ d.finPrueba | date: 'dd/MM/yyyy' }}
          }
        </p>
        @if (d.estado === 'SUSPENDIDA') {
          <p class="tc-aviso" role="status">
            La administración está en solo lectura hasta que se pague la factura vencida. Los
            residentes y la portería siguen usando la aplicación.
          </p>
        }
      } @else {
        <p>El conjunto aún no tiene una suscripción registrada.</p>
        @if (d.graciaHasta) {
          @if (d.graciaVencida) {
            <p class="tc-aviso" role="status">
              La prueba de tuCasa terminó el {{ d.graciaHasta | date: 'dd/MM/yyyy' }}: la
              administración está en solo lectura hasta que se registre la suscripción. Los
              residentes y la portería siguen usando la aplicación.
            </p>
          } @else {
            <p>Prueba de tuCasa hasta el {{ d.graciaHasta | date: 'dd/MM/yyyy' }}.</p>
          }
        }
      }

      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar factura por número o estado" />
      <div class="tc-tabla-contenedor" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="numero" [tabla]="tabla">N.º</th>
              <th scope="col" tcColumna="periodo" [tabla]="tabla">Periodo</th>
              <th scope="col" tcColumna="viviendas" [tabla]="tabla">Viviendas</th>
              <th scope="col" class="tc-num" tcColumna="total" [tabla]="tabla">Total</th>
              <th scope="col" class="tc-num" tcColumna="saldo" [tabla]="tabla">Saldo</th>
              <th scope="col" tcColumna="vence" [tabla]="tabla">Vence</th>
              <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
              <th scope="col"><span class="sr-only">Descargar</span></th>
            </tr>
          </thead>
          <tbody>
            @for (f of tabla.filas(); track f.id) {
              <tr>
                <td>{{ f.numero }}</td>
                <td>
                  {{ f.periodoDesde | date: 'dd/MM/yyyy' }} a
                  {{ f.periodoHasta | date: 'dd/MM/yyyy' }}
                </td>
                <td>{{ f.cantidadViviendas }}</td>
                <td class="tc-num">{{ pesos(f.valorTotal) }}</td>
                <td class="tc-num">{{ pesos(f.saldo) }}</td>
                <td>{{ f.fechaVencimiento | date: 'dd/MM/yyyy' }}</td>
                <td>{{ nombresEstadoFactura[f.estado] }}</td>
                <td><button mat-button type="button" (click)="descargar(f)">PDF</button></td>
              </tr>
            } @empty {
              @if (facturas().length === 0) {
                <tr>
                  <td colspan="8">Sin facturas.</td>
                </tr>
              }
            }
          </tbody>
        </table>
      </div>
    }
  `,
})
export class SuscripcionDelConjunto {
  private readonly api = inject(SuscripcionesApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  protected readonly pesos = pesos;
  protected readonly nombresEstado = NOMBRE_ESTADO_SUSCRIPCION;
  protected readonly nombresPeriodicidad = NOMBRE_PERIODICIDAD;
  protected readonly nombresEstadoFactura = NOMBRE_ESTADO_FACTURA_SUSCRIPCION;
  protected readonly datos = signal<SuscripcionConjunto | null>(null);
  protected readonly facturas = computed<readonly FacturaSuscripcion[]>(
    () => this.datos()?.facturas ?? [],
  );
  protected readonly tabla = new FiltroTabla<FacturaSuscripcion>(this.facturas, [
    { clave: 'numero', titulo: 'N.º', valor: (f) => f.numero, filtro: 'texto' },
    { clave: 'periodo', titulo: 'Periodo', valor: (f) => f.periodoDesde, filtro: 'ninguno' },
    { clave: 'viviendas', titulo: 'Viviendas', valor: (f) => f.cantidadViviendas, filtro: 'ninguno' },
    { clave: 'total', titulo: 'Total', valor: (f) => f.valorTotal, filtro: 'ninguno' },
    { clave: 'saldo', titulo: 'Saldo', valor: (f) => f.saldo, filtro: 'ninguno' },
    { clave: 'vence', titulo: 'Vence', valor: (f) => f.fechaVencimiento, filtro: 'ninguno' },
    {
      clave: 'estado',
      titulo: 'Estado',
      valor: (f) => NOMBRE_ESTADO_FACTURA_SUSCRIPCION[f.estado],
    },
  ]);
  protected readonly cargando = signal(false);
  protected readonly error = signal<string | null>(null);

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.datos.set(await this.api.delConjunto());
    } catch (e) {
      this.datos.set(null);
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async descargar(factura: FacturaSuscripcion): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.pdfFacturaConjunto(factura.id)).url);
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    }
  }
}
