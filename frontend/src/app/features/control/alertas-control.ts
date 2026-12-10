import { DatePipe } from '@angular/common';
import { Component, effect, inject, signal, untracked } from '@angular/core';
import type { AlertaControl } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { formatearPesos } from '../cartera/formato-cartera';
import { NOMBRE_ALERTA } from '../transparencia/etiquetas-transparencia';

/** Alertas automáticas de control: pagos sin respaldo, débitos sin egreso, soportes repetidos… */
@Component({
  selector: 'tc-alertas-control',
  imports: [DatePipe, TABLA_FILTRABLE],
  template: `
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar alerta" />
    <div class="tc-tabla-contenedor mt-4" role="region" aria-label="Alertas" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
          <th scope="col" tcColumna="alerta" [tabla]="tabla">Alerta</th>
          <th scope="col" tcColumna="detalle" [tabla]="tabla">Detalle</th>
          <th scope="col" class="text-right" tcColumna="valor" [tabla]="tabla">Valor</th>
        </tr>
      </thead>
      <tbody>
        @for (a of tabla.filas(); track a.id) {
          <tr>
            <td>{{ a.fecha | date: 'dd/MM/yyyy' }}</td>
            <td>{{ nombre[a.tipo] }}</td>
            <td>{{ a.descripcion }}</td>
            <td class="text-right">{{ a.valor === null ? '—' : pesos(a.valor) }}</td>
          </tr>
        } @empty {
          @if (alertas().length === 0) {
            <tr>
              <td colspan="4">Sin alertas.</td>
            </tr>
          }
        }
      </tbody>
    </table>
    </div>
  `,
})
export class AlertasControl {
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);

  protected readonly nombre = NOMBRE_ALERTA;
  protected readonly pesos = formatearPesos;
  protected readonly alertas = signal<AlertaControl[]>([]);
  protected readonly tabla = new FiltroTabla<AlertaControl>(this.alertas, [
    { clave: 'fecha', titulo: 'Fecha', valor: (a) => a.fecha, filtro: 'ninguno' },
    { clave: 'alerta', titulo: 'Alerta', valor: (a) => NOMBRE_ALERTA[a.tipo] },
    { clave: 'detalle', titulo: 'Detalle', valor: (a) => a.descripcion, filtro: 'texto' },
    { clave: 'valor', titulo: 'Valor', valor: (a) => a.valor, filtro: 'ninguno' },
  ]);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.error.set('');
    try {
      this.alertas.set(await this.api.alertas());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }
}
