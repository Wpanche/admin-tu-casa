import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { SuscripcionesApi } from '../../core/api/suscripciones-api';
import type { Tarifa } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos } from '../parqueaderos/residente-formato';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { porcentajeTexto } from '../../shared/formato';
import { CampoPesos } from '../../shared/campo-pesos';

const PORCENTAJE = /^\d{1,2}(\.\d{1,2})?$/;
const NIT = /^[0-9]{6,12}(-[0-9])?$/;

/**
 * SUPER_ADMIN: tarifa base general con sus versiones (tramos de viviendas, mínimo, descuento por
 * pago anual, prueba, gracia y plazo de pago) y los datos de tuCasa que aparecen en la factura.
 */
@Component({
  selector: 'tc-tarifas',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Tarifa y facturación</h1>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    <section aria-labelledby="tarifa-vigente">
      <h2 id="tarifa-vigente" class="text-lg">Versiones de la tarifa base</h2>
      <p class="max-w-3xl text-sm">
        Cada cambio crea una versión nueva con su fecha de vigencia. Las facturas ya emitidas no
        cambian. El cobro es escalonado: las viviendas llenan los tramos en orden y cada una paga el
        valor del tramo en el que cae (por ejemplo, con tramos de 1 a 50 y de 51 en adelante, un
        conjunto de 120 paga 50 al primer valor y 70 al segundo).
      </p>
      @for (t of tarifas(); track t.id) {
        <article class="tc-tarjeta mb-3">
          <h3 class="m-0 text-base font-medium">
            {{ t.nombre }} · desde {{ t.vigenteDesde | date: 'dd/MM/yyyy' }}
          </h3>
          <p class="m-0 text-sm">
            Mínimo mensual {{ pesos(t.valorMinimoMensual) }} · descuento anual
            {{ pct(t.descuentoPagoAnualPct) }} · {{ t.diasPrueba }} días de prueba ·
            {{ t.diasGracia }} días de gracia · vence a los {{ t.diasPago }} días
          </p>
          <ul class="m-0 mt-1 text-sm">
            @for (r of t.tramos; track r.viviendasDesde) {
              <li>
                {{ r.viviendasDesde
                }}{{ r.viviendasHasta ? ' a ' + r.viviendasHasta : ' o más' }} viviendas:
                {{ pesos(r.valorPorVivienda) }} por vivienda
              </li>
            }
          </ul>
        </article>
      } @empty {
        <p>Aún no hay tarifa base. Sin ella no se pueden crear suscripciones.</p>
      }
    </section>

    <section aria-labelledby="nueva-tarifa" class="mt-4">
      <h2 id="nueva-tarifa" class="text-lg">Nueva versión</h2>
      <form [formGroup]="tarifa" class="flex max-w-4xl flex-col gap-1" (ngSubmit)="crearTarifa()">
        <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
          <mat-form-field>
            <mat-label>Nombre</mat-label>
            <input matInput formControlName="nombre" maxlength="100" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Vigente desde</mat-label>
            <input
              matInput
              [matDatepicker]="selectorFecha1"
              formControlName="vigenteDesde"
              [min]="hoy"
            />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Valor mínimo mensual</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input tcPesos matInput formControlName="valorMinimoMensual" min="0" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Descuento por pago anual (%)</mat-label>
            <input matInput formControlName="descuentoPagoAnualPct" inputmode="decimal" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Días de prueba</mat-label>
            <input matInput type="number" formControlName="diasPrueba" min="0" max="365" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Días de gracia</mat-label>
            <input matInput type="number" formControlName="diasGracia" min="0" max="365" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Días para pagar la factura</mat-label>
            <input matInput type="number" formControlName="diasPago" min="1" max="90" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <h3 class="m-0 text-base">Tramos de viviendas</h3>
        <p class="m-0 text-sm">
          El primero empieza en 1 vivienda, son contiguos y el último queda abierto.
        </p>
        <div formArrayName="tramos" class="flex flex-col">
          @for (t of tramos.controls; track $index; let i = $index) {
            <div [formGroupName]="i" class="grid grid-cols-1 items-center gap-x-3 sm:grid-cols-4">
              <mat-form-field>
                <mat-label>Desde (viviendas)</mat-label>
                <input matInput type="number" formControlName="viviendasDesde" min="1" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Hasta (vacío = sin límite)</mat-label>
                <input matInput type="number" formControlName="viviendasHasta" min="1" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Valor por vivienda</mat-label>
                <span matTextPrefix>$&nbsp;</span>
                <input tcPesos matInput formControlName="valorPorVivienda" min="1" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <div>
                <button
                  mat-button
                  type="button"
                  [disabled]="tramos.length === 1"
                  (click)="tramos.removeAt(i)"
                >
                  Quitar tramo
                </button>
              </div>
            </div>
          }
        </div>
        <div class="flex gap-2">
          <button mat-stroked-button type="button" (click)="agregarTramo()">
            <mat-icon>add</mat-icon> Agregar tramo
          </button>
          <button mat-flat-button type="submit" [disabled]="ocupado()">Crear versión</button>
        </div>
      </form>
    </section>

    <section aria-labelledby="emisor" class="mt-6">
      <h2 id="emisor" class="text-lg">Datos de facturación de tuCasa</h2>
      <p class="max-w-3xl text-sm">
        Aparecen en cada factura de suscripción. Sin ellos no se crean suscripciones ni se emiten
        facturas.
      </p>
      <form [formGroup]="emisor" class="flex max-w-4xl flex-col gap-1" (ngSubmit)="guardarEmisor()">
        <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          <mat-form-field>
            <mat-label>Razón social</mat-label>
            <input matInput formControlName="razonSocial" maxlength="200" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>NIT</mat-label>
            <input matInput formControlName="nit" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Dirección</mat-label>
            <input matInput formControlName="direccion" maxlength="200" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Ciudad</mat-label>
            <input matInput formControlName="ciudad" maxlength="100" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Teléfono</mat-label>
            <input matInput formControlName="telefono" maxlength="30" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Correo de facturación</mat-label>
            <input matInput type="email" formControlName="email" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <mat-form-field>
          <mat-label>Instrucciones de pago</mat-label>
          <textarea
            matInput
            formControlName="instruccionesPago"
            rows="3"
            maxlength="1000"
          ></textarea>
          <mat-hint>Cuenta y forma de pago que verá el conjunto en la factura.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <div>
          <button mat-flat-button type="submit" [disabled]="ocupado()">Guardar datos</button>
        </div>
      </form>
    </section>

    <section aria-labelledby="sin-suscripcion" class="mt-6">
      <h2 id="sin-suscripcion" class="text-lg">Conjuntos sin suscripción</h2>
      <p class="max-w-3xl text-sm">
        Los conjuntos nuevos se crean con su suscripción. Los que ya existían sin ella están en
        prueba desde su creación con los días de prueba de la tarifa vigente ese día; si entonces no
        había tarifa, con los días de gracia de abajo. Al terminar, su administración queda en solo
        lectura hasta que se registre la suscripción.
      </p>
      <form
        [formGroup]="parametros"
        class="flex max-w-4xl flex-col gap-1"
        (ngSubmit)="guardarParametros()"
      >
        <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          <mat-form-field>
            <mat-label>Días de gracia sin tarifa</mat-label>
            <input
              matInput
              type="number"
              formControlName="diasGraciaSinSuscripcion"
              min="0"
              max="365"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Días de anticipación del aviso</mat-label>
            <input matInput type="number" formControlName="diasAvisoFinGracia" min="1" max="60" />
            <mat-hint>Se avisa a la administración antes de terminar la prueba.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div>
          <button mat-flat-button type="submit" [disabled]="ocupado()">Guardar parámetros</button>
        </div>
      </form>
    </section>
  `,
})
export class Tarifas implements OnInit {
  protected readonly pct = porcentajeTexto;
  private readonly api = inject(SuscripcionesApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);
  protected readonly pesos = formatearPesos;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly tarifas = signal<Tarifa[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);

  protected readonly tarifa = this.fb.group({
    nombre: ['', [Validators.required, Validators.maxLength(100)]],
    vigenteDesde: [this.hoy, Validators.required],
    valorMinimoMensual: [0, [Validators.required, Validators.min(0)]],
    descuentoPagoAnualPct: ['0', [Validators.required, Validators.pattern(PORCENTAJE)]],
    diasPrueba: [0, [Validators.required, Validators.min(0), Validators.max(365)]],
    diasGracia: [0, [Validators.required, Validators.min(0), Validators.max(365)]],
    diasPago: [1, [Validators.required, Validators.min(1), Validators.max(90)]],
    tramos: this.fb.array([this.nuevoTramo(1)]),
  });

  protected readonly emisor = this.fb.group({
    razonSocial: ['', [Validators.required, Validators.maxLength(200)]],
    nit: ['', [Validators.required, Validators.pattern(NIT)]],
    direccion: ['', [Validators.required, Validators.maxLength(200)]],
    ciudad: ['', [Validators.required, Validators.maxLength(100)]],
    telefono: ['', Validators.maxLength(30)],
    email: ['', [Validators.required, Validators.email]],
    instruccionesPago: ['', [Validators.required, Validators.maxLength(1000)]],
  });

  protected readonly parametros = this.fb.group({
    diasGraciaSinSuscripcion: [0, [Validators.required, Validators.min(0), Validators.max(365)]],
    diasAvisoFinGracia: [1, [Validators.required, Validators.min(1), Validators.max(60)]],
  });

  protected get tramos(): FormArray {
    return this.tarifa.controls.tramos;
  }

  ngOnInit(): void {
    void this.cargar();
  }

  private nuevoTramo(desde: number) {
    return this.fb.group({
      viviendasDesde: [desde, [Validators.required, Validators.min(1)]],
      viviendasHasta: this.fb.control<number | null>(null, Validators.min(1)),
      valorPorVivienda: [0, [Validators.required, Validators.min(1)]],
    });
  }

  protected agregarTramo(): void {
    const ultimo = this.tarifa.controls.tramos.at(-1)?.getRawValue();
    const desde = ultimo?.viviendasHasta ? ultimo.viviendasHasta + 1 : 1;
    this.tarifa.controls.tramos.push(this.nuevoTramo(desde));
  }

  private async cargar(): Promise<void> {
    try {
      const [tarifas, datos, parametros] = await Promise.all([
        this.api.tarifas(),
        this.api.datosFacturacion(),
        this.api.parametros(),
      ]);
      this.tarifas.set(tarifas);
      if (datos) this.emisor.reset({ ...datos, telefono: datos.telefono ?? '' });
      this.parametros.reset(parametros);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    }
  }

  protected async crearTarifa(): Promise<void> {
    if (this.tarifa.invalid) return;
    const v = this.tarifa.getRawValue();
    await this.ejecutar(async () => {
      await this.api.crearTarifa({
        ...v,
        nombre: v.nombre.trim(),
        tramos: v.tramos.map((t) => ({ ...t, viviendasHasta: t.viviendasHasta || null })),
      });
      this.aviso.open('Versión de la tarifa creada.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async guardarEmisor(): Promise<void> {
    if (this.emisor.invalid) return;
    const v = this.emisor.getRawValue();
    await this.ejecutar(async () => {
      await this.api.guardarDatosFacturacion({ ...v, telefono: v.telefono.trim() || null });
      this.aviso.open('Datos de facturación guardados.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async guardarParametros(): Promise<void> {
    if (this.parametros.invalid) return;
    const v = this.parametros.getRawValue();
    await this.ejecutar(async () => {
      await this.api.guardarParametros(v);
      this.aviso.open('Parámetros guardados.', 'Cerrar', { duration: 4000 });
    });
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await accion();
      await this.cargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
