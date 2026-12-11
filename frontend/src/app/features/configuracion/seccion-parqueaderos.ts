import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type {
  CambioPropuesto,
  CategoriaParqueadero,
  Configuracion,
  MetodoCobroParqueadero,
  ModalidadParqueadero,
  Solicitud,
  TipoVehiculo,
  Unidad,
} from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { guardarArchivo } from '../../shared/descargas';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import {
  type AnalisisCsvCeldas,
  analizarFilasCeldas,
  CATEGORIAS,
  CATEGORIAS_POR_MODALIDAD,
  type ContextoCeldas,
  type DatosCelda,
  NOMBRE_CATEGORIA_CELDA,
  normalizarCodigo,
  TIPOS_VEHICULO,
  type UnidadParqueadero,
  validarCelda,
} from './celdas-csv';
import { VALIDACION } from '../../shared/validacion';
import { MatTooltipModule } from '@angular/material/tooltip';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { CampoPesos } from '../../shared/campo-pesos';

const PREFIJO = 'parqueaderos.';
const TARIFA = 'parqueaderos.tarifa.';
const CELDA = 'parqueaderos.celda.';
const CELDA_NUEVA = 'parqueaderos.celda.nueva.';

type ModoInicioCobro = 'DESDE_FIN_TIEMPO_GRATIS' | 'DESDE_INGRESO';
type UnidadCobro = 'HORA_O_FRACCION' | 'FRACCION_MINUTOS' | 'MINUTO';
type Regla =
  | 'modalidad'
  | 'horas_max_visitante'
  | 'permite_prestamo'
  | 'minutos_vigencia_aviso_llegada'
  | 'cobro_activo'
  | 'modo_inicio_cobro'
  | 'unidad_cobro'
  | 'minutos_fraccion'
  | 'metodos_permitidos'
  | 'valor_dia_externo'
  | 'max_dias_externo'
  | 'cupo_sorteo_carro'
  | 'cupo_sorteo_moto'
  | 'cupo_sorteo_bicicleta'
  | 'excluir_morosos_sorteo';

const REGLAS: readonly Regla[] = [
  'modalidad',
  'horas_max_visitante',
  'permite_prestamo',
  'minutos_vigencia_aviso_llegada',
  'cobro_activo',
  'modo_inicio_cobro',
  'unidad_cobro',
  'minutos_fraccion',
  'metodos_permitidos',
  'valor_dia_externo',
  'max_dias_externo',
  'cupo_sorteo_carro',
  'cupo_sorteo_moto',
  'cupo_sorteo_bicicleta',
  'excluir_morosos_sorteo',
];

const MODALIDADES: readonly { valor: ModalidadParqueadero; texto: string }[] = [
  { valor: 'SIN_PARQUEADERO', texto: 'Sin parqueaderos' },
  { valor: 'PRIVADO', texto: 'Privados (cada celda es de una unidad)' },
  { valor: 'COMUNAL', texto: 'Comunales (se asignan o se sortean)' },
  { valor: 'MIXTO', texto: 'Mixtos (privados y comunales)' },
];
const MODOS_INICIO: readonly { valor: ModoInicioCobro; texto: string }[] = [
  { valor: 'DESDE_FIN_TIEMPO_GRATIS', texto: 'Al terminar el tiempo gratis' },
  { valor: 'DESDE_INGRESO', texto: 'Desde el ingreso, si supera el tiempo gratis' },
];
const UNIDADES_COBRO: readonly { valor: UnidadCobro; texto: string }[] = [
  { valor: 'HORA_O_FRACCION', texto: 'Hora o fracción' },
  { valor: 'FRACCION_MINUTOS', texto: 'Fracciones de minutos' },
  { valor: 'MINUTO', texto: 'Por minuto' },
];
const METODOS: readonly { valor: MetodoCobroParqueadero; texto: string }[] = [
  { valor: 'EFECTIVO', texto: 'Efectivo' },
  { valor: 'WOMPI', texto: 'Wompi' },
  { valor: 'LLAVE_BRE_B', texto: 'Llave Bre-B' },
  { valor: 'CARGO_A_UNIDAD', texto: 'Cargo a la unidad' },
];

interface ValorTarifa {
  activa: boolean;
  minutosGratis: number;
  valorHora: number;
  topeDiario: number | null;
}

interface ValorCelda extends DatosCelda {
  readonly activo: boolean;
}

interface CeldaVigente {
  readonly id: string;
  readonly parametro: string;
  readonly valor: ValorCelda;
  readonly pendiente: boolean;
}

interface FilaCelda {
  readonly clave: string;
  readonly id: string | null;
  readonly indiceNueva: number | null;
  readonly valor: ValorCelda;
  readonly pendiente: boolean;
  readonly modificada: boolean;
}

interface Borrador {
  readonly editadas: Readonly<Record<string, ValorCelda>>;
  readonly nuevas: readonly DatosCelda[];
}

const BORRADOR_VACIO: Borrador = { editadas: {}, nuevas: [] };

function numero(valor: unknown): number | null {
  return typeof valor === 'number' && Number.isFinite(valor) ? valor : null;
}

function aCelda(valor: unknown): ValorCelda | null {
  if (typeof valor !== 'object' || valor === null) return null;
  const v = valor as Record<string, unknown>;
  return {
    codigo: String(v['codigo'] ?? ''),
    zona: String(v['zona'] ?? ''),
    tipoVehiculo: v['tipoVehiculo'] as TipoVehiculo,
    categoria: v['categoria'] as CategoriaParqueadero,
    unidadPrivadaId: typeof v['unidadPrivadaId'] === 'string' ? v['unidadPrivadaId'] : null,
    reservableExternos: v['reservableExternos'] === true,
    activo: v['activo'] !== false,
  };
}

function aTarifa(valor: unknown): ValorTarifa | null {
  if (typeof valor !== 'object' || valor === null) return null;
  const v = valor as Record<string, unknown>;
  return {
    activa: v['activa'] === true,
    minutosGratis: numero(v['minutosGratis']) ?? 0,
    valorHora: numero(v['valorHora']) ?? 0,
    topeDiario: numero(v['topeDiario']),
  };
}

function etiquetaUnidad(u: Unidad): string {
  return `${u.torreBloque} ${u.numero}`.trim();
}

const igual = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

/**
 * Parqueaderos: modalidad, reglas, cobro a visitantes, tarifas y celdas. Todos los
 * cambios (incluida la importación de celdas por CSV) van en una sola propuesta.
 */
@Component({
  selector: 'tc-seccion-parqueaderos',
  styleUrl: './carga-plantilla.css',
  imports: [
    CampoPesos,
    CampoArchivo,
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    MatTooltipModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      @if (enOperacion()) {
        <p class="tc-aviso m-0">
          El conjunto está en operación: cada cambio de esta sección, incluidas las celdas y las
          tarifas, se envía al consejo y se aplica solo cuando todos los consejeros lo aprueban.
        </p>
      }

      <form
        [formGroup]="reglas"
        class="flex max-w-xl flex-col gap-1"
        aria-labelledby="reglas-titulo"
      >
        <h2 id="reglas-titulo" class="text-lg">Modalidad y reglas</h2>
        <mat-form-field>
          <mat-label>{{ etiqueta('modalidad') }}</mat-label>
          <mat-select formControlName="modalidad">
            @for (m of modalidades; track m.valor) {
              <mat-option [value]="m.valor">{{ m.texto }}</mat-option>
            }
          </mat-select>
          <mat-hint>Define qué categorías de celda admite el conjunto.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="mt-2">
          <mat-label>{{ etiqueta('horas_max_visitante') }}</mat-label>
          <input matInput type="number" min="1" max="72" formControlName="horas_max_visitante" />
          <mat-hint>Entre 1 y 72 horas. Al superarlas, portería recibe una alerta.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="mt-2">
          <mat-label>{{ etiqueta('minutos_vigencia_aviso_llegada') }}</mat-label>
          <input
            matInput
            type="number"
            min="5"
            max="180"
            formControlName="minutos_vigencia_aviso_llegada"
          />
          <mat-hint>Entre 5 y 180 minutos.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-checkbox class="mt-2" formControlName="permite_prestamo">{{
          etiqueta('permite_prestamo')
        }}</mat-checkbox>

        <h2 class="mt-4 text-lg">Sorteo de parqueaderos</h2>
        <p class="m-0 text-sm">
          Cuántos vehículos de cada tipo inscribe cada unidad al sorteo. Con 0, ese tipo no
          participa. Los fijan la administración y el consejo.
        </p>
        <div class="tc-cupos-sorteo mt-2">
          <mat-form-field>
            <mat-label>{{ etiqueta('cupo_sorteo_carro') }}</mat-label>
            <input matInput type="number" min="0" max="10" formControlName="cupo_sorteo_carro" />
            <mat-hint>Entre 0 y 10.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>{{ etiqueta('cupo_sorteo_moto') }}</mat-label>
            <input matInput type="number" min="0" max="10" formControlName="cupo_sorteo_moto" />
            <mat-hint>Entre 0 y 10.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>{{ etiqueta('cupo_sorteo_bicicleta') }}</mat-label>
            <input
              matInput
              type="number"
              min="0"
              max="10"
              formControlName="cupo_sorteo_bicicleta"
            />
            <mat-hint>Entre 0 y 10.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <mat-checkbox class="mt-2" formControlName="excluir_morosos_sorteo">{{
          etiqueta('excluir_morosos_sorteo')
        }}</mat-checkbox>
        <p class="m-0 text-sm">
          Regla automática: si está activa, el sorteo deja fuera a las unidades con cuotas vencidas
          sin pagar. No hay excepciones manuales.
        </p>

        <h2 class="mt-4 text-lg">Reserva de celdas por externos</h2>
        <p class="m-0 text-sm">
          Las celdas de visitantes marcadas «Se ofrece a externos» aparecen en la página pública:
          quien no vive aquí las pide por días, la administración aprueba y la persona paga en
          línea.
        </p>
        <mat-form-field class="mt-2">
          <mat-label>{{ etiqueta('valor_dia_externo') }}</mat-label>
          <span matTextPrefix>$&nbsp;</span>
          <input tcPesos matInput min="0" formControlName="valor_dia_externo" />
          <mat-hint>En pesos; 0 si no se cobra.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="mt-2">
          <mat-label>{{ etiqueta('max_dias_externo') }}</mat-label>
          <input matInput type="number" min="1" max="30" formControlName="max_dias_externo" />
          <mat-hint>Entre 1 y 30 días seguidos.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>

        <h2 class="mt-4 text-lg">Cobro a visitantes</h2>
        <mat-checkbox formControlName="cobro_activo">{{ etiqueta('cobro_activo') }}</mat-checkbox>
        <p class="m-0 text-sm">
          Para activarlo se necesita al menos una tarifa activa y un método de pago.
        </p>
        <mat-form-field class="mt-2">
          <mat-label>{{ etiqueta('modo_inicio_cobro') }}</mat-label>
          <mat-select formControlName="modo_inicio_cobro">
            @for (m of modosInicio; track m.valor) {
              <mat-option [value]="m.valor">{{ m.texto }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>{{ etiqueta('unidad_cobro') }}</mat-label>
          <mat-select formControlName="unidad_cobro">
            @for (u of unidadesCobro; track u.valor) {
              <mat-option [value]="u.valor">{{ u.texto }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (unidadCobro() === 'FRACCION_MINUTOS') {
          <mat-form-field>
            <mat-label>{{ etiqueta('minutos_fraccion') }}</mat-label>
            <input
              matInput
              type="number"
              min="1"
              max="60"
              formControlName="minutos_fraccion"
              required
            />
            <mat-hint>Entre 1 y 60 minutos.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        <p id="metodos-titulo" class="mb-1 mt-3 text-sm">{{ etiqueta('metodos_permitidos') }}</p>
        <mat-button-toggle-group
          multiple
          formControlName="metodos_permitidos"
          aria-labelledby="metodos-titulo"
          class="flex-wrap"
        >
          @for (m of metodos; track m.valor) {
            <mat-button-toggle [value]="m.valor">{{ m.texto }}</mat-button-toggle>
          }
        </mat-button-toggle-group>
      </form>

      <section aria-labelledby="tarifas-titulo" class="mt-4">
        <h2 id="tarifas-titulo" class="text-lg">Tarifas de visitantes</h2>
        <form [formGroup]="tarifas" class="grid grid-cols-1 gap-3 md:grid-cols-3">
          @for (t of tiposVehiculo; track t) {
            <fieldset
              [formGroupName]="t"
              class="flex flex-col gap-1 rounded-lg border border-solid p-3"
            >
              <legend class="px-1 font-medium">{{ nombresVehiculo[t] }}</legend>
              @if (tarifaPendiente(t)) {
                <p class="m-0 text-sm">En aprobación del consejo.</p>
              }
              @if (!tarifaVigente(t) && !tarifas.controls[t].controls.definida.value) {
                <p class="m-0 text-sm">Sin tarifa.</p>
                <mat-checkbox formControlName="definida">Definir tarifa</mat-checkbox>
              } @else {
                <mat-checkbox formControlName="activa">Tarifa activa</mat-checkbox>
                <mat-form-field subscriptSizing="dynamic">
                  <mat-label>Minutos gratis</mat-label>
                  <input
                    matInput
                    type="number"
                    min="0"
                    max="1440"
                    formControlName="minutosGratis"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field subscriptSizing="dynamic">
                  <mat-label>Valor por hora (COP)</mat-label>
                  <span matTextPrefix>$&nbsp;</span>
                  <input tcPesos matInput min="0" formControlName="valorHora" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field subscriptSizing="dynamic">
                  <mat-label>Tope diario (COP, opcional)</mat-label>
                  <span matTextPrefix>$&nbsp;</span>
                  <input tcPesos matInput min="1" formControlName="topeDiario" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
            </fieldset>
          }
        </form>
      </section>

      <section aria-labelledby="celdas-titulo" class="mt-4">
        <h2 id="celdas-titulo" class="text-lg">Celdas</h2>
        @if (cargando()) {
          <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
        }
        @if (errorUnidades()) {
          <p class="tc-error" role="alert">{{ errorUnidades() }}</p>
        }
        @if (filas().length === 0) {
          <p class="text-sm">Aún no hay celdas registradas.</p>
        } @else {
          <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por código, zona o unidad" />
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <caption class="sr-only">
                Celdas del conjunto
              </caption>
              <thead>
                <tr>
                  <th scope="col" tcColumna="codigo" [tabla]="tabla">Código</th>
                  <th scope="col" tcColumna="zona" [tabla]="tabla">Zona</th>
                  <th scope="col" tcColumna="vehiculo" [tabla]="tabla">Vehículo</th>
                  <th scope="col" tcColumna="categoria" [tabla]="tabla">Categoría</th>
                  <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad privada</th>
                  <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                  @if (!bloqueado()) {
                    <th scope="col"><span class="sr-only">Acciones</span></th>
                  }
                </tr>
              </thead>
              <tbody>
                @for (f of tabla.filas(); track f.clave) {
                  <tr [class.tc-inactivo]="!f.valor.activo">
                    <td>{{ f.valor.codigo }}</td>
                    <td>{{ f.valor.zona }}</td>
                    <td>{{ nombresVehiculo[f.valor.tipoVehiculo] }}</td>
                    <td>
                      {{ nombresCategoria[f.valor.categoria] }}
                      @if (f.valor.reservableExternos) {
                        <span class="tc-pastilla">Externos</span>
                      }
                    </td>
                    <td>{{ etiquetaDe(f.valor.unidadPrivadaId) }}</td>
                    <td>
                      <span class="tc-pastilla" [class.tc-ok]="!f.pendiente && f.modificada">{{
                        estadoDe(f)
                      }}</span>
                    </td>
                    @if (!bloqueado()) {
                      <td class="whitespace-nowrap">
                        @if (f.id !== null) {
                          <button
                            mat-icon-button
                            type="button"
                            [disabled]="f.pendiente"
                            (click)="editar(f)"
                            [attr.aria-label]="'Editar celda ' + f.valor.codigo"
                            [matTooltip]="'Editar celda ' + f.valor.codigo"
                          >
                            <mat-icon>edit</mat-icon>
                          </button>
                          <button
                            mat-icon-button
                            type="button"
                            [disabled]="f.pendiente"
                            (click)="cambiarActivo(f)"
                            [attr.aria-label]="
                              (f.valor.activo ? 'Retirar celda ' : 'Reactivar celda ') +
                              f.valor.codigo
                            "
                            [matTooltip]="
                              (f.valor.activo ? 'Retirar celda ' : 'Reactivar celda ') +
                              f.valor.codigo
                            "
                          >
                            <mat-icon>{{
                              f.valor.activo ? 'remove_circle_outline' : 'restore'
                            }}</mat-icon>
                          </button>
                          @if (f.modificada) {
                            <button
                              mat-icon-button
                              type="button"
                              (click)="deshacer(f)"
                              [attr.aria-label]="'Deshacer cambios de la celda ' + f.valor.codigo"
                              [matTooltip]="'Deshacer cambios de la celda ' + f.valor.codigo"
                            >
                              <mat-icon>undo</mat-icon>
                            </button>
                          }
                        } @else {
                          <button
                            mat-icon-button
                            type="button"
                            (click)="quitarNueva(f)"
                            [attr.aria-label]="'Quitar del borrador la celda ' + f.valor.codigo"
                            [matTooltip]="'Quitar del borrador la celda ' + f.valor.codigo"
                          >
                            <mat-icon>close</mat-icon>
                          </button>
                        }
                      </td>
                    }
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }

        @if (!bloqueado()) {
          <form
            [formGroup]="editor"
            (ngSubmit)="guardarCelda()"
            class="mt-4 flex flex-col gap-1"
            [attr.aria-label]="editando() ? 'Editar celda' : 'Agregar celda'"
          >
            <h3 class="m-0 text-base">
              {{ editando() ? 'Editar celda ' + editor.controls.codigo.value : 'Agregar celda' }}
            </h3>
            <div class="flex flex-wrap items-start gap-2">
              <mat-form-field class="w-full sm:w-32">
                <mat-label>Código</mat-label>
                <input
                  matInput
                  formControlName="codigo"
                  maxlength="20"
                  autocapitalize="characters"
                />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-full sm:w-44">
                <mat-label>Zona</mat-label>
                <input matInput formControlName="zona" maxlength="60" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-full sm:w-36">
                <mat-label>Vehículo</mat-label>
                <mat-select formControlName="tipoVehiculo">
                  @for (t of tiposVehiculo; track t) {
                    <mat-option [value]="t">{{ nombresVehiculo[t] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-full sm:w-48">
                <mat-label>Categoría</mat-label>
                <mat-select formControlName="categoria">
                  @for (c of categorias; track c) {
                    <mat-option [value]="c" [disabled]="!categoriasPermitidas().includes(c)">
                      {{ nombresCategoria[c] }}
                    </mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-full sm:w-48">
                <mat-label>Unidad privada</mat-label>
                <mat-select formControlName="unidadPrivadaId">
                  <mat-option [value]="null">Ninguna</mat-option>
                  @for (u of unidadesParqueadero(); track u.id) {
                    <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
                  }
                </mat-select>
                <mat-hint>Solo celdas privadas; unidades tipo parqueadero.</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            @if (editor.controls.categoria.value === 'VISITANTE') {
              <mat-checkbox formControlName="reservableExternos">
                Se ofrece a externos por días en la página pública
              </mat-checkbox>
            }
            @for (e of erroresEditor(); track e) {
              <p class="tc-error m-0" role="alert">{{ e }}</p>
            }
            <div class="flex flex-wrap gap-2">
              <button mat-stroked-button type="submit">
                {{ editando() ? 'Guardar en el borrador' : 'Agregar al borrador' }}
              </button>
              @if (editando()) {
                <button mat-button type="button" (click)="cancelarEdicion()">Cancelar</button>
              }
            </div>
          </form>

          <h3 class="mt-6 text-base">Cargar celdas desde Excel</h3>
          <ol class="tc-carga-pasos">
            <li>
              <span class="tc-carga-numero" aria-hidden="true">1</span>
              <div>
                <p class="tc-carga-titulo">Descarga la plantilla de Excel</p>
                <p class="tc-carga-detalle">
                  Trae listas con los tipos de vehículo, las categorías que admite la modalidad
                  elegida y las unidades tipo parqueadero del conjunto.
                </p>
                <button
                  mat-stroked-button
                  type="button"
                  [disabled]="descargandoPlantilla() || modalidad() === 'SIN_PARQUEADERO'"
                  (click)="descargarPlantilla()"
                >
                  <mat-icon aria-hidden="true">download</mat-icon>
                  Descargar plantilla
                </button>
                @if (modalidad() === 'SIN_PARQUEADERO') {
                  <p class="tc-carga-detalle mt-2 mb-0">
                    Elige primero la modalidad de parqueaderos.
                  </p>
                }
              </div>
            </li>
            <li>
              <span class="tc-carga-numero" aria-hidden="true">2</span>
              <div>
                <p class="tc-carga-titulo">Llénala en Excel</p>
                <p class="tc-carga-detalle">
                  Una fila por celda: código, zona, tipo de vehículo y categoría; la unidad privada
                  es opcional y solo para celdas privadas.
                </p>
              </div>
            </li>
            <li>
              <span class="tc-carga-numero" aria-hidden="true">3</span>
              <div class="min-w-0 flex-1">
                <p class="tc-carga-titulo">Súbela y revisa la vista previa</p>
                <tc-campo-archivo
                  etiqueta="Plantilla de celdas"
                  accept=".xlsx,.csv"
                  ayuda="Las celdas válidas se agregan al borrador y se envían en una sola solicitud."
                  [(archivo)]="archivoCeldas"
                  (archivoChange)="elegirHoja($event)"
                />
                @if (leyendoHoja()) {
                  <mat-progress-bar
                    class="mt-2"
                    aria-label="Leyendo el archivo"
                    mode="indeterminate"
                  />
                }
              </div>
            </li>
          </ol>
          @if (analisis(); as a) {
            @for (e of a.erroresGenerales; track e) {
              <p class="tc-error" role="alert">{{ e }}</p>
            }
            @if (a.filas.length > 0) {
              <p class="text-sm" role="status">
                {{ a.filas.length }} filas;
                {{
                  a.valido
                    ? 'todas son válidas.'
                    : filasConError(a) + ' con errores. Corrige el archivo y vuelve a cargarlo.'
                }}
              </p>
              <div class="tc-tabla-contenedor max-h-96" tabindex="0">
                <table class="tc-tabla w-full">
                  <caption class="sr-only">
                    Vista previa de las celdas del archivo
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Línea</th>
                      <th scope="col">Código</th>
                      <th scope="col">Zona</th>
                      <th scope="col">Vehículo</th>
                      <th scope="col">Categoría</th>
                      <th scope="col">Unidad privada</th>
                      <th scope="col">Resultado</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (f of a.filas; track f.linea) {
                      <tr>
                        <td>{{ f.linea }}</td>
                        <td>{{ f.codigo }}</td>
                        <td>{{ f.zona }}</td>
                        <td>{{ f.tipoVehiculo }}</td>
                        <td>{{ f.categoria }}</td>
                        <td>{{ f.unidadPrivada || '—' }}</td>
                        <td [class.tc-error]="f.errores.length > 0">
                          @if (f.errores.length === 0) {
                            Válida
                          } @else {
                            @for (e of f.errores; track e) {
                              {{ e }}<br />
                            }
                          }
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
              <div class="mt-2 flex flex-wrap gap-2">
                <button
                  mat-stroked-button
                  type="button"
                  [disabled]="!a.valido"
                  (click)="agregarCsv(a)"
                >
                  Agregar {{ a.filas.length }} celdas al borrador
                </button>
                <button mat-button type="button" (click)="analisis.set(null)">
                  Descartar archivo
                </button>
              </div>
            }
          }
        }
      </section>

      @if (pendientes().size > 0) {
        <p class="m-0 text-sm">
          Hay solicitudes pendientes para algunos de estos datos; no se pueden editar todavía.
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div class="mt-2 flex flex-wrap gap-2">
          <button
            mat-flat-button
            type="button"
            [disabled]="bloqueado() || ocupado()"
            (click)="proponer()"
          >
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
          @if (hayBorradorCeldas()) {
            <button mat-button type="button" (click)="descartarBorrador()">
              Descartar borrador de celdas
            </button>
          }
        </div>
      }
    </div>
  `,
  styles: `
    .tc-cupos-sorteo {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
      gap: 0 0.75rem;
    }
  `,
})
export class SeccionParqueaderos {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly modalidades = MODALIDADES;
  protected readonly modosInicio = MODOS_INICIO;
  protected readonly unidadesCobro = UNIDADES_COBRO;
  protected readonly metodos = METODOS;
  protected readonly tiposVehiculo = TIPOS_VEHICULO;
  protected readonly categorias = CATEGORIAS;
  protected readonly nombresVehiculo = NOMBRE_TIPO_VEHICULO;
  protected readonly nombresCategoria = NOMBRE_CATEGORIA_CELDA;

  protected readonly reglas = this.fb.group({
    modalidad: this.fb.control<ModalidadParqueadero>('SIN_PARQUEADERO'),
    horas_max_visitante: [4, [Validators.required, Validators.min(1), Validators.max(72)]],
    permite_prestamo: [false],
    minutos_vigencia_aviso_llegada: [
      30,
      [Validators.required, Validators.min(5), Validators.max(180)],
    ],
    cobro_activo: [false],
    modo_inicio_cobro: this.fb.control<ModoInicioCobro>('DESDE_FIN_TIEMPO_GRATIS'),
    unidad_cobro: this.fb.control<UnidadCobro>('HORA_O_FRACCION'),
    minutos_fraccion: this.fb.control<number | null>(null, [Validators.min(1), Validators.max(60)]),
    metodos_permitidos: this.fb.control<MetodoCobroParqueadero[]>([]),
    valor_dia_externo: [0, [Validators.required, Validators.min(0)]],
    max_dias_externo: [3, [Validators.required, Validators.min(1), Validators.max(30)]],
    cupo_sorteo_carro: [1, [Validators.required, Validators.min(0), Validators.max(10)]],
    cupo_sorteo_moto: [1, [Validators.required, Validators.min(0), Validators.max(10)]],
    cupo_sorteo_bicicleta: [1, [Validators.required, Validators.min(0), Validators.max(10)]],
    excluir_morosos_sorteo: [false],
  });
  protected readonly tarifas = this.fb.group({
    CARRO: this.grupoTarifa(),
    MOTO: this.grupoTarifa(),
    BICICLETA: this.grupoTarifa(),
  });
  protected readonly editor = this.fb.group({
    codigo: [''],
    zona: [''],
    tipoVehiculo: this.fb.control<TipoVehiculo>('CARRO'),
    categoria: this.fb.control<CategoriaParqueadero>('VISITANTE'),
    unidadPrivadaId: this.fb.control<string | null>(null),
    reservableExternos: [false],
  });

  protected readonly modalidad = toSignal(this.reglas.controls.modalidad.valueChanges, {
    initialValue: this.reglas.controls.modalidad.value,
  });
  protected readonly unidadCobro = toSignal(this.reglas.controls.unidad_cobro.valueChanges, {
    initialValue: this.reglas.controls.unidad_cobro.value,
  });

  protected readonly unidades = signal<Unidad[]>([]);
  protected readonly borrador = signal<Borrador>(BORRADOR_VACIO);
  protected readonly editando = signal<string | null>(null);
  protected readonly erroresEditor = signal<string[]>([]);
  protected readonly analisis = signal<AnalisisCsvCeldas | null>(null);
  protected readonly archivoCeldas = signal<File | null>(null);
  protected readonly leyendoHoja = signal(false);
  protected readonly descargandoPlantilla = signal(false);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly errorUnidades = signal('');

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  protected readonly bloqueado = computed(
    () => this.soloLectura() || this.configuracion().solicitudOperacion !== null,
  );
  private readonly parametros = computed(
    () =>
      this.configuracion().secciones.find((s) => s.seccion === 'PARQUEADEROS')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () =>
      new Set(
        this.parametros()
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );
  private readonly celdasVigentes = computed<CeldaVigente[]>(() =>
    this.parametros()
      .filter((p) => p.parametro.startsWith(CELDA) && !p.parametro.startsWith(CELDA_NUEVA))
      .flatMap((p) => {
        const valor = aCelda(p.valor);
        return valor
          ? [
              {
                id: p.parametro.slice(CELDA.length),
                parametro: p.parametro,
                valor,
                pendiente: p.pendiente,
              },
            ]
          : [];
      })
      .sort((a, b) => a.valor.codigo.localeCompare(b.valor.codigo, 'es', { numeric: true })),
  );
  protected readonly filas = computed<FilaCelda[]>(() => {
    const { editadas, nuevas } = this.borrador();
    return [
      ...this.celdasVigentes().map((c) => ({
        clave: c.id,
        id: c.id,
        indiceNueva: null,
        valor: editadas[c.id] ?? c.valor,
        pendiente: c.pendiente,
        modificada: c.id in editadas,
      })),
      ...nuevas.map((n, i) => ({
        clave: `nueva:${n.codigo}`,
        id: null,
        indiceNueva: i,
        valor: { ...n, activo: true },
        pendiente: false,
        modificada: true,
      })),
    ];
  });
  protected readonly tabla = new FiltroTabla<FilaCelda>(
    this.filas,
    [
      { clave: 'codigo', titulo: 'Código', valor: (f) => f.valor.codigo, filtro: 'texto' },
      { clave: 'zona', titulo: 'Zona', valor: (f) => f.valor.zona },
      {
        clave: 'vehiculo',
        titulo: 'Vehículo',
        valor: (f) => this.nombresVehiculo[f.valor.tipoVehiculo],
      },
      {
        clave: 'categoria',
        titulo: 'Categoría',
        valor: (f) => this.nombresCategoria[f.valor.categoria],
      },
      {
        clave: 'unidad',
        titulo: 'Unidad privada',
        valor: (f) => this.etiquetaDe(f.valor.unidadPrivadaId),
        filtro: 'texto',
      },
      { clave: 'estado', titulo: 'Estado', valor: (f) => this.estadoDe(f) },
    ],
    (f) => (f.valor.reservableExternos ? 'Externos' : ''),
  );
  protected readonly hayBorradorCeldas = computed(
    () => Object.keys(this.borrador().editadas).length > 0 || this.borrador().nuevas.length > 0,
  );
  protected readonly unidadesParqueadero = computed<UnidadParqueadero[]>(() =>
    this.unidades()
      .filter((u) => u.tipo === 'PARQUEADERO' && u.activa)
      .map((u) => ({ id: u.id, etiqueta: etiquetaUnidad(u) })),
  );
  private readonly etiquetas = computed(
    () => new Map(this.unidades().map((u) => [u.id, etiquetaUnidad(u)])),
  );
  protected readonly categoriasPermitidas = computed(
    () => CATEGORIAS_POR_MODALIDAD[this.modalidad()],
  );

  constructor() {
    effect(() => {
      const bloqueado = this.bloqueado();
      const pendientes = this.pendientes();
      const valores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
      for (const regla of REGLAS) {
        const parametro = `${PREFIJO}${regla}`;
        const control = this.reglas.controls[regla];
        if (valores.has(parametro))
          control.setValue(this.reglaAFormulario(regla, valores.get(parametro)) as never);
        if (bloqueado || pendientes.has(parametro)) control.disable();
        else control.enable();
      }
      for (const tipo of TIPOS_VEHICULO) {
        const parametro = `${TARIFA}${tipo}`;
        const grupo = this.tarifas.controls[tipo];
        const tarifa = aTarifa(valores.get(parametro));
        grupo.setValue({
          definida: tarifa !== null,
          activa: tarifa?.activa ?? true,
          minutosGratis: tarifa?.minutosGratis ?? 0,
          valorHora: tarifa?.valorHora ?? 0,
          topeDiario: tarifa?.topeDiario ?? null,
        });
        if (bloqueado || pendientes.has(parametro)) grupo.disable();
        else grupo.enable();
      }
    });
    effect(() => {
      this.configuracion();
      void this.cargarUnidades();
    });
  }

  private grupoTarifa() {
    return this.fb.group({
      definida: [false],
      activa: [true],
      minutosGratis: [0, [Validators.required, Validators.min(0), Validators.max(1440)]],
      valorHora: [0, [Validators.required, Validators.min(0)]],
      topeDiario: this.fb.control<number | null>(null, [Validators.min(1)]),
    });
  }

  private async cargarUnidades(): Promise<void> {
    this.cargando.set(true);
    this.errorUnidades.set('');
    try {
      this.unidades.set(await this.conjuntoApi.unidades());
    } catch (error) {
      this.errorUnidades.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected etiqueta(regla: Regla): string {
    return this.parametros().find((p) => p.parametro === `${PREFIJO}${regla}`)?.etiqueta ?? regla;
  }

  protected estadoDe(fila: FilaCelda): string {
    if (fila.pendiente) return 'En aprobación';
    if (fila.id === null) return 'Nueva (borrador)';
    if (fila.modificada) return fila.valor.activo ? 'Modificada' : 'Por retirar';
    return fila.valor.activo ? 'Activa' : 'Retirada';
  }

  protected etiquetaDe(unidadId: string | null): string {
    if (!unidadId) return '—';
    return this.etiquetas().get(unidadId) ?? 'Unidad no disponible';
  }

  protected tarifaVigente(tipo: TipoVehiculo): ValorTarifa | null {
    return aTarifa(this.parametros().find((p) => p.parametro === `${TARIFA}${tipo}`)?.valor);
  }

  protected tarifaPendiente(tipo: TipoVehiculo): boolean {
    return this.pendientes().has(`${TARIFA}${tipo}`);
  }

  protected filasConError(analisis: AnalisisCsvCeldas): number {
    return analisis.filas.filter((f) => f.errores.length > 0).length;
  }

  // -- conversión de valores ------------------------------------------------------------

  private reglaAFormulario(regla: Regla, valor: unknown): unknown {
    switch (regla) {
      case 'permite_prestamo':
      case 'cobro_activo':
      case 'excluir_morosos_sorteo':
        return valor === true;
      case 'minutos_fraccion':
        return numero(valor);
      case 'metodos_permitidos':
        return Array.isArray(valor) ? valor.map(String) : [];
      case 'horas_max_visitante':
      case 'minutos_vigencia_aviso_llegada':
      case 'valor_dia_externo':
      case 'max_dias_externo':
      case 'cupo_sorteo_carro':
      case 'cupo_sorteo_moto':
      case 'cupo_sorteo_bicicleta':
        return numero(valor) ?? 0;
      default:
        return String(valor);
    }
  }

  private reglaAApi(regla: Regla, valor: unknown): unknown {
    if (regla === 'metodos_permitidos') {
      const elegidos = new Set(valor as string[]);
      return METODOS.map((m) => m.valor).filter((m) => elegidos.has(m));
    }
    if (
      regla === 'minutos_fraccion' ||
      regla === 'horas_max_visitante' ||
      regla === 'minutos_vigencia_aviso_llegada' ||
      regla === 'valor_dia_externo' ||
      regla === 'max_dias_externo' ||
      regla.startsWith('cupo_sorteo_')
    ) {
      return numero(valor);
    }
    return valor;
  }

  // -- borrador de celdas ---------------------------------------------------------------

  /** Contexto de validación sin la celda que se está editando (para no chocar consigo misma). */
  private contextoCeldas(excluirId: string | null): ContextoCeldas {
    const otras = this.filas().filter((f) => f.id === null || f.id !== excluirId);
    return {
      modalidad: this.modalidad(),
      codigosUsados: new Set(otras.map((f) => f.valor.codigo)),
      unidades: this.unidadesParqueadero(),
      unidadesUsadas: new Set(
        otras
          .filter((f) => f.valor.activo && f.valor.unidadPrivadaId)
          .map((f) => f.valor.unidadPrivadaId as string),
      ),
    };
  }

  protected editar(fila: FilaCelda): void {
    if (fila.id === null) return;
    this.editando.set(fila.id);
    this.erroresEditor.set([]);
    const { codigo, zona, tipoVehiculo, categoria, unidadPrivadaId } = fila.valor;
    this.editor.setValue({
      codigo,
      zona,
      tipoVehiculo,
      categoria,
      unidadPrivadaId,
      reservableExternos: fila.valor.reservableExternos ?? false,
    });
  }

  protected cancelarEdicion(): void {
    this.editando.set(null);
    this.erroresEditor.set([]);
    this.editor.reset();
  }

  protected guardarCelda(): void {
    const valores = this.editor.getRawValue();
    const datos: DatosCelda = {
      ...valores,
      codigo: normalizarCodigo(valores.codigo),
      zona: valores.zona.trim(),
      // Solo una celda de visitantes se ofrece a externos.
      reservableExternos: valores.categoria === 'VISITANTE' && valores.reservableExternos,
    };
    const id = this.editando();
    const errores = validarCelda(datos, this.contextoCeldas(id));
    this.erroresEditor.set(errores);
    if (errores.length > 0) return;
    if (id === null) {
      this.borrador.update((b) => ({ ...b, nuevas: [...b.nuevas, datos] }));
      this.editor.patchValue({ codigo: '', unidadPrivadaId: null, reservableExternos: false });
      return;
    }
    const activo = this.filas().find((f) => f.id === id)?.valor.activo ?? true;
    this.actualizarCelda(id, { ...datos, activo });
    this.cancelarEdicion();
  }

  protected cambiarActivo(fila: FilaCelda): void {
    if (fila.id === null) return;
    this.actualizarCelda(fila.id, { ...fila.valor, activo: !fila.valor.activo });
  }

  protected deshacer(fila: FilaCelda): void {
    if (fila.id === null) return;
    const editadas = { ...this.borrador().editadas };
    delete editadas[fila.id];
    this.borrador.update((b) => ({ ...b, editadas }));
  }

  private actualizarCelda(id: string, valor: ValorCelda): void {
    const original = this.celdasVigentes().find((c) => c.id === id)?.valor;
    const editadas = { ...this.borrador().editadas };
    if (original && igual(original, valor)) delete editadas[id];
    else editadas[id] = valor;
    this.borrador.update((b) => ({ ...b, editadas }));
  }

  protected quitarNueva(fila: FilaCelda): void {
    const indice = fila.indiceNueva;
    this.borrador.update((b) => ({ ...b, nuevas: b.nuevas.filter((_, i) => i !== indice) }));
  }

  protected descartarBorrador(): void {
    this.borrador.set(BORRADOR_VACIO);
    this.analisis.set(null);
    this.archivoCeldas.set(null);
    this.cancelarEdicion();
  }

  protected async descargarPlantilla(): Promise<void> {
    this.descargandoPlantilla.set(true);
    this.error.set('');
    try {
      guardarArchivo(
        await this.conjuntoApi.plantillaCeldas(this.modalidad()),
        'plantilla-celdas.xlsx',
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.descargandoPlantilla.set(false);
    }
  }

  protected async elegirHoja(archivo: File | null): Promise<void> {
    this.analisis.set(null);
    if (!archivo) return;
    this.leyendoHoja.set(true);
    try {
      const filas = await this.conjuntoApi.leerHojaCeldas(archivo);
      this.analisis.set(analizarFilasCeldas(filas, this.contextoCeldas(null)));
    } catch (error) {
      this.analisis.set({ erroresGenerales: [mensajeDeError(error)], filas: [], valido: false });
    } finally {
      this.leyendoHoja.set(false);
    }
  }

  protected agregarCsv(analisis: AnalisisCsvCeldas): void {
    const nuevas = analisis.filas.flatMap((f) => (f.datos ? [f.datos] : []));
    this.borrador.update((b) => ({ ...b, nuevas: [...b.nuevas, ...nuevas] }));
    this.analisis.set(null);
    this.archivoCeldas.set(null);
  }

  // -- propuesta ------------------------------------------------------------------------

  private cambios(): CambioPropuesto[] {
    const cambios: CambioPropuesto[] = [];
    const valores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    for (const regla of REGLAS) {
      const control = this.reglas.controls[regla];
      const parametro = `${PREFIJO}${regla}`;
      if (control.disabled || !valores.has(parametro)) continue;
      const nuevo = this.reglaAApi(regla, control.value);
      const anterior = this.reglaAApi(regla, this.reglaAFormulario(regla, valores.get(parametro)));
      if (!igual(nuevo, anterior))
        cambios.push({ parametro, valor: nuevo as CambioPropuesto['valor'] });
    }
    for (const tipo of TIPOS_VEHICULO) {
      const grupo = this.tarifas.controls[tipo];
      const parametro = `${TARIFA}${tipo}`;
      if (grupo.disabled || !grupo.controls.definida.value) continue;
      const v = grupo.getRawValue();
      const nueva: ValorTarifa = {
        activa: v.activa,
        minutosGratis: numero(v.minutosGratis) ?? 0,
        valorHora: numero(v.valorHora) ?? 0,
        topeDiario: numero(v.topeDiario),
      };
      if (!igual(nueva, aTarifa(valores.get(parametro)))) {
        cambios.push({ parametro, valor: { ...nueva } });
      }
    }
    const { editadas, nuevas } = this.borrador();
    for (const [id, c] of Object.entries(editadas)) {
      cambios.push({
        parametro: `${CELDA}${id}`,
        valor: {
          codigo: c.codigo,
          zona: c.zona,
          tipoVehiculo: c.tipoVehiculo,
          categoria: c.categoria,
          unidadPrivadaId: c.unidadPrivadaId,
          activo: c.activo,
          reservableExternos: c.reservableExternos ?? false,
        },
      });
    }
    for (const n of nuevas) {
      cambios.push({
        parametro: `${CELDA_NUEVA}${n.codigo}`,
        valor: {
          zona: n.zona,
          tipoVehiculo: n.tipoVehiculo,
          categoria: n.categoria,
          unidadPrivadaId: n.unidadPrivadaId,
          reservableExternos: n.reservableExternos ?? false,
        },
      });
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    if (this.reglas.invalid || this.tarifas.invalid) {
      this.error.set('Revisa los valores marcados en rojo.');
      return;
    }
    if (
      this.reglas.controls.unidad_cobro.value === 'FRACCION_MINUTOS' &&
      this.reglas.controls.minutos_fraccion.value === null
    ) {
      this.error.set('Indica los minutos de cada fracción.');
      return;
    }
    const cambios = this.cambios();
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      descripcion: `${cambios.length} cambio(s) en parqueaderos.`,
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      const solicitud = await this.api.proponer(motivo, cambios);
      this.descartarBorrador();
      this.propuesta.emit(solicitud);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
