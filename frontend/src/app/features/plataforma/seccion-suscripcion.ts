import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { SuscripcionesApi } from '../../core/api/suscripciones-api';
import { ErrorApi } from '../../core/api/tipos';
import type {
  CondicionNegociada,
  DetalleFacturaSuscripcion,
  DetalleSuscripcion,
  FacturaSuscripcion,
  MetodoPagoSuscripcion,
  Periodicidad,
  TipoCondicion,
} from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_FACTURA_SUSCRIPCION,
  NOMBRE_ESTADO_SUSCRIPCION,
  NOMBRE_METODO_PAGO_SUSCRIPCION,
  NOMBRE_PERIODICIDAD,
  NOMBRE_TIPO_CONDICION,
} from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

const TIPOS_CONDICION = Object.keys(NOMBRE_TIPO_CONDICION) as TipoCondicion[];
const PERIODICIDADES = Object.keys(NOMBRE_PERIODICIDAD) as Periodicidad[];
const METODOS = Object.keys(NOMBRE_METODO_PAGO_SUSCRIPCION) as MetodoPagoSuscripcion[];
const NUMERO = /^\d{1,13}(\.\d{1,2})?$/;

/**
 * SUPER_ADMIN, dentro del detalle de un conjunto: crear la suscripción, cambiar su periodicidad,
 * negociar condiciones, ver las facturas con su cálculo, registrar pagos manuales, anular y cancelar.
 */
@Component({
  selector: 'tc-seccion-suscripcion',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <section class="tc-panel" id="suscripcion" aria-labelledby="titulo-suscripcion">
      <div class="tc-panel-cabecera">
        <span class="tc-panel-icono" aria-hidden="true"><mat-icon>receipt</mat-icon></span>
        <h2 id="titulo-suscripcion">Suscripción a tuCasa</h2>
      </div>
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (detalle(); as d) {
        @let s = d.suscripcion;
        <dl class="tc-kpis">
          <div class="tc-kpi">
            <dt>Estado</dt>
            <dd class="!text-base">
              <span
                class="tc-pastilla tc-estado-punto"
                [class.tc-ok]="s.estado === 'ACTIVA'"
                [class.tc-espera]="s.estado === 'PRUEBA'"
                [class.tc-mal]="s.estado === 'EN_MORA' || s.estado === 'SUSPENDIDA'"
              >
                {{ nombresEstado[s.estado] }}
              </span>
            </dd>
          </div>
          <div class="tc-kpi">
            <dt>Periodicidad</dt>
            <dd>{{ nombresPeriodicidad[s.periodicidad] }}</dd>
          </div>
          <div class="tc-kpi">
            <dt>Viviendas facturables</dt>
            <dd>{{ d.viviendas }}</dd>
          </div>
          <div class="tc-kpi">
            <dt>{{ s.finPrueba ? 'Prueba hasta' : 'Inicio' }}</dt>
            <dd>
              {{ (s.finPrueba ?? s.fechaInicio) | date: 'dd/MM/yyyy' }}
            </dd>
          </div>
        </dl>

        @if (s.reanudadaDesde && s.estado !== 'CANCELADA') {
          <div class="tc-nota">
            <mat-icon aria-hidden="true">restart_alt</mat-icon>
            <p>Reactivada: el cobro se reanudó el {{ s.reanudadaDesde | date: 'dd/MM/yyyy' }}.</p>
          </div>
        }
        @if (s.estado === 'CANCELADA') {
          <div class="tc-nota tc-nota-atencion">
            <mat-icon aria-hidden="true">cancel</mat-icon>
            <p>
              Cancelada el {{ s.canceladaEn | date: 'dd/MM/yyyy' }}: {{ s.motivoCancelacion }}
            </p>
          </div>
          @if (pendientes()) {
            <p class="tc-error" role="alert" data-facturas-pendientes>{{ pendientes() }}</p>
          }
          <div class="flex flex-wrap items-center gap-2">
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="reactivar()">
              Reactivar
            </button>
          </div>
        } @else {
          <div class="flex flex-wrap items-center gap-3">
            <mat-form-field>
              <mat-label>Periodicidad</mat-label>
              <mat-select
                [value]="s.periodicidad"
                (selectionChange)="cambiarPeriodicidad($event.value)"
              >
                @for (p of periodicidades; track p) {
                  <mat-option [value]="p">{{ nombresPeriodicidad[p] }}</mat-option>
                }
              </mat-select>
              <mat-hint>Aplica desde la próxima factura.</mat-hint>
            </mat-form-field>
            <button
              mat-stroked-button
              type="button"
              class="tc-boton-peligro"
              [disabled]="ocupado()"
              (click)="cancelar()"
            >
              Cancelar suscripción
            </button>
          </div>
        }
      } @else if (cargada()) {
        <div class="tc-nota" role="note" data-gracia>
          <mat-icon aria-hidden="true">info</mat-icon>
          <p>
            Este conjunto aún no tiene suscripción.
            @if (graciaHasta(); as hasta) {
              @if (hasta < hoy) {
                Su prueba terminó el {{ hasta | date: 'dd/MM/yyyy' }}: la administración está en
                solo lectura hasta que crees la suscripción.
              } @else {
                Está en prueba hasta el {{ hasta | date: 'dd/MM/yyyy' }}; después la administración
                quedará en solo lectura hasta que crees la suscripción.
              }
            }
          </p>
        </div>
        <form
          [formGroup]="nueva"
          class="flex max-w-xl flex-wrap items-center gap-3"
          (ngSubmit)="crear()"
        >
          <mat-form-field>
            <mat-label>Periodicidad</mat-label>
            <mat-select formControlName="periodicidad">
              @for (p of periodicidades; track p) {
                <mat-option [value]="p">{{ nombresPeriodicidad[p] }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Fecha de inicio</mat-label>
            <input
              matInput
              [matDatepicker]="selectorFecha5"
              formControlName="fechaInicio"
              [min]="hoy"
            />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha5" />
            <mat-datepicker #selectorFecha5 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <button mat-flat-button type="submit" [disabled]="ocupado()">Crear suscripción</button>
        </form>
      }
    </section>

    @if (detalle(); as d) {
      @let s = d.suscripcion;
      <section class="tc-panel" id="condiciones-negociadas" aria-labelledby="titulo-condiciones">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>handshake</mat-icon></span>
          <div class="min-w-0 flex-1">
            <h2 id="titulo-condiciones">Condiciones negociadas</h2>
            <p class="tc-secundario m-0 mt-0.5 text-sm">
              Ajustes pactados sobre la tarifa base del conjunto.
            </p>
          </div>
          <span class="tc-pastilla">{{ d.condiciones.length }} registradas</span>
        </div>

        @if (d.condiciones.length > 0) {
          <ul class="tc-lista-entidades mb-4">
            @for (c of d.condiciones; track c.id) {
              <li class="tc-entidad-fila">
                <div class="min-w-0">
                  <p class="m-0 flex flex-wrap items-center gap-2 font-semibold">
                    <span>{{ nombresCondicion[c.tipo] }}: {{ c.valor }}</span>
                    <span class="tc-pastilla tc-info">
                      {{ c.vigenteDesde | date: 'dd/MM/yyyy' }} →
                      {{ c.vigenteHasta ? (c.vigenteHasta | date: 'dd/MM/yyyy') : 'sin fin' }}
                    </span>
                  </p>
                  <p class="tc-secundario m-0 mt-0.5 text-sm">
                    {{ c.motivo }} · aprobó {{ c.aprobadaPorNombre }}
                  </p>
                </div>
                @if (!c.vigenteHasta && s.estado !== 'CANCELADA') {
                  <button mat-stroked-button type="button" (click)="elegirCondicion(c)">
                    Terminar
                  </button>
                }
              </li>
            }
          </ul>
        } @else {
          <p class="tc-secundario mb-4 mt-0 text-sm">Sin condiciones: aplica la tarifa base.</p>
        }

        @if (condicionATerminar(); as c) {
          <form
            [formGroup]="fin"
            class="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-solid bg-[var(--mat-sys-surface-container-low)] p-3"
            (ngSubmit)="terminarCondicion(c)"
          >
            <mat-form-field>
              <mat-label>Último día de «{{ nombresCondicion[c.tipo] }}»</mat-label>
              <input
                matInput
                [matDatepicker]="selectorFecha1"
                formControlName="vigenteHasta"
                [min]="hoy"
              />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Terminar condición</button>
            <button mat-button type="button" (click)="condicionATerminar.set(null)">
              Cancelar
            </button>
          </form>
        }

        @if (s.estado !== 'CANCELADA') {
          <form
            [formGroup]="condicion"
            class="flex flex-col gap-1 rounded-2xl border border-solid bg-[var(--mat-sys-surface-container-low)] p-4"
            (ngSubmit)="registrarCondicion()"
          >
            <h3 class="mb-2 mt-0 text-base font-semibold">Nueva condición negociada</h3>
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2 lg:grid-cols-4">
              <mat-form-field>
                <mat-label>Condición</mat-label>
                <mat-select formControlName="tipo">
                  @for (t of tiposCondicion; track t) {
                    <mat-option [value]="t">{{ nombresCondicion[t] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Valor</mat-label>
                <input matInput formControlName="valor" inputmode="decimal" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Desde</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorFecha2"
                  formControlName="vigenteDesde"
                  [min]="hoy"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
                <mat-datepicker #selectorFecha2 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Hasta (opcional)</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorFecha3"
                  formControlName="vigenteHasta"
                  [min]="hoy"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha3" />
                <mat-datepicker #selectorFecha3 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-form-field>
              <mat-label>Motivo de la negociación</mat-label>
              <input matInput formControlName="motivo" maxlength="500" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button mat-stroked-button type="submit" [disabled]="ocupado()">
                Registrar condición
              </button>
            </div>
          </form>
        }
      </section>

      <section class="tc-panel" id="facturas-suscripcion" aria-labelledby="titulo-facturas">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>receipt_long</mat-icon></span>
          <h2 id="titulo-facturas">Facturas</h2>
          <span class="tc-pastilla">{{ facturas().length }} emitidas</span>
        </div>
        <tc-barra-tabla [tabla]="tablaFacturas" etiqueta="Buscar factura por número o estado" />
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="numero" [tabla]="tablaFacturas">N.º</th>
                <th scope="col" tcColumna="periodo" [tabla]="tablaFacturas">Periodo</th>
                <th scope="col" tcColumna="viviendas" [tabla]="tablaFacturas">Viviendas</th>
                <th scope="col" class="tc-num" tcColumna="total" [tabla]="tablaFacturas">Total</th>
                <th scope="col" class="tc-num" tcColumna="saldo" [tabla]="tablaFacturas">Saldo</th>
                <th scope="col" tcColumna="vence" [tabla]="tablaFacturas">Vence</th>
                <th scope="col" tcColumna="estado" [tabla]="tablaFacturas">Estado</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (f of tablaFacturas.filas(); track f.id) {
                <tr>
                  <td class="font-semibold">#{{ f.numero }}</td>
                  <td>
                    {{ f.periodoDesde | date: 'dd/MM/yyyy' }} a
                    {{ f.periodoHasta | date: 'dd/MM/yyyy' }}
                  </td>
                  <td>{{ f.cantidadViviendas }}</td>
                  <td class="tc-num">{{ pesos(f.valorTotal) }}</td>
                  <td class="tc-num font-semibold">{{ pesos(f.saldo) }}</td>
                  <td>{{ f.fechaVencimiento | date: 'dd/MM/yyyy' }}</td>
                  <td>
                    <span
                      class="tc-pastilla"
                      [class.tc-ok]="f.estado === 'PAGADA'"
                      [class.tc-mal]="f.estado === 'VENCIDA'"
                      [class.tc-espera]="f.estado === 'PENDIENTE'"
                    >
                      {{ nombresEstadoFactura[f.estado] }}
                    </span>
                  </td>
                  <td class="whitespace-nowrap">
                    <button mat-button type="button" (click)="verFactura(f)">Detalle</button>
                    <button mat-button type="button" (click)="descargar(f)">PDF</button>
                  </td>
                </tr>
              } @empty {
                @if (facturas().length === 0) {
                  <tr>
                    <td colspan="8" class="tc-secundario py-6 text-center">Sin facturas todavía.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
        </div>

        @if (factura(); as df) {
          @let f = df.factura;
          <article
            class="mt-4 rounded-2xl border border-solid bg-[var(--mat-sys-surface-container-low)] p-5"
            aria-labelledby="factura-detalle"
          >
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h3 id="factura-detalle" class="m-0 text-lg font-semibold">
                Factura {{ f.numero }} · {{ nombresEstadoFactura[f.estado] }}
              </h3>
              <button mat-button type="button" (click)="factura.set(null)">Cerrar detalle</button>
            </div>
            <div
              class="tc-tabla-contenedor"
              role="region"
              aria-label="Facturas de la suscripción"
              tabindex="0"
            >
              <table class="tc-tabla w-full">
                <tbody>
                  @for (p of f.pasos; track $index) {
                    <tr>
                      <td>
                        {{ p.concepto }}
                        @if (p.negociado) {
                          <span class="tc-pastilla tc-info ms-1">negociado</span>
                        }
                      </td>
                      <td class="tc-num">{{ pesos(p.valor) }}</td>
                    </tr>
                  }
                  <tr>
                    <th scope="row">Total</th>
                    <td class="tc-num font-bold">{{ pesos(f.valorTotal) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            @if (f.motivoAnulacion) {
              <p class="tc-error mt-3">Anulada: {{ f.motivoAnulacion }}</p>
            }
            <h4 class="mb-2 mt-4 text-sm font-semibold uppercase tracking-wide">Pagos</h4>
            <ul class="tc-lista-entidades">
              @for (p of df.pagos; track p.id) {
                <li class="tc-entidad-fila text-sm">
                  <span>
                    <strong>{{ pesos(p.monto) }}</strong> · {{ nombresMetodo[p.metodo] }}
                    {{ p.referencia }}
                  </span>
                  <span class="tc-secundario">
                    {{ p.fechaPago | date: 'dd/MM/yyyy' }} · registró {{ p.registradoPorNombre }}
                  </span>
                </li>
              } @empty {
                <li class="tc-secundario text-sm">Sin pagos.</li>
              }
            </ul>
            @if (f.saldo > 0 && f.estado !== 'ANULADA') {
              <form
                [formGroup]="pago"
                class="mt-4 flex flex-col gap-1 border-t border-solid pt-4"
                (ngSubmit)="registrarPago(f)"
              >
                <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2 lg:grid-cols-4">
                  <mat-form-field>
                    <mat-label>Monto</mat-label>
                    <span matTextPrefix>$&nbsp;</span>
                    <input tcPesos matInput formControlName="monto" min="1" [max]="f.saldo" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Método</mat-label>
                    <mat-select formControlName="metodo">
                      @for (m of metodos; track m) {
                        <mat-option [value]="m">{{ nombresMetodo[m] }}</mat-option>
                      }
                    </mat-select>
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Referencia</mat-label>
                    <input matInput formControlName="referencia" maxlength="100" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Fecha del pago</mat-label>
                    <input
                      matInput
                      [matDatepicker]="selectorFecha4"
                      formControlName="fechaPago"
                      [max]="hoy"
                    />
                    <mat-datepicker-toggle matIconSuffix [for]="selectorFecha4" />
                    <mat-datepicker #selectorFecha4 />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                </div>
                <div class="flex flex-wrap gap-2">
                  <button mat-flat-button type="submit" [disabled]="ocupado()">
                    Registrar pago
                  </button>
                  @if (f.valorPagado === 0) {
                    <button mat-button type="button" [disabled]="ocupado()" (click)="anular(f)">
                      Anular factura
                    </button>
                  }
                </div>
              </form>
            }
          </article>
        }
      </section>
    }
  `,
})
export class SeccionSuscripcion {
  readonly conjuntoId = input.required<string>();

  private readonly api = inject(SuscripcionesApi);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly pesos = pesos;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly tiposCondicion = TIPOS_CONDICION;
  protected readonly periodicidades = PERIODICIDADES;
  protected readonly metodos = METODOS;
  protected readonly nombresEstado = NOMBRE_ESTADO_SUSCRIPCION;
  protected readonly nombresPeriodicidad = NOMBRE_PERIODICIDAD;
  protected readonly nombresCondicion = NOMBRE_TIPO_CONDICION;
  protected readonly nombresEstadoFactura = NOMBRE_ESTADO_FACTURA_SUSCRIPCION;
  protected readonly nombresMetodo = NOMBRE_METODO_PAGO_SUSCRIPCION;

  protected readonly detalle = signal<DetalleSuscripcion | null>(null);
  protected readonly facturas = computed<readonly FacturaSuscripcion[]>(
    () => this.detalle()?.facturas ?? [],
  );
  protected readonly tablaFacturas = new FiltroTabla<FacturaSuscripcion>(this.facturas, [
    { clave: 'numero', titulo: 'N.º', valor: (f) => f.numero, filtro: 'texto' },
    { clave: 'periodo', titulo: 'Periodo', valor: (f) => f.periodoDesde, filtro: 'ninguno' },
    {
      clave: 'viviendas',
      titulo: 'Viviendas',
      valor: (f) => f.cantidadViviendas,
      filtro: 'ninguno',
    },
    { clave: 'total', titulo: 'Total', valor: (f) => f.valorTotal, filtro: 'ninguno' },
    { clave: 'saldo', titulo: 'Saldo', valor: (f) => f.saldo, filtro: 'ninguno' },
    { clave: 'vence', titulo: 'Vence', valor: (f) => f.fechaVencimiento, filtro: 'ninguno' },
    {
      clave: 'estado',
      titulo: 'Estado',
      valor: (f) => NOMBRE_ESTADO_FACTURA_SUSCRIPCION[f.estado],
    },
  ]);
  protected readonly factura = signal<DetalleFacturaSuscripcion | null>(null);
  protected readonly condicionATerminar = signal<CondicionNegociada | null>(null);
  protected readonly cargada = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  /** Facturas vencidas que impiden reactivar (mensaje del servidor con sus números). */
  protected readonly pendientes = signal<string | null>(null);
  /** Sin suscripción: último día de la prueba contada desde la creación del conjunto. */
  protected readonly graciaHasta = signal<string | null>(null);

  protected readonly nueva = this.fb.group({
    periodicidad: this.fb.control<Periodicidad>('MENSUAL', Validators.required),
    fechaInicio: [this.hoy, Validators.required],
  });

  protected readonly condicion = this.fb.group({
    tipo: this.fb.control<TipoCondicion>('PRECIO_POR_VIVIENDA', Validators.required),
    valor: ['', [Validators.required, Validators.pattern(NUMERO)]],
    vigenteDesde: [this.hoy, Validators.required],
    vigenteHasta: [''],
    motivo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(500)]],
  });

  protected readonly fin = this.fb.group({ vigenteHasta: [this.hoy, Validators.required] });

  protected readonly pago = this.fb.group({
    monto: [0, [Validators.required, Validators.min(1)]],
    metodo: this.fb.control<MetodoPagoSuscripcion>('TRANSFERENCIA', Validators.required),
    referencia: ['', [Validators.required, Validators.maxLength(100)]],
    fechaPago: [this.hoy, Validators.required],
  });

  constructor() {
    effect(() => {
      this.factura.set(null);
      void this.cargar(this.conjuntoId());
    });
  }

  private async cargar(conjuntoId: string): Promise<void> {
    try {
      const suscripcion = (await this.api.suscripciones()).find((s) => s.conjuntoId === conjuntoId);
      this.detalle.set(suscripcion ? await this.api.detalle(suscripcion.id) : null);
      if (!suscripcion) {
        const sin = (await this.api.metricas()).sinSuscripcion.find((c) => c.id === conjuntoId);
        this.graciaHasta.set(sin?.graciaHasta ?? null);
      }
      const abierta = this.factura();
      if (abierta) this.factura.set(await this.api.detalleFactura(abierta.factura.id));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargada.set(true);
    }
  }

  private get suscripcionId(): string {
    const d = this.detalle();
    if (!d) throw new Error('Sin suscripción cargada');
    return d.suscripcion.id;
  }

  protected async crear(): Promise<void> {
    const v = this.nueva.getRawValue();
    await this.accion(
      () => this.api.crearSuscripcion({ conjuntoId: this.conjuntoId(), ...v }),
      'Suscripción creada.',
    );
  }

  protected async cambiarPeriodicidad(periodicidad: Periodicidad): Promise<void> {
    await this.accion(
      () => this.api.cambiarPeriodicidad(this.suscripcionId, periodicidad),
      'Periodicidad actualizada.',
    );
  }

  protected async cancelar(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Cancelar la suscripción',
      etiqueta: 'Motivo',
      descripcion:
        'Nadie del conjunto podrá usar tuCasa y las tareas del conjunto se detienen. Podrás ' +
        'reactivarla después si no quedan facturas vencidas.',
      accion: 'Cancelar suscripción',
    });
    if (!motivo) return;
    await this.accion(
      () => this.api.cancelar(this.suscripcionId, motivo),
      'Suscripción cancelada.',
    );
  }

  protected async reactivar(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Reactivar la suscripción',
      etiqueta: 'Motivo',
      descripcion:
        'El conjunto vuelve a operar y el cobro se reanuda desde hoy, sin cobrar el tiempo ' +
        'cancelado. Si hay facturas vencidas con saldo, primero registra el pago o anúlalas.',
      accion: 'Reactivar',
    });
    if (!motivo) return;
    this.pendientes.set(null);
    const ok = await this.accion(
      () => this.api.reactivar(this.suscripcionId, motivo),
      'Suscripción reactivada.',
      (e) => {
        if (e instanceof ErrorApi && e.codigo === 'FACTURAS_PENDIENTES') {
          this.pendientes.set(e.message);
          return true;
        }
        return false;
      },
    );
    if (ok) this.pendientes.set(null);
  }

  protected async registrarCondicion(): Promise<void> {
    const v = this.condicion.getRawValue();
    const ok = await this.accion(
      () =>
        this.api.registrarCondicion(this.suscripcionId, {
          ...v,
          motivo: v.motivo.trim(),
          vigenteHasta: v.vigenteHasta || null,
        }),
      'Condición registrada.',
    );
    if (ok) this.condicion.reset({ tipo: v.tipo, vigenteDesde: this.hoy });
  }

  protected elegirCondicion(condicion: CondicionNegociada): void {
    this.fin.reset({ vigenteHasta: this.hoy });
    this.condicionATerminar.set(condicion);
  }

  protected async terminarCondicion(condicion: CondicionNegociada): Promise<void> {
    const ok = await this.accion(
      () =>
        this.api.terminarCondicion(
          this.suscripcionId,
          condicion.id,
          this.fin.getRawValue().vigenteHasta,
        ),
      'Condición terminada.',
    );
    if (ok) this.condicionATerminar.set(null);
  }

  protected async verFactura(factura: FacturaSuscripcion): Promise<void> {
    try {
      this.factura.set(await this.api.detalleFactura(factura.id));
      this.pago.reset({
        monto: factura.saldo,
        metodo: 'TRANSFERENCIA',
        referencia: '',
        fechaPago: this.hoy,
      });
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async registrarPago(factura: FacturaSuscripcion): Promise<void> {
    const v = this.pago.getRawValue();
    const ok = await this.accion(
      () => this.api.registrarPago(factura.id, { ...v, referencia: v.referencia.trim() }),
      'Pago registrado.',
    );
    // Limpia la referencia para que un segundo envío no repita el mismo pago; el monto queda
    // en el nuevo saldo de la factura.
    if (ok) {
      this.pago.reset({
        monto: this.factura()?.factura.saldo ?? 0,
        metodo: v.metodo,
        referencia: '',
        fechaPago: this.hoy,
      });
    }
  }

  protected async anular(factura: FacturaSuscripcion): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Anular la factura ${factura.numero}`,
      etiqueta: 'Motivo',
      descripcion: 'El periodo se vuelve a facturar con las condiciones vigentes.',
      accion: 'Anular',
    });
    if (!motivo) return;
    await this.accion(() => this.api.anularFactura(factura.id, motivo), 'Factura anulada.');
  }

  protected async descargar(factura: FacturaSuscripcion): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.pdfFactura(factura.id)).url);
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    }
  }

  /** ``manejar`` atiende un error de forma propia; si devuelve ``false``, se muestra el aviso. */
  private async accion(
    ejecutar: () => Promise<unknown>,
    mensaje: string,
    manejar: (e: unknown) => boolean = () => false,
  ): Promise<boolean> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await ejecutar();
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
      return true;
    } catch (e) {
      if (!manejar(e)) this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      await this.cargar(this.conjuntoId());
      this.ocupado.set(false);
    }
  }
}
