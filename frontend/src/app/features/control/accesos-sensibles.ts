import { DatePipe } from '@angular/common';
import { Component, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import type { AccesoSensible } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

const DIAS_POR_DEFECTO = 30;

/** Quién del consejo, la auditoría o la revisoría consultó datos personales, y cuándo. */
@Component({
  selector: 'tc-accesos-sensibles',
  imports: [SELECTOR_FECHA, DatePipe, ReactiveFormsModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION, TABLA_FILTRABLE],
  template: `
    <form [formGroup]="rango" (ngSubmit)="cargar()" class="flex flex-wrap items-center gap-3 pt-4">
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Desde</mat-label>
        <input matInput [matDatepicker]="selectorFecha1" formControlName="desde" />
        <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
        <mat-datepicker #selectorFecha1 />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Hasta</mat-label>
        <input matInput [matDatepicker]="selectorFecha2" formControlName="hasta" />
        <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
        <mat-datepicker #selectorFecha2 />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <button mat-stroked-button type="submit">Consultar</button>
    </form>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por persona o información" />
    <div class="tc-tabla-contenedor mt-4" role="region" aria-label="Accesos a datos sensibles" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
          <th scope="col" tcColumna="persona" [tabla]="tabla">Persona</th>
          <th scope="col" tcColumna="rol" [tabla]="tabla">Rol</th>
          <th scope="col" tcColumna="recurso" [tabla]="tabla">Información consultada</th>
        </tr>
      </thead>
      <tbody>
        @for (a of tabla.filas(); track $index) {
          <tr>
            <td>{{ a.fecha | date: 'dd/MM/yyyy HH:mm' }}</td>
            <td>{{ a.usuarioNombre }}</td>
            <td>{{ roles[a.rol] }}</td>
            <td>{{ a.recurso }}</td>
          </tr>
        } @empty {
          @if (accesos().length === 0) {
            <tr>
              <td colspan="4">Sin accesos en el rango.</td>
            </tr>
          }
        }
      </tbody>
    </table>
    </div>
  `,
})
export class AccesosSensibles {
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);

  protected readonly roles = NOMBRE_ROL;
  protected readonly accesos = signal<AccesoSensible[]>([]);
  protected readonly tabla = new FiltroTabla<AccesoSensible>(this.accesos, [
    { clave: 'fecha', titulo: 'Fecha', valor: (a) => a.fecha, filtro: 'ninguno' },
    { clave: 'persona', titulo: 'Persona', valor: (a) => a.usuarioNombre, filtro: 'texto' },
    { clave: 'rol', titulo: 'Rol', valor: (a) => NOMBRE_ROL[a.rol] },
    { clave: 'recurso', titulo: 'Información consultada', valor: (a) => a.recurso },
  ]);
  protected readonly error = signal('');
  protected readonly rango = inject(NonNullableFormBuilder).group({
    desde: [
      aFechaLocal(new Date(Date.now() - DIAS_POR_DEFECTO * 24 * 3600 * 1000)),
      Validators.required,
    ],
    hasta: [aFechaLocal(new Date()), Validators.required],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  protected async cargar(): Promise<void> {
    const { desde, hasta } = this.rango.getRawValue();
    this.error.set('');
    try {
      this.accesos.set(await this.api.accesos(desde, hasta));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }
}
