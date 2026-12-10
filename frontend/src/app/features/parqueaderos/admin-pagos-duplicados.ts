import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type {
  CausaPagoDuplicado,
  CierrePagoDuplicado,
  EstadoPagoDuplicado,
  PagoDuplicado,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { DialogoCierreDuplicado, NOMBRE_RESOLUCION_DUPLICADO } from './dialogo-cierre-duplicado';
import { formatearPesos, NOMBRE_METODO_PAGO } from './residente-formato';

const NOMBRE_CAUSA: Record<CausaPagoDuplicado, string> = {
  COBRO_SALDADO: 'El cobro ya estaba saldado',
  VALOR_DISTINTO: 'El valor ya no coincidía con el cobro',
};

/**
 * Bandeja de pagos duplicados de parqueadero: pagos que llegaron cuando ya no saldaban nada.
 * La administración los resuelve por fuera y registra el cierre; los órganos de control los
 * consultan en solo lectura.
 */
@Component({
  selector: 'tc-admin-pagos-duplicados',
  imports: [DatePipe, MatButtonModule, MatButtonToggleModule, MatProgressBarModule, TABLA_FILTRABLE],
  template: `
    <div class="flex flex-col gap-2 pt-4">
      <p class="m-0 max-w-3xl text-sm">
        Cuando una pasarela aprueba un pago de un cobro que ya estaba saldado, el dinero llega pero
        no salda nada. Resuelve cada pago por fuera (por ejemplo, con un reembolso desde el panel
        de Wompi) y registra aquí cómo se cerró. El cierre es definitivo y queda en la auditoría.
      </p>
      <mat-button-toggle-group
        class="self-start"
        aria-label="Pagos a mostrar"
        [value]="filtro()"
        (change)="cambiarFiltro($event.value)"
      >
        <mat-button-toggle value="ABIERTO">Por cerrar</mat-button-toggle>
        <mat-button-toggle value="TODOS">Todos</mat-button-toggle>
      </mat-button-toggle-group>
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!cargando() && duplicados().length === 0) {
        <p>{{ filtro() === 'ABIERTO' ? 'No hay pagos duplicados por cerrar.' : 'No hay pagos duplicados.' }}</p>
      }
      @if (duplicados().length > 0) {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por cobro, unidad o transacción" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Pagos duplicados" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="detectado" [tabla]="tabla">Detectado</th>
                <th scope="col" tcColumna="cobro" [tabla]="tabla">Cobro</th>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="valor" [tabla]="tabla">Valor</th>
                <th scope="col" tcColumna="pago" [tabla]="tabla">Pago</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (d of tabla.filas(); track d.id) {
                <tr>
                  <td>{{ d.detectadoEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                  <td>{{ d.cobroConsecutivo }}</td>
                  <td>{{ d.unidadEtiqueta }}</td>
                  <td>{{ pesos(d.monto) }}</td>
                  <td class="text-sm">
                    {{ metodos[d.metodo] }}
                    @if (d.wompiTransaccionId) {
                      · <span class="break-all">{{ d.wompiTransaccionId }}</span>
                    }
                    <br />{{ causas[d.causa] }}
                  </td>
                  <td class="text-sm">
                    @if (d.estado === 'CERRADO' && d.resolucion) {
                      <span class="tc-pastilla tc-ok">{{ resoluciones[d.resolucion] }}</span>
                      <br />{{ d.fechaResolucion | date: 'dd/MM/yyyy' }} · {{ d.cerradoPorNombre }}
                      <br />{{ d.motivo }}
                    } @else {
                      <span class="tc-pastilla">Por cerrar</span>
                    }
                  </td>
                  <td>
                    @if (esAdmin() && d.estado === 'ABIERTO') {
                      <button
                        mat-stroked-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="cerrar(d)"
                        [attr.aria-label]="'Cerrar el pago duplicado del cobro ' + d.cobroConsecutivo"
                      >
                        Cerrar
                      </button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>
  `,
})
export class AdminPagosDuplicados {
  readonly esAdmin = input(false);

  private readonly api = inject(ParqueaderosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly pesos = formatearPesos;
  protected readonly metodos = NOMBRE_METODO_PAGO;
  protected readonly causas = NOMBRE_CAUSA;
  protected readonly resoluciones = NOMBRE_RESOLUCION_DUPLICADO;
  protected readonly filtro = signal<EstadoPagoDuplicado | 'TODOS'>('ABIERTO');
  protected readonly duplicados = signal<PagoDuplicado[]>([]);
  protected readonly tabla = new FiltroTabla<PagoDuplicado>(
    this.duplicados,
    [
      { clave: 'detectado', titulo: 'Detectado', valor: (d) => d.detectadoEn, filtro: 'ninguno' },
      { clave: 'cobro', titulo: 'Cobro', valor: (d) => d.cobroConsecutivo, filtro: 'texto' },
      { clave: 'unidad', titulo: 'Unidad', valor: (d) => d.unidadEtiqueta, filtro: 'texto' },
      { clave: 'valor', titulo: 'Valor', valor: (d) => d.monto, filtro: 'ninguno' },
      { clave: 'pago', titulo: 'Pago', valor: (d) => this.metodos[d.metodo] },
      {
        clave: 'estado',
        titulo: 'Estado',
        valor: (d) => (d.estado === 'CERRADO' && d.resolucion ? this.resoluciones[d.resolucion] : 'Por cerrar'),
      },
    ],
    (d) => [d.wompiTransaccionId, this.causas[d.causa], d.cerradoPorNombre, d.motivo].filter(Boolean).join(' '),
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private readonly estado = computed(() => {
    const filtro = this.filtro();
    return filtro === 'TODOS' ? undefined : filtro;
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  protected cambiarFiltro(valor: EstadoPagoDuplicado | 'TODOS'): void {
    this.filtro.set(valor);
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.duplicados.set(await this.api.pagosDuplicados(this.estado()));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async cerrar(duplicado: PagoDuplicado): Promise<void> {
    const ref = this.dialogo.open<DialogoCierreDuplicado, PagoDuplicado, CierrePagoDuplicado>(
      DialogoCierreDuplicado,
      { data: duplicado, width: '32rem' },
    );
    const cierre = await firstValueFrom(ref.afterClosed());
    if (!cierre) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      await this.api.cerrarPagoDuplicado(duplicado.id, cierre);
      this.avisos.open('Pago duplicado cerrado.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
