import { Component, type OnInit, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import type { Periodo } from '../../core/api/parqueaderos-api';
import { aFechaLocal, rangoDelDia } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

const DIAS_POR_DEFECTO = 30;

/** Convierte un rango de días locales (ambos incluidos) en el periodo ISO que pide el API. */
export function periodoDeDias(desde: string, hasta: string): Periodo {
  return { desde: rangoDelDia(desde).desde, hasta: rangoDelDia(hasta).hasta };
}

/** Selector de rango de fechas (por defecto, los últimos 30 días) que emite el periodo elegido. */
@Component({
  selector: 'tc-admin-periodo',
  imports: [SELECTOR_FECHA, FormsModule, MatButtonModule, MatFormFieldModule, MatInputModule],
  template: `
    <form class="flex flex-wrap items-center gap-3" (ngSubmit)="emitir()" aria-label="Periodo">
      <mat-form-field subscriptSizing="dynamic" class="w-full sm:w-44">
        <mat-label>Desde</mat-label>
        <input
          matInput
          [matDatepicker]="selectorFecha1"
          name="desde"
          required
          [max]="hasta()"
          [ngModel]="desde()"
          (ngModelChange)="desde.set($event)"
        />
        <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
        <mat-datepicker #selectorFecha1 />
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic" class="w-full sm:w-44">
        <mat-label>Hasta</mat-label>
        <input
          matInput
          [matDatepicker]="selectorFecha2"
          name="hasta"
          required
          [min]="desde()"
          [ngModel]="hasta()"
          (ngModelChange)="hasta.set($event)"
        />
        <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
        <mat-datepicker #selectorFecha2 />
      </mat-form-field>
      <button
        mat-stroked-button
        type="submit"
        [disabled]="!desde() || !hasta() || desde() > hasta()"
      >
        Consultar
      </button>
    </form>
  `,
})
export class AdminPeriodo implements OnInit {
  readonly consultar = output<Periodo>();

  protected readonly hasta = signal(aFechaLocal(new Date()));
  protected readonly desde = signal(
    aFechaLocal(new Date(Date.now() - (DIAS_POR_DEFECTO - 1) * 86_400_000)),
  );

  ngOnInit(): void {
    this.emitir();
  }

  protected emitir(): void {
    if (!this.desde() || !this.hasta() || this.desde() > this.hasta()) return;
    this.consultar.emit(periodoDeDias(this.desde(), this.hasta()));
  }
}
