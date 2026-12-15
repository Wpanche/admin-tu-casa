import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { CarteraApi } from '../../core/api/cartera-api';
import type { PagoCuota } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos, NOMBRE_CANAL, NOMBRE_ESTADO_PAGO } from './formato-cartera';

/** Retorno desde el checkout de Wompi: consulta la transacción y muestra el resultado del pago. */
@Component({
  selector: 'tc-pago-cuota',
  imports: [DatePipe, MatButtonModule, MatProgressBarModule, RouterLink],
  template: `
    <h1 class="text-2xl">Pago de la administración</h1>
    @if (cargando()) {
      <mat-progress-bar mode="indeterminate" aria-label="Consultando el pago" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (pago(); as p) {
      <dl class="m-0 grid max-w-md grid-cols-[auto_1fr] gap-x-4 gap-y-1" aria-live="polite">
        <dt>Unidad</dt>
        <dd class="m-0">{{ p.unidadEtiqueta }}</dd>
        <dt>Valor</dt>
        <dd class="m-0">{{ pesos(p.monto) }}</dd>
        <dt>Canal</dt>
        <dd class="m-0">{{ canales[p.canal] }}</dd>
        <dt>Estado</dt>
        <dd class="m-0">{{ estados[p.estado] }}</dd>
        @if (p.resueltoEn) {
          <dt>Resuelto</dt>
          <dd class="m-0">{{ p.resueltoEn | date: 'dd/MM/yyyy HH:mm' }}</dd>
        }
        @if (p.motivoAnulacion) {
          <dt>Motivo de la anulación</dt>
          <dd class="m-0">{{ p.motivoAnulacion }}</dd>
        }
      </dl>
      @if (p.estado === 'PENDIENTE_PASARELA') {
        <p>Wompi aún no confirma la transacción. Consulta de nuevo en unos segundos.</p>
      }
      <div class="mt-3 flex flex-wrap gap-2">
        @if (p.estado === 'PENDIENTE_PASARELA') {
          <button mat-stroked-button type="button" [disabled]="cargando()" (click)="consultar()">
            Consultar de nuevo
          </button>
        }
        @if (p.recibo) {
          <button mat-flat-button type="button" (click)="descargarRecibo(p.id)">
            Recibo {{ p.recibo }}
          </button>
        }
        <a mat-button routerLink="/cartera">Volver a mi estado de cuenta</a>
      </div>
    }
  `,
})
export class PagoCuotaRetorno implements OnInit {
  readonly pagoId = input.required<string>();
  private readonly api = inject(CarteraApi);
  protected readonly pago = signal<PagoCuota | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;
  protected readonly canales = NOMBRE_CANAL;
  protected readonly estados = NOMBRE_ESTADO_PAGO;

  ngOnInit(): void {
    void this.consultar();
  }

  protected async consultar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.pago.set(await this.api.consultarPago(this.pagoId()));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async descargarRecibo(id: string): Promise<void> {
    try {
      await abrirDescarga(() => this.api.recibo(id));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    }
  }
}
