import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { MatDialog } from '@angular/material/dialog';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { PresupuestoApi } from '../../core/api/presupuesto-api';
import { ErrorApi } from '../../core/api/tipos';
import type {
  CuotaUnidad,
  EjecucionPresupuestal,
  EstadoRubro,
  Presupuesto as VistaPresupuesto,
  SimulacionCuotas,
  VersionPresupuesto,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { formatearPesos } from '../cartera/formato-cartera';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { coeficienteExacto, coeficienteLegible } from '../../shared/coeficientes';
import { pedirTexto } from '../../shared/dialogo-texto';
import { planAplicarCuota } from './aplicar-cuota';
import { abrirAsistentePresupuesto } from './asistente-presupuesto';
import { porcentajeTexto } from '../../shared/formato';
import { CampoPesos } from '../../shared/campo-pesos';

type LineaEjecucion = EjecucionPresupuestal['lineas'][number];

const NOMBRE_ESTADO_RUBRO: Record<EstadoRubro, string> = {
  EN_RANGO: 'En rango',
  POR_ENCIMA: 'Por encima a la fecha',
  EXCEDIDO: 'Excedido',
  SIN_PRESUPUESTO: 'Sin presupuesto',
};

const CLASE_ESTADO_RUBRO: Record<EstadoRubro, string> = {
  EN_RANGO: 'tc-ok',
  POR_ENCIMA: 'tc-espera',
  EXCEDIDO: 'tc-mal',
  SIN_PRESUPUESTO: 'tc-mal',
};

const ROLES_GESTION = ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'] as const;
/** Años que se pueden consultar alrededor del actual. */
const ANIOS_ATRAS = 3;

const MESES = Array.from({ length: 12 }, (_, i) =>
  new Intl.DateTimeFormat('es-CO', { month: 'short' }).format(new Date(2000, i, 1)),
);

/**
 * Presupuesto anual: la administración arma el borrador (gastos por categoría y otros
 * ingresos), registra la aprobación de la asamblea con el acta y ve la cuota resultante por
 * unidad. Todos los que ven los informes siguen su ejecución.
 */
@Component({
  selector: 'tc-presupuesto',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTabsModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  styles: `
    .tc-resumen {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 11rem), 1fr));
      gap: 0.75rem;
    }
    .tc-cifra {
      font: var(--mat-sys-title-large);
      font-variant-numeric: tabular-nums;
      margin: 0.25rem 0 0;
    }
    .tc-rotulo {
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
      margin: 0;
    }
    /* Barra de avance: lo pagado frente al año, con una marca en lo presupuestado a la fecha. */
    .tc-avance {
      position: relative;
      height: 0.5rem;
      min-width: 6rem;
      border-radius: 999px;
      background: var(--mat-sys-surface-container-highest);
      overflow: hidden;
    }
    .tc-avance-relleno {
      height: 100%;
      border-radius: inherit;
      background: var(--mat-sys-primary);
      transition: width var(--tc-duracion-media) var(--tc-curva);
    }
    .tc-avance-relleno.tc-excedido {
      background: var(--mat-sys-error);
    }
    .tc-avance-marca {
      position: absolute;
      top: 0;
      bottom: 0;
      width: 2px;
      background: var(--mat-sys-on-surface);
    }
  `,
  template: `
    <div class="flex flex-wrap gap-3">
      <h1 class="m-0 flex-1 text-2xl">Presupuesto</h1>
      @if (esAdmin() && vista(); as v) {
        <button mat-stroked-button type="button" class="self-center" (click)="abrirAsistente(v)">
          <mat-icon>help</mat-icon> ¿Cómo se llena?
        </button>
      }
      <mat-form-field subscriptSizing="dynamic" class="w-36">
        <mat-label>Año</mat-label>
        <mat-select [value]="anio()" (selectionChange)="cambiarAnio($event.value)">
          @for (a of anios; track a) {
            <mat-option [value]="a">{{ a }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (vista(); as v) {
      @if (v.versiones[0]; as aprobado) {
        <p class="tc-aviso mt-3 flex flex-wrap items-center gap-2">
          <mat-icon aria-hidden="true">verified</mat-icon>
          <span class="flex-1">
            Aprobado por la asamblea del {{ aprobado.fechaAsamblea | date: 'dd/MM/yyyy' }}
            @if (aprobado.version > 1) {
              (reforma, versión {{ aprobado.version }})
            }
            · cuota ordinaria de {{ pesos(aprobado.proyecto.cuotaMensual) }} al mes.
          </span>
          @if (puedeAplicar(v, aprobado)) {
            <button
              mat-flat-button
              type="button"
              [disabled]="ocupado()"
              (click)="aplicarCuota(aprobado)"
            >
              <mat-icon>published_with_changes</mat-icon> Aplicar a la cuota
            </button>
          }
          <button mat-button type="button" (click)="descargarActa(aprobado.version)">
            Ver acta
          </button>
        </p>
      } @else {
        <p class="tc-aviso mt-3">
          La asamblea aún no ha aprobado el presupuesto {{ v.anio }}.
          @if (gestion()) {
            La ejecución se mide contra el borrador mientras tanto.
          }
        </p>
      }
    }

    <mat-tab-group
      class="mt-2"
      mat-stretch-tabs="false"
      animationDuration="0ms"
      [selectedIndex]="pestana()"
      (selectedIndexChange)="pestana.set($event)"
    >
      <mat-tab label="Ejecución">
        @if (ejecucion(); as e) {
          <section aria-labelledby="titulo-ejecucion" class="pt-4">
            <h2 id="titulo-ejecucion" class="text-lg">
              Ejecución a {{ e.corte === 12 ? 'diciembre' : nombreMes(e.corte) }} de {{ e.anio }}
              @if (e.version === null) {
                <span class="tc-pastilla tc-espera ms-2 align-middle">Borrador</span>
              }
            </h2>
            <div class="tc-resumen">
              <div class="tc-tarjeta">
                <p class="tc-rotulo">Presupuesto del año</p>
                <p class="tc-cifra">{{ pesos(e.totalPresupuesto) }}</p>
              </div>
              <div class="tc-tarjeta">
                <p class="tc-rotulo">Presupuestado a la fecha</p>
                <p class="tc-cifra">{{ pesos(e.totalALaFecha) }}</p>
              </div>
              <div class="tc-tarjeta">
                <p class="tc-rotulo">Pagado</p>
                <p class="tc-cifra">{{ pesos(e.totalEjecutado) }}</p>
              </div>
              <div class="tc-tarjeta">
                <p class="tc-rotulo">Aprobado sin pagar</p>
                <p class="tc-cifra">{{ pesos(e.totalComprometido) }}</p>
              </div>
            </div>

            <tc-barra-tabla [tabla]="tablaEjecucion" etiqueta="Buscar categoría" />
            <div
              class="tc-tabla-contenedor mt-4"
              role="region"
              aria-label="Ejecución por categoría"
              tabindex="0"
            >
              <table class="tc-tabla w-full">
                <caption class="sr-only">
                  Lo pagado en cada categoría frente a su presupuesto. La marca de la barra es lo
                  presupuestado a la fecha.
                </caption>
                <thead>
                  <tr>
                    <th scope="col" tcColumna="categoria" [tabla]="tablaEjecucion">Categoría</th>
                    <th scope="col" class="tc-num" tcColumna="anual" [tabla]="tablaEjecucion">
                      Presupuesto anual
                    </th>
                    <th scope="col" class="tc-num" tcColumna="aLaFecha" [tabla]="tablaEjecucion">
                      A la fecha
                    </th>
                    <th scope="col" class="tc-num" tcColumna="pagado" [tabla]="tablaEjecucion">
                      Pagado
                    </th>
                    <th
                      scope="col"
                      class="tc-num"
                      tcColumna="comprometido"
                      [tabla]="tablaEjecucion"
                    >
                      Aprobado sin pagar
                    </th>
                    <th scope="col" class="tc-num" tcColumna="enTramite" [tabla]="tablaEjecucion">
                      En votación
                    </th>
                    <th scope="col" class="tc-num" tcColumna="disponible" [tabla]="tablaEjecucion">
                      Disponible
                    </th>
                    <th scope="col" tcColumna="avance" [tabla]="tablaEjecucion">Avance del año</th>
                    <th scope="col" tcColumna="estado" [tabla]="tablaEjecucion">Estado</th>
                  </tr>
                </thead>
                <tbody>
                  @for (l of tablaEjecucion.filas(); track l.categoriaId) {
                    <tr>
                      <th scope="row" class="font-normal">{{ l.nombre }}</th>
                      <td class="tc-num">{{ pesos(l.presupuestoAnual) }}</td>
                      <td class="tc-num">{{ pesos(l.presupuestoALaFecha) }}</td>
                      <td class="tc-num">{{ pesos(l.ejecutado) }}</td>
                      <td class="tc-num">{{ pesos(l.comprometido) }}</td>
                      <td class="tc-num">{{ pesos(l.enTramite) }}</td>
                      <td class="tc-num" [class.tc-error]="l.disponible < 0">
                        {{ pesos(l.disponible) }}
                      </td>
                      <td>
                        <div class="flex items-center gap-2">
                          <div class="tc-avance flex-1" aria-hidden="true">
                            <div
                              class="tc-avance-relleno"
                              [class.tc-excedido]="l.estado === 'EXCEDIDO'"
                              [style.width.%]="ancho(l.ejecutado, l.presupuestoAnual)"
                            ></div>
                            @if (l.presupuestoAnual > 0) {
                              <div
                                class="tc-avance-marca"
                                [style.left.%]="ancho(l.presupuestoALaFecha, l.presupuestoAnual)"
                              ></div>
                            }
                          </div>
                          <span class="tc-num w-14 text-sm">
                            {{ l.porcentaje === null ? '—' : pct(l.porcentaje) }}
                          </span>
                        </div>
                      </td>
                      <td>
                        <span class="tc-pastilla" [class]="claseEstado[l.estado]">
                          {{ nombreEstado[l.estado] }}
                        </span>
                      </td>
                    </tr>
                  } @empty {
                    @if (e.lineas.length === 0) {
                      <tr>
                        <td colspan="9" class="tc-vacio">
                          No hay rubros de gasto para {{ e.anio }}.
                        </td>
                      </tr>
                    }
                  }
                </tbody>
              </table>
            </div>

            @if (e.ingresos.length > 0) {
              <h3 class="mt-6 text-base">Cuotas por mes</h3>
              <p class="text-sm">
                Lo presupuestado es la cuota ordinaria y el fondo de imprevistos. Lo facturado
                incluye todos los conceptos de las cuentas de cobro.
              </p>
              <div
                class="tc-tabla-contenedor"
                role="region"
                aria-label="Cuotas por mes"
                tabindex="0"
              >
                <table class="tc-tabla w-full">
                  <thead>
                    <tr>
                      <th scope="col">Mes</th>
                      <th scope="col" class="tc-num">Presupuestado</th>
                      <th scope="col" class="tc-num">Facturado</th>
                      <th scope="col" class="tc-num">Recaudado</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (i of e.ingresos; track i.mes) {
                      <tr>
                        <th scope="row" class="font-normal capitalize">{{ nombreMes(i.mes) }}</th>
                        <td class="tc-num">{{ pesos(i.presupuestado) }}</td>
                        <td class="tc-num">{{ pesos(i.facturado) }}</td>
                        <td class="tc-num">{{ pesos(i.recaudado) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          </section>
        } @else if (!cargando()) {
          <p class="tc-vacio pt-4">{{ sinEjecucion() }}</p>
        }
      </mat-tab>

      @if (vista()?.borrador; as b) {
        <mat-tab label="Borrador y aprobación">
          <div class="grid gap-6 pt-4 lg:grid-cols-2">
            <section aria-labelledby="titulo-gastos">
              <h2 id="titulo-gastos" class="text-lg">Gastos</h2>
              <p class="text-sm">
                Son el presupuesto {{ anio() }} de cada categoría de egreso.
                @if (esAdmin()) {
                  Se editan en
                  <a routerLink="/admin/configuracion">Configuración › Egresos</a>.
                }
              </p>
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Categoría</th>
                    <th scope="col" class="tc-num">Año</th>
                    <th scope="col" class="tc-num">Mes</th>
                  </tr>
                </thead>
                <tbody>
                  @for (g of b.gastos; track g.categoriaId) {
                    <tr>
                      <th scope="row" class="font-normal">{{ g.nombre }}</th>
                      <td class="tc-num">{{ pesos(g.valor) }}</td>
                      <td class="tc-num">{{ pesos(mensual(g.valor)) }}</td>
                    </tr>
                  } @empty {
                    <tr>
                      <td colspan="3" class="tc-vacio">Ninguna categoría tiene presupuesto.</td>
                    </tr>
                  }
                </tbody>
                <tfoot>
                  <tr>
                    <th scope="row">Total</th>
                    <td class="tc-num font-semibold">{{ pesos(b.totalGastos) }}</td>
                    <td class="tc-num">{{ pesos(mensual(b.totalGastos)) }}</td>
                  </tr>
                </tfoot>
              </table>

              <h2 class="mt-6 text-lg">Otros ingresos</h2>
              <p class="text-sm">
                Lo que entra sin cuotas (parqueadero de visitantes, arriendos, rendimientos) reduce
                lo que se reparte entre las unidades.
              </p>
              @if (esAdmin()) {
                <form [formGroup]="ingresos" (ngSubmit)="guardarIngresos()">
                  <div formArrayName="filas" class="flex flex-col">
                    @for (fila of ingresos.controls.filas.controls; track $index; let i = $index) {
                      <div [formGroupName]="i" class="flex flex-wrap gap-2">
                        <mat-form-field class="min-w-0 flex-[2_1_12rem]">
                          <mat-label>Concepto</mat-label>
                          <input matInput formControlName="nombre" maxlength="100" />
                          <mat-error tcErrorCampo></mat-error>
                        </mat-form-field>
                        <mat-form-field class="min-w-0 flex-[1_1_8rem]">
                          <mat-label>Valor del año</mat-label>
                          <span matTextPrefix>$&nbsp;</span>
                          <input tcPesos matInput min="1" formControlName="valor" />
                          <mat-error tcErrorCampo></mat-error>
                        </mat-form-field>
                        <button
                          mat-icon-button
                          type="button"
                          (click)="quitarIngreso(i)"
                          [attr.aria-label]="'Quitar ' + (fila.controls.nombre.value || 'ingreso')"
                        >
                          <mat-icon>delete</mat-icon>
                        </button>
                      </div>
                    }
                  </div>
                  <div class="flex flex-wrap gap-2">
                    <button mat-stroked-button type="button" (click)="agregarIngreso()">
                      <mat-icon>add</mat-icon> Agregar ingreso
                    </button>
                    <button mat-flat-button type="submit" [disabled]="ocupado()">
                      Guardar ingresos
                    </button>
                  </div>
                </form>
              } @else {
                <ul class="m-0 ps-5">
                  @for (i of b.ingresos; track i.nombre) {
                    <li>{{ i.nombre }}: {{ pesos(i.valor) }}</li>
                  } @empty {
                    <li class="tc-vacio">Sin otros ingresos.</li>
                  }
                </ul>
              }
            </section>

            <section aria-labelledby="titulo-cuota">
              <h2 id="titulo-cuota" class="text-lg">Cuota resultante</h2>
              <dl class="tc-tarjeta m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1">
                <dt>Gastos del año</dt>
                <dd class="tc-num m-0">{{ pesos(b.totalGastos) }}</dd>
                <dt>Menos otros ingresos</dt>
                <dd class="tc-num m-0">{{ pesos(b.totalIngresos) }}</dd>
                <dt>A repartir en cuotas</dt>
                <dd class="tc-num m-0">{{ pesos(b.aRepartir) }}</dd>
                <dt class="font-semibold">Cuota ordinaria mensual</dt>
                <dd class="tc-num m-0 font-semibold">{{ pesos(b.cuotaMensual) }}</dd>
                <dt>Fondo de imprevistos ({{ pct(b.porcentajeFondo) }})</dt>
                <dd class="tc-num m-0">{{ pesos(b.fondoMensual) }}</dd>
                @if (v().cuotaVigente !== null) {
                  <dt>Cuota ordinaria que se factura hoy</dt>
                  <dd class="tc-num m-0">{{ pesos(v().cuotaVigente ?? 0) }}</dd>
                }
              </dl>
              @if (v().cuotaVigente !== null && v().cuotaVigente !== b.cuotaMensual) {
                <p class="tc-aviso mt-3 text-sm">
                  La cuota que se factura hoy es distinta. Cuando la asamblea apruebe el
                  presupuesto, usa «Aplicar a la cuota» para enviarla al consejo.
                </p>
              }

              @if (esAdmin()) {
                <h2 class="mt-6 text-lg">Registrar la aprobación de la asamblea</h2>
                @if (!v().borradorDifiere) {
                  <p class="text-sm">El borrador coincide con la última versión aprobada.</p>
                } @else {
                  <form [formGroup]="aprobacion" (ngSubmit)="aprobar()" class="flex flex-col">
                    <mat-form-field>
                      <mat-label>Fecha de la asamblea</mat-label>
                      <input
                        matInput
                        [matDatepicker]="selectorFecha1"
                        formControlName="fechaAsamblea"
                        [max]="hoy"
                      />
                      <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
                      <mat-datepicker #selectorFecha1 />
                      <mat-error tcErrorCampo></mat-error>
                    </mat-form-field>
                    <mat-form-field>
                      <mat-label>Observaciones (opcional)</mat-label>
                      <textarea
                        matInput
                        formControlName="observaciones"
                        rows="2"
                        maxlength="2000"
                      ></textarea>
                      <mat-error tcErrorCampo></mat-error>
                    </mat-form-field>
                    <tc-campo-archivo
                      class="basis-full"
                      etiqueta="Acta de la asamblea (PDF)"
                      accept="application/pdf"
                      [obligatorio]="true"
                      [(archivo)]="acta"
                    />
                    <div class="mt-3">
                      <button
                        mat-flat-button
                        type="submit"
                        [disabled]="!acta() || ocupado() || b.gastos.length === 0"
                      >
                        Registrar aprobación
                      </button>
                    </div>
                  </form>
                }
              }

              @if (v().versiones.length > 0) {
                <h2 class="mt-6 text-lg">Versiones aprobadas</h2>
                <ul class="m-0 flex list-none flex-col gap-2 p-0">
                  @for (x of v().versiones; track x.version) {
                    <li class="tc-tarjeta flex flex-wrap items-center gap-2">
                      <span class="flex-1">
                        Versión {{ x.version }} · asamblea del
                        {{ x.fechaAsamblea | date: 'dd/MM/yyyy' }} ·
                        {{ pesos(x.proyecto.totalGastos) }} de gastos · cuota
                        {{ pesos(x.proyecto.cuotaMensual) }}
                        <br />
                        <span class="text-sm">Registró {{ x.aprobadoPor }}</span>
                      </span>
                      <button mat-button type="button" (click)="descargarActa(x.version)">
                        Acta
                      </button>
                    </li>
                  }
                </ul>
              }
            </section>
          </div>
        </mat-tab>

        <mat-tab label="Cuotas por unidad">
          <section aria-labelledby="titulo-cuotas" class="pt-4">
            <h2 id="titulo-cuotas" class="text-lg">Cuota mensual de cada unidad con el borrador</h2>
            @if (simulacion(); as s) {
              @if (coeficientesDescuadrados(s)) {
                <p class="tc-alerta">
                  Los coeficientes suman {{ exacto(s.sumaCoeficientes) }} y deben sumar 100 %:
                  corrígelos en Unidades antes de facturar.
                </p>
              }
              <tc-barra-tabla [tabla]="tablaCuotas" etiqueta="Buscar unidad" />
              <div
                class="tc-tabla-contenedor mt-2"
                role="region"
                aria-label="Cuotas por unidad"
                tabindex="0"
              >
                <table class="tc-tabla w-full">
                  <thead>
                    <tr>
                      <th scope="col" tcColumna="unidad" [tabla]="tablaCuotas">Unidad</th>
                      <th scope="col" class="tc-num" tcColumna="coeficiente" [tabla]="tablaCuotas">
                        Coeficiente
                      </th>
                      <th scope="col" class="tc-num" tcColumna="ordinaria" [tabla]="tablaCuotas">
                        Ordinaria
                      </th>
                      <th scope="col" class="tc-num" tcColumna="fondo" [tabla]="tablaCuotas">
                        Fondo
                      </th>
                      <th scope="col" class="tc-num" tcColumna="total" [tabla]="tablaCuotas">
                        Total
                      </th>
                      <th scope="col" class="tc-num" tcColumna="vigente" [tabla]="tablaCuotas">
                        Hoy
                      </th>
                      <th scope="col" class="tc-num" tcColumna="diferencia" [tabla]="tablaCuotas">
                        Diferencia
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (c of tablaCuotas.filas(); track c.unidadId) {
                      <tr>
                        <th scope="row" class="font-normal">{{ c.unidad }}</th>
                        <td class="tc-num">{{ coeficiente(c.coeficiente) }}</td>
                        <td class="tc-num">{{ pesos(c.ordinaria) }}</td>
                        <td class="tc-num">{{ pesos(c.fondo) }}</td>
                        <td class="tc-num font-semibold">{{ pesos(c.total) }}</td>
                        <td class="tc-num">{{ pesos(c.vigente) }}</td>
                        <td class="tc-num">{{ diferencia(c) }}</td>
                      </tr>
                    } @empty {
                      @if (s.cuotas.length === 0) {
                        <tr>
                          <td colspan="7" class="tc-vacio">Sin unidades.</td>
                        </tr>
                      }
                    }
                  </tbody>
                </table>
              </div>
            }
          </section>
        </mat-tab>
      }
    </mat-tab-group>
  `,
})
export class Presupuesto {
  protected readonly pct = porcentajeTexto;
  protected readonly coeficiente = coeficienteLegible;
  protected readonly exacto = coeficienteExacto;
  private readonly api = inject(PresupuestoApi);
  private readonly configuracionApi = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly sesion = inject(SesionService);
  private readonly ruta = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly pesos = formatearPesos;
  protected readonly nombreEstado = NOMBRE_ESTADO_RUBRO;
  protected readonly claseEstado = CLASE_ESTADO_RUBRO;
  protected readonly hoy = aFechaLocal(new Date());
  private readonly anioActual = new Date().getFullYear();
  protected readonly anios = Array.from(
    { length: ANIOS_ATRAS + 2 },
    (_, i) => this.anioActual + 1 - i,
  );

  protected readonly anio = signal(this.anioActual);
  /** Pestaña abierta: 0 ejecución, 1 borrador y aprobación, 2 cuotas por unidad. */
  protected readonly pestana = signal(0);
  protected readonly vista = signal<VistaPresupuesto | null>(null);
  protected readonly ejecucion = signal<EjecucionPresupuestal | null>(null);
  protected readonly simulacion = signal<SimulacionCuotas | null>(null);
  protected readonly sinEjecucion = signal('');
  protected readonly acta = signal<File | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly gestion = computed(() => this.sesion.tieneRol(...ROLES_GESTION));
  /** La vista ya cargada (solo se usa dentro de bloques que la exigen). */
  protected readonly v = computed(() => this.vista() as VistaPresupuesto);
  private readonly lineas = computed<LineaEjecucion[]>(() => this.ejecucion()?.lineas ?? []);
  protected readonly tablaEjecucion = new FiltroTabla<LineaEjecucion>(this.lineas, [
    { clave: 'categoria', titulo: 'Categoría', valor: (l) => l.nombre, filtro: 'texto' },
    {
      clave: 'anual',
      titulo: 'Presupuesto anual',
      valor: (l) => l.presupuestoAnual,
      filtro: 'ninguno',
    },
    {
      clave: 'aLaFecha',
      titulo: 'A la fecha',
      valor: (l) => l.presupuestoALaFecha,
      filtro: 'ninguno',
    },
    { clave: 'pagado', titulo: 'Pagado', valor: (l) => l.ejecutado, filtro: 'ninguno' },
    {
      clave: 'comprometido',
      titulo: 'Aprobado sin pagar',
      valor: (l) => l.comprometido,
      filtro: 'ninguno',
    },
    { clave: 'enTramite', titulo: 'En votación', valor: (l) => l.enTramite, filtro: 'ninguno' },
    { clave: 'disponible', titulo: 'Disponible', valor: (l) => l.disponible, filtro: 'ninguno' },
    { clave: 'avance', titulo: 'Avance del año', valor: (l) => l.porcentaje, filtro: 'ninguno' },
    { clave: 'estado', titulo: 'Estado', valor: (l) => NOMBRE_ESTADO_RUBRO[l.estado] },
  ]);
  private readonly cuotas = computed<CuotaUnidad[]>(() => this.simulacion()?.cuotas ?? []);
  protected readonly tablaCuotas = new FiltroTabla<CuotaUnidad>(this.cuotas, [
    { clave: 'unidad', titulo: 'Unidad', valor: (c) => c.unidad, filtro: 'texto' },
    {
      clave: 'coeficiente',
      titulo: 'Coeficiente',
      valor: (c) => Number(c.coeficiente),
      filtro: 'ninguno',
    },
    { clave: 'ordinaria', titulo: 'Ordinaria', valor: (c) => c.ordinaria, filtro: 'ninguno' },
    { clave: 'fondo', titulo: 'Fondo', valor: (c) => c.fondo, filtro: 'ninguno' },
    { clave: 'total', titulo: 'Total', valor: (c) => c.total, filtro: 'ninguno' },
    { clave: 'vigente', titulo: 'Hoy', valor: (c) => c.vigente, filtro: 'ninguno' },
    { clave: 'diferencia', titulo: 'Diferencia', valor: (c) => c.diferencia, filtro: 'ninguno' },
  ]);

  protected readonly ingresos = this.fb.group({
    filas: this.fb.array<ReturnType<Presupuesto['filaIngreso']>>([]),
  });
  protected readonly aprobacion = this.fb.group({
    fechaAsamblea: [this.hoy, Validators.required],
    observaciones: ['', Validators.maxLength(2000)],
  });

  constructor() {
    const pedido = Number(this.ruta.snapshot.queryParamMap.get('anio'));
    if (this.anios.includes(pedido)) this.anio.set(pedido);
    effect(() => {
      if (!this.sesion.conjuntoActivoId()) return;
      const anio = this.anio();
      untracked(() => void this.cargar(anio));
    });
  }

  private filaIngreso(nombre = '', valor: number | null = null) {
    return this.fb.group({
      nombre: [nombre, [Validators.required, Validators.maxLength(100)]],
      valor: [valor, [Validators.required, Validators.min(1)]],
    });
  }

  /** Abre el asistente y, si eligió un paso, lleva a donde se hace. */
  protected async abrirAsistente(vista: VistaPresupuesto): Promise<void> {
    const destino = await abrirAsistentePresupuesto(this.dialogo, vista);
    if (destino === 'EGRESOS') {
      await this.router.navigate(['/admin/configuracion'], { queryParams: { seccion: 'egresos' } });
    } else if (destino === 'EJECUCION') {
      this.pestana.set(0);
    } else if (destino === 'BORRADOR' && vista.borrador) {
      this.pestana.set(1);
    } else if (destino === 'CUOTAS' && vista.borrador) {
      this.pestana.set(2);
    }
  }

  /**
   * La administración lleva a la facturación la cuota del presupuesto aprobado del año en curso
   * cuando es distinta de la que se factura hoy.
   */
  protected puedeAplicar(vista: VistaPresupuesto, aprobado: VersionPresupuesto): boolean {
    return (
      this.esAdmin() &&
      vista.anio === this.anioActual &&
      vista.versiones[0]?.version === aprobado.version &&
      vista.cuotaVigente !== aprobado.proyecto.cuotaMensual
    );
  }

  /** Crea la solicitud de cambio de la cuota (en operación la aprueba el consejo). */
  protected async aplicarCuota(aprobado: VersionPresupuesto): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const configuracion = await this.configuracionApi.configuracion();
      const plan = planAplicarCuota(
        configuracion,
        aprobado.proyecto.cuotaMensual,
        aprobado.proyecto.porcentajeFondo,
      );
      if ('error' in plan) {
        this.avisos.open(plan.error, 'Cerrar', AVISO_ERROR);
        return;
      }
      const enOperacion = configuracion.etapa === 'EN_OPERACION';
      const cuota = this.pesos(aprobado.proyecto.cuotaMensual);
      const motivo = await pedirTexto(this.dialogo, {
        titulo: 'Aplicar la cuota del presupuesto',
        descripcion:
          (plan.crea
            ? `Se crea el concepto «${plan.concepto}» por coeficiente con ${cuota} al mes`
            : `«${plan.concepto}» pasa a ${cuota} al mes, repartidos por coeficiente`) +
          (plan.cambios.length > 1 ? ', y se ajusta el porcentaje del fondo de imprevistos' : '') +
          (enOperacion
            ? '. El consejo debe aprobar el cambio; rige desde la siguiente facturación.'
            : '. Rige desde la siguiente facturación.'),
        etiqueta: 'Motivo del cambio',
        inicial:
          `Presupuesto ${this.anio()} aprobado por la asamblea del ` +
          `${aprobado.fechaAsamblea.split('-').reverse().join('/')}` +
          (aprobado.version > 1 ? ` (versión ${aprobado.version})` : '') +
          '.',
        accion: enOperacion ? 'Enviar al consejo' : 'Aplicar',
      });
      if (motivo === null) return;
      await this.configuracionApi.proponer(motivo, plan.cambios);
      this.avisos.open(
        enOperacion
          ? 'Solicitud enviada al consejo. La cuota cambia cuando la aprueben.'
          : 'Cuota actualizada.',
        'Cerrar',
        { duration: 6000 },
      );
      await this.cargar(this.anio());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  private async cargar(anio: number): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    this.sinEjecucion.set('');
    this.ejecucion.set(null);
    this.simulacion.set(null);
    try {
      const vista = await this.api.consultar(anio);
      this.mostrar(vista);
      const [ejecucion, simulacion] = await Promise.all([
        this.api.ejecucion(anio).catch((error: unknown) => {
          if (error instanceof ErrorApi && error.estado === 404) {
            this.sinEjecucion.set(mensajeDeError(error));
            return null;
          }
          throw error;
        }),
        vista.borrador ? this.api.cuotas(anio) : Promise.resolve(null),
      ]);
      this.ejecucion.set(ejecucion);
      this.simulacion.set(simulacion);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private mostrar(vista: VistaPresupuesto): void {
    this.vista.set(vista);
    const filas = this.ingresos.controls.filas;
    filas.clear();
    for (const i of vista.borrador?.ingresos ?? []) filas.push(this.filaIngreso(i.nombre, i.valor));
  }

  protected cambiarAnio(anio: number): void {
    this.anio.set(anio);
    void this.router.navigate([], { queryParams: { anio }, replaceUrl: true });
  }

  protected coeficientesDescuadrados(s: SimulacionCuotas): boolean {
    return Number(s.sumaCoeficientes) !== 100;
  }

  protected nombreMes(mes: number): string {
    return MESES[mes - 1] ?? '';
  }

  protected mensual(valor: number): number {
    return Math.round(valor / 12);
  }

  protected ancho(parte: number, total: number): number {
    if (total <= 0) return parte > 0 ? 100 : 0;
    return Math.min(100, Math.max(0, (parte / total) * 100));
  }

  protected diferencia(c: CuotaUnidad): string {
    if (c.diferencia === 0) return '—';
    return `${c.diferencia > 0 ? '+' : '−'}${this.pesos(Math.abs(c.diferencia))}`;
  }

  protected agregarIngreso(): void {
    this.ingresos.controls.filas.push(this.filaIngreso());
  }

  protected quitarIngreso(indice: number): void {
    this.ingresos.controls.filas.removeAt(indice);
  }

  protected async guardarIngresos(): Promise<void> {
    if (this.ingresos.invalid) {
      this.ingresos.markAllAsTouched();
      return;
    }
    const ingresos = this.ingresos.controls.filas.getRawValue().map((f) => ({
      nombre: f.nombre.trim(),
      valor: Number(f.valor),
    }));
    await this.ejecutar(async () => {
      this.mostrar(await this.api.guardarIngresos(this.anio(), ingresos));
      this.simulacion.set(await this.api.cuotas(this.anio()));
      this.avisos.open('Otros ingresos guardados.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async aprobar(): Promise<void> {
    const acta = this.acta();
    if (!acta || this.aprobacion.invalid) {
      this.aprobacion.markAllAsTouched();
      return;
    }
    const { fechaAsamblea, observaciones } = this.aprobacion.getRawValue();
    await this.ejecutar(async () => {
      await this.api.aprobar(this.anio(), { fechaAsamblea, observaciones, acta });
      this.acta.set(null);
      this.avisos.open(
        'Aprobación registrada. El consejo y el revisor fiscal fueron avisados.',
        'Cerrar',
        {
          duration: 5000,
        },
      );
      await this.cargar(this.anio());
    });
  }

  protected async descargarActa(version: number): Promise<void> {
    await this.ejecutar(() =>
      abrirDescarga(async () => (await this.api.acta(this.anio(), version)).url),
    );
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
