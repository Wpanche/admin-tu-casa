import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { TasaReferencia } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { porcentajeTexto } from '../../shared/formato';

const PORCENTAJE = /^\d{1,2}(\.\d{1,4})?$/;

/**
 * Tasas certificadas por la Superintendencia Financiera (interés bancario corriente y usura).
 * Con ellas se calcula el tope mensual de mora de la Ley 675 (art. 30) para todos los conjuntos.
 * Si la fuente automática no está configurada, el súper administrador las registra aquí.
 */
@Component({
  selector: 'tc-tasas-referencia',
  imports: [
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Tasas de referencia</h1>
    <p class="max-w-3xl">
      Registra la certificación vigente de la Superintendencia Financiera. El tope mensual de la
      mora se calcula a partir de la tasa de usura efectiva anual y ningún conjunto puede cobrar por
      encima de él.
    </p>
    <form [formGroup]="formulario" class="flex max-w-3xl flex-col gap-1" (ngSubmit)="registrar()">
      <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
        <mat-form-field>
          <mat-label>Vigente desde</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="vigenteDesde" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Vigente hasta</mat-label>
          <input matInput [matDatepicker]="selectorFecha2" formControlName="vigenteHasta" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
          <mat-datepicker #selectorFecha2 />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Interés bancario corriente (% E.A.)</mat-label>
          <input matInput formControlName="interesBancarioCorrienteEa" inputmode="decimal" />
          <mat-hint>Ejemplo de formato: 16.5</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Tasa de usura (% E.A.)</mat-label>
          <input matInput formControlName="tasaUsuraEa" inputmode="decimal" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>Fuente (resolución de la Superintendencia)</mat-label>
        <input matInput formControlName="fuente" maxlength="200" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <div>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar tasa</button>
      </div>
    </form>
    @if (ocupado()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <section aria-labelledby="historial-tasas" class="mt-4">
      <h2 id="historial-tasas" class="mb-1 text-lg">Historial</h2>
      @if (tasas().length === 0) {
        <p>Aún no hay tasas registradas. Sin una tasa vigente no se liquidan intereses de mora.</p>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por fuente" />
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
                <th scope="col" tcColumna="bancario" [tabla]="tabla">Bancario corriente E.A.</th>
                <th scope="col" tcColumna="usura" [tabla]="tabla">Usura E.A.</th>
                <th scope="col" tcColumna="tope" [tabla]="tabla">Tope mensual</th>
                <th scope="col" tcColumna="fuente" [tabla]="tabla">Fuente</th>
                <th scope="col" tcColumna="registro" [tabla]="tabla">Registro</th>
              </tr>
            </thead>
            <tbody>
              @for (t of tabla.filas(); track t.id) {
                <tr>
                  <td>
                    {{ t.vigenteDesde | date: 'dd/MM/yyyy' }} –
                    {{ t.vigenteHasta | date: 'dd/MM/yyyy' }}
                  </td>
                  <td>{{ pct(t.interesBancarioCorrienteEa) }}</td>
                  <td>{{ pct(t.tasaUsuraEa) }}</td>
                  <td>{{ pct(t.topeMensualPh) }}</td>
                  <td>{{ t.fuente }}</td>
                  <td>
                    {{ t.automatica ? 'Automático' : 'Manual' }} ·
                    {{ t.registradaEn | date: 'dd/MM/yyyy' }}
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
})
export class TasasReferencia implements OnInit {
  protected readonly pct = porcentajeTexto;
  private readonly api = inject(CarteraApi);
  private readonly aviso = inject(MatSnackBar);
  protected readonly tasas = signal<TasaReferencia[]>([]);
  protected readonly tabla = new FiltroTabla<TasaReferencia>(this.tasas, [
    { clave: 'vigencia', titulo: 'Vigencia', valor: (t) => t.vigenteDesde, filtro: 'ninguno' },
    {
      clave: 'bancario',
      titulo: 'Bancario corriente E.A.',
      valor: (t) => Number(t.interesBancarioCorrienteEa),
      filtro: 'ninguno',
    },
    {
      clave: 'usura',
      titulo: 'Usura E.A.',
      valor: (t) => Number(t.tasaUsuraEa),
      filtro: 'ninguno',
    },
    {
      clave: 'tope',
      titulo: 'Tope mensual',
      valor: (t) => Number(t.topeMensualPh),
      filtro: 'ninguno',
    },
    { clave: 'fuente', titulo: 'Fuente', valor: (t) => t.fuente, filtro: 'texto' },
    {
      clave: 'registro',
      titulo: 'Registro',
      valor: (t) => (t.automatica ? 'Automático' : 'Manual'),
    },
  ]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    vigenteDesde: ['', Validators.required],
    vigenteHasta: ['', Validators.required],
    interesBancarioCorrienteEa: ['', [Validators.required, Validators.pattern(PORCENTAJE)]],
    tasaUsuraEa: ['', [Validators.required, Validators.pattern(PORCENTAJE)]],
    fuente: ['', [Validators.required, Validators.maxLength(200)]],
  });

  ngOnInit(): void {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    try {
      this.tasas.set(await this.api.tasasReferencia());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    }
  }

  protected async registrar(): Promise<void> {
    if (this.formulario.invalid) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await this.api.registrarTasa({ ...v, fuente: v.fuente.trim() });
      this.formulario.reset();
      this.aviso.open('Tasa registrada.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
