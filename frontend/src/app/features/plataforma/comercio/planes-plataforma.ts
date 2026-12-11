import { DatePipe } from '@angular/common';
import { Component, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaComercioApi } from '../../../core/api/comercio-api';
import type { PlanPublicidad } from '../../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../../shared/errores';
import { aFechaLocal } from '../../../shared/fechas';
import { pesos, porcentajeTexto } from '../../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../../shared/tabla';
import { Vacio } from '../../../shared/vacio';
import { VALIDACION } from '../../../shared/validacion';
import { SELECTOR_FECHA } from '../../../shared/selector-fecha';
import { CampoPesos } from '../../../shared/campo-pesos';

/** Planes de publicidad: radio de cobertura, valor mensual y descuento por pago anual. */
@Component({
  selector: 'tc-planes-plataforma',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    Vacio,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex flex-col gap-4 pt-4">
      <section class="tc-tarjeta max-w-4xl" aria-labelledby="titulo-plan">
        <h2 id="titulo-plan" class="tc-titulo-seccion">Nuevo plan</h2>
        <form [formGroup]="formulario" (ngSubmit)="crear()" class="flex flex-col">
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Nombre</mat-label>
              <input matInput formControlName="nombre" maxlength="100" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-32">
              <mat-label>Radio (km)</mat-label>
              <input
                matInput
                type="number"
                formControlName="radioKm"
                min="0.5"
                max="50"
                step="0.5"
              />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-40">
              <mat-label>Valor mensual</mat-label>
              <span matTextPrefix>$&nbsp;</span>
              <input tcPesos matInput formControlName="valorMensual" min="1" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-32">
              <mat-label>Descuento anual (%)</mat-label>
              <input matInput type="number" formControlName="descuentoAnualPct" min="0" max="90" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-40">
              <mat-label>Vigente desde</mat-label>
              <input matInput [matDatepicker]="selectorFecha1" formControlName="vigenteDesde" />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Crear plan</button>
          </div>
        </form>
      </section>

      @if (planes().length === 0) {
        <tc-vacio icono="sell">No hay planes. Sin ellos las tiendas no pueden pautar.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar plan" />
        <div class="tc-tabla-contenedor">
          <table class="tc-tabla w-full max-w-4xl">
            <thead>
              <tr>
                <th scope="col" tcColumna="plan" [tabla]="tabla">Plan</th>
                <th scope="col" class="tc-num" tcColumna="radio" [tabla]="tabla">Radio</th>
                <th scope="col" class="tc-num" tcColumna="mensual" [tabla]="tabla">Mensual</th>
                <th scope="col" class="tc-num" tcColumna="descuento" [tabla]="tabla">
                  Desc. anual
                </th>
                <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (p of tabla.filas(); track p.id) {
                <tr>
                  <td>{{ p.nombre }}</td>
                  <td class="tc-num">{{ p.radioKm }} km</td>
                  <td class="tc-num">{{ pesos(p.valorMensual) }}</td>
                  <td class="tc-num">{{ pct(p.descuentoAnualPct) }}</td>
                  <td>
                    Desde {{ p.vigenteDesde | date: 'd MMM y' }}
                    @if (p.vigenteHasta) {
                      <span class="tc-pastilla"
                        >Retirado {{ p.vigenteHasta | date: 'd MMM y' }}</span
                      >
                    }
                  </td>
                  <td class="tc-num">
                    @if (!p.vigenteHasta) {
                      <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(p)">
                        Retirar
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
export class PlanesPlataforma {
  protected readonly pct = porcentajeTexto;
  readonly planes = input.required<PlanPublicidad[]>();
  readonly cambio = output<void>();

  private readonly api = inject(PlataformaComercioApi);
  private readonly aviso = inject(MatSnackBar);

  protected readonly pesos = pesos;
  protected readonly ocupado = signal(false);
  protected readonly tabla = new FiltroTabla<PlanPublicidad>(this.planes, [
    { clave: 'plan', titulo: 'Plan', valor: (p) => p.nombre, filtro: 'texto' },
    { clave: 'radio', titulo: 'Radio', valor: (p) => p.radioKm, filtro: 'ninguno' },
    { clave: 'mensual', titulo: 'Mensual', valor: (p) => p.valorMensual, filtro: 'ninguno' },
    {
      clave: 'descuento',
      titulo: 'Desc. anual',
      valor: (p) => p.descuentoAnualPct,
      filtro: 'ninguno',
    },
    { clave: 'vigencia', titulo: 'Vigencia', valor: (p) => p.vigenteDesde, filtro: 'ninguno' },
  ]);

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(100)]],
    radioKm: [1, [Validators.required, Validators.min(0.5), Validators.max(50)]],
    valorMensual: [0, [Validators.required, Validators.min(1)]],
    descuentoAnualPct: [0, [Validators.required, Validators.min(0), Validators.max(90)]],
    vigenteDesde: [aFechaLocal(new Date()), Validators.required],
  });

  private async hacer(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 5000 });
      this.cambio.emit();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async crear(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const datos = this.formulario.getRawValue();
    if (await this.hacer(() => this.api.crearPlan(datos), 'Plan creado.')) {
      this.formulario.reset();
    }
  }

  protected async retirar(p: PlanPublicidad): Promise<void> {
    await this.hacer(
      () => this.api.retirarPlan(p.id),
      `«${p.nombre}» ya no se ofrece. Las pautas vigentes siguen hasta su fin.`,
    );
  }
}
