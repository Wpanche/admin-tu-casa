import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { Indicadores } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos, periodoDe } from './formato-cartera';
import { Vacio } from '../../shared/vacio';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { porcentajeTexto } from '../../shared/formato';

type Moroso = Indicadores['morosos'][number];

/** Indicadores del periodo: facturado, recaudado, cartera vencida por edades y unidades en mora. */
@Component({
  selector: 'tc-cartera-indicadores',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    Vacio,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      <form class="flex flex-wrap items-center gap-3" (ngSubmit)="cargar()">
        <mat-form-field>
          <mat-label>Periodo</mat-label>
          <input matInput type="month" name="periodo" [(ngModel)]="periodo" required />
        </mat-form-field>
        <button mat-stroked-button type="submit" [disabled]="cargando()">Consultar</button>
      </form>
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (datos(); as d) {
        <dl class="m-0 grid grid-cols-2 gap-3 md:grid-cols-4">
          @for (t of tarjetas(d); track t.etiqueta) {
            <div class="rounded-lg border border-solid p-3">
              <dt class="text-sm">{{ t.etiqueta }}</dt>
              <dd class="m-0 text-xl font-medium">{{ t.valor }}</dd>
            </div>
          }
        </dl>
        <section aria-labelledby="edades-titulo">
          <h2 id="edades-titulo" class="mb-1 text-lg">Cartera vencida por edad</h2>
          <div
            class="tc-tabla-contenedor"
            role="region"
            aria-label="Cartera vencida por edad"
            tabindex="0"
          >
            <table class="tc-tabla">
              <tbody>
                @for (t of d.carteraPorEdad; track t.tramo) {
                  <tr>
                    <th scope="row">{{ t.tramo }}</th>
                    <td class="tc-num">{{ pesos(t.valor) }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </section>
        <section aria-labelledby="morosos-titulo">
          <h2 id="morosos-titulo" class="mb-1 text-lg">
            Unidades en mora ({{ d.morosos.length }})
          </h2>
          @if (d.morosos.length === 0) {
            <tc-vacio icono="verified">No hay unidades en mora.</tc-vacio>
          } @else {
            <tc-barra-tabla [tabla]="tablaMorosos" etiqueta="Buscar unidad" />
            <div class="tc-tabla-contenedor max-h-96" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="unidad" [tabla]="tablaMorosos">Unidad</th>
                    <th scope="col" class="tc-num" tcColumna="saldo" [tabla]="tablaMorosos">
                      Saldo vencido
                    </th>
                    <th scope="col" tcColumna="cuentas" [tabla]="tablaMorosos">Cuentas vencidas</th>
                    <th scope="col" tcColumna="vencimiento" [tabla]="tablaMorosos">
                      Vencimiento más antiguo
                    </th>
                  </tr>
                </thead>
                <tbody>
                  @for (m of tablaMorosos.filas(); track m.unidadId) {
                    <tr>
                      <td>{{ m.unidadEtiqueta }}</td>
                      <td class="tc-num">{{ pesos(m.saldoVencido) }}</td>
                      <td>{{ m.cuentasVencidas }}</td>
                      <td>{{ m.vencimientoMasAntiguo | date: 'dd/MM/yyyy' }}</td>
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
export class CarteraIndicadores implements OnInit {
  private readonly api = inject(CarteraApi);
  protected periodo = periodoDe(new Date());
  protected readonly datos = signal<Indicadores | null>(null);
  private readonly morosos = computed<Moroso[]>(() => this.datos()?.morosos ?? []);
  protected readonly tablaMorosos = new FiltroTabla<Moroso>(this.morosos, [
    { clave: 'unidad', titulo: 'Unidad', valor: (m) => m.unidadEtiqueta, filtro: 'texto' },
    { clave: 'saldo', titulo: 'Saldo vencido', valor: (m) => m.saldoVencido, filtro: 'ninguno' },
    {
      clave: 'cuentas',
      titulo: 'Cuentas vencidas',
      valor: (m) => m.cuentasVencidas,
      filtro: 'ninguno',
    },
    {
      clave: 'vencimiento',
      titulo: 'Vencimiento más antiguo',
      valor: (m) => m.vencimientoMasAntiguo,
      filtro: 'ninguno',
    },
  ]);
  protected readonly cargando = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;

  ngOnInit(): void {
    void this.cargar();
  }

  protected tarjetas(d: Indicadores): { etiqueta: string; valor: string }[] {
    return [
      { etiqueta: 'Facturado', valor: formatearPesos(d.facturado) },
      { etiqueta: 'Recaudado', valor: formatearPesos(d.recaudado) },
      { etiqueta: 'Recaudo', valor: porcentajeTexto(d.porcentajeRecaudo) },
      { etiqueta: 'Cuentas pagadas', valor: `${d.cuentasPagadas} de ${d.cuentas}` },
      { etiqueta: 'Cartera vencida', valor: formatearPesos(d.carteraVencida) },
      { etiqueta: 'Unidades en mora', valor: String(d.unidadesEnMora) },
      { etiqueta: 'Fondo de imprevistos', valor: formatearPesos(d.saldoFondo) },
      { etiqueta: 'Pagos por revisar', valor: String(d.pagosEnRevision) },
    ];
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.datos.set(await this.api.indicadores(this.periodo || null));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }
}
