import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { CarteraApi } from '../../core/api/cartera-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type { Documento, Fondo, TipoMovimientoFondo } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos, leerMonto, NOMBRE_MOVIMIENTO_FONDO } from './formato-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

type MovimientoFondo = Fondo['movimientos'][number];

/**
 * Los aportes los genera la facturación; aquí se registran usos, rendimientos y ajustes. El ajuste
 * a la baja (una corrección contable) va a la API como un AJUSTE con valor negativo.
 */
type OpcionMovimiento = Exclude<TipoMovimientoFondo, 'APORTE'> | 'AJUSTE_BAJA';
const OPCIONES: readonly { valor: OpcionMovimiento; texto: string }[] = [
  { valor: 'USO', texto: NOMBRE_MOVIMIENTO_FONDO.USO },
  { valor: 'RENDIMIENTO', texto: NOMBRE_MOVIMIENTO_FONDO.RENDIMIENTO },
  { valor: 'AJUSTE', texto: 'Ajuste que suma al fondo' },
  { valor: 'AJUSTE_BAJA', texto: 'Ajuste que resta del fondo' },
];

/** Días hacia atrás que admite la fecha de un movimiento (el mismo límite de la API). */
const DIAS_ATRAS_MAXIMO = 365;

/** Fondo de imprevistos (Ley 675, art. 35): saldo, movimientos y registro de usos con su soporte. */
@Component({
  selector: 'tc-cartera-fondo',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    TABLA_FILTRABLE,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (fondo(); as f) {
        <div class="max-w-xs rounded-lg border border-solid p-3">
          <p class="m-0 text-sm">Saldo del fondo</p>
          <p class="m-0 text-2xl font-medium" [class.tc-error]="f.saldo < 0">
            {{ pesos(f.saldo) }}
          </p>
        </div>
        @if (f.saldo < 0) {
          <p class="tc-aviso-error m-0 max-w-3xl" role="alert">
            <strong>El fondo de imprevistos está en negativo.</strong> Pasa cuando se anula una
            cuenta de cobro y se reversa su aporte después de haber usado el fondo. Los próximos
            aportes lo irán recuperando; mientras tanto no se puede registrar un uso del fondo.
          </p>
        }
      }
      @if (esAdmin()) {
        <form
          [formGroup]="formulario"
          class="flex max-w-3xl flex-col gap-1"
          (ngSubmit)="registrar()"
        >
          <h2 class="m-0 text-lg">Registrar movimiento</h2>
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
            <mat-form-field>
              <mat-label>Tipo</mat-label>
              <mat-select formControlName="tipo">
                @for (o of opciones; track o.valor) {
                  <mat-option [value]="o.valor">{{ o.texto }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Valor</mat-label>
              <span matTextPrefix>$&nbsp;</span>
              <input tcPesos="texto" matInput formControlName="valor" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Fecha</mat-label>
              <input
                matInput
                [matDatepicker]="selectorFecha1"
                [min]="fechaMinima"
                [max]="hoy"
                formControlName="fecha"
              />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          @if (esUso()) {
            <mat-form-field>
              <mat-label>Acta de asamblea que autoriza el uso</mat-label>
              <mat-select formControlName="acta">
                @for (a of actas(); track a.id) {
                  <mat-option [value]="a.id">{{ a.titulo }}</mat-option>
                } @empty {
                  <mat-option disabled value=""
                    >Publica el acta en Documentos para poder usar el fondo</mat-option
                  >
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <mat-form-field>
            <mat-label>Descripción</mat-label>
            <input matInput formControlName="descripcion" maxlength="500" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          @if (esBaja()) {
            <p class="m-0 text-sm">
              Un ajuste que resta corrige un error del registro (por ejemplo, un rendimiento mal
              digitado). Necesita el soporte que lo justifica y no puede dejar el fondo en negativo.
            </p>
          }
          <tc-campo-archivo
            [etiqueta]="
              'Soporte del movimiento (factura o comprobante)' +
              (exigeSoporte() ? '' : ' (opcional)')
            "
            accept="application/pdf,image/png,image/jpeg"
            [obligatorio]="exigeSoporte()"
            [(archivo)]="soporte"
          />
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado() || !listo()">
              Registrar
            </button>
          </div>
        </form>
      }
      @if (ocupado()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (fondo(); as f) {
        <section aria-labelledby="movimientos-titulo">
          <h2 id="movimientos-titulo" class="mb-1 text-lg">Movimientos</h2>
          @if (f.movimientos.length === 0) {
            <p>El fondo aún no tiene movimientos.</p>
          } @else {
            <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por descripción o tipo" />
            <div class="tc-tabla-contenedor max-h-[32rem]" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
                    <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
                    <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tabla">Valor</th>
                    <th scope="col" tcColumna="descripcion" [tabla]="tabla">Descripción</th>
                    <th scope="col" tcColumna="soporte" [tabla]="tabla">Soporte</th>
                  </tr>
                </thead>
                <tbody>
                  @for (m of tabla.filas(); track m.id) {
                    <tr>
                      <td>{{ m.fecha | date: 'dd/MM/yyyy' }}</td>
                      <td>{{ nombres[m.tipo] }}</td>
                      <td class="tc-num">{{ pesos(m.valor) }}</td>
                      <td>{{ m.descripcion }}</td>
                      <td>{{ m.tieneSoporte ? 'Sí' : 'No' }}</td>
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
export class CarteraFondo implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly registros = inject(RegistrosApi);
  protected readonly opciones = OPCIONES;
  protected readonly nombres = NOMBRE_MOVIMIENTO_FONDO;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly fechaMinima = aFechaLocal(
    new Date(Date.now() - DIAS_ATRAS_MAXIMO * 24 * 60 * 60 * 1000),
  );
  protected readonly pesos = formatearPesos;
  protected readonly fondo = signal<Fondo | null>(null);
  private readonly movimientos = computed<MovimientoFondo[]>(() => this.fondo()?.movimientos ?? []);
  protected readonly tabla = new FiltroTabla<MovimientoFondo>(this.movimientos, [
    { clave: 'fecha', titulo: 'Fecha', valor: (m) => m.fecha, filtro: 'ninguno' },
    { clave: 'tipo', titulo: 'Tipo', valor: (m) => NOMBRE_MOVIMIENTO_FONDO[m.tipo] },
    { clave: 'valor', titulo: 'Valor', valor: (m) => m.valor, filtro: 'ninguno' },
    { clave: 'descripcion', titulo: 'Descripción', valor: (m) => m.descripcion, filtro: 'texto' },
    { clave: 'soporte', titulo: 'Soporte', valor: (m) => (m.tieneSoporte ? 'Sí' : 'No') },
  ]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  private readonly soporte = signal<File | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['USO' as OpcionMovimiento, Validators.required],
    valor: ['', Validators.required],
    fecha: [aFechaLocal(new Date()), Validators.required],
    descripcion: ['', [Validators.required, Validators.maxLength(500)]],
    acta: [''],
  });
  private readonly tipo = toSignal(this.formulario.controls.tipo.valueChanges, {
    initialValue: this.formulario.controls.tipo.value,
  });
  protected readonly esUso = computed(() => this.tipo() === 'USO');
  protected readonly esBaja = computed(() => this.tipo() === 'AJUSTE_BAJA');
  protected readonly exigeSoporte = computed(() => this.esUso() || this.esBaja());
  protected readonly actas = signal<Documento[]>([]);

  ngOnInit(): void {
    void this.cargar();
  }

  protected listo(): boolean {
    if (this.formulario.invalid) return false;
    if (this.esBaja()) return this.soporte() !== null;
    return !this.esUso() || (this.formulario.controls.acta.value !== '' && this.soporte() !== null);
  }

  private async cargar(): Promise<void> {
    try {
      const [fondo, actas] = await Promise.all([
        this.api.fondo(),
        this.esAdmin() ? this.registros.documentos('ACTA_ASAMBLEA') : Promise.resolve([]),
      ]);
      this.fondo.set(fondo);
      this.actas.set(actas);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    }
  }

  protected async registrar(): Promise<void> {
    const v = this.formulario.getRawValue();
    const valor = leerMonto(v.valor);
    if (valor === null) {
      this.error.set('Escribe el valor en pesos, sin decimales.');
      return;
    }
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await this.api.registrarMovimientoFondo({
        tipo: v.tipo === 'AJUSTE_BAJA' ? 'AJUSTE' : v.tipo,
        valor: v.tipo === 'AJUSTE_BAJA' ? -valor : valor,
        fecha: v.fecha,
        descripcion: v.descripcion.trim(),
        actaDocumentoId: v.tipo === 'USO' ? v.acta : null,
        soporte: this.soporte(),
      });
      this.formulario.patchValue({ valor: '', descripcion: '' });
      await this.cargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
