import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { FraudeApi } from '../../core/api/fraude-api';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type {
  Conjunto,
  ConsumoMensualIA,
  EntradaBitacoraVigilancia,
  EstadoIA,
  FrecuenciaRevision,
  HabilitacionIA,
  HabilitacionIAEntrada,
  ParametrosRevision,
  RevisionIA as Revision,
} from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import {
  NOMBRE_ACCION_VIGILANCIA,
  NOMBRE_ESTADO_REVISION,
  NOMBRE_FRECUENCIA,
} from '../control/etiquetas-fraude';
import { VALIDACION } from '../../shared/validacion';

const DOLARES = /^\d{1,8}(\.\d{1,2})?$/;

/** Parámetros del motor con su explicación; los valores vienen de la habilitación. */
const PARAMETROS: readonly [keyof ParametrosRevision, string][] = [
  ['diasHistorial', 'Días de historial para comparar'],
  ['factorDesviacion', 'Factor de desviación (gasto atípico)'],
  ['pctBajoUmbral', '% bajo el umbral de unanimidad (fraccionamiento)'],
  ['diasProveedorNuevo', 'Días en que un proveedor es nuevo'],
  ['minRepeticiones', 'Repeticiones mínimas (anulaciones, exoneraciones, faltantes)'],
  ['pctConcentracion', '% del total que concentra una persona'],
  ['diasSinMovimiento', 'Días que espera un pago su movimiento bancario'],
  ['maxDocumentosIa', 'Soportes que lee la IA por revisión'],
  ['pctSobrecosto', '% sobre el contrato, otros meses o el presupuesto (sobrecosto)'],
  ['minCotizaciones', 'Cotizaciones mínimas de un contrato grande'],
];

/** Meses de consumo que se muestran para facturar el complemento. */
const MESES_CONSUMO = 6;

/**
 * SUPER_ADMIN: enciende o apaga la vigilancia antifraude con IA (complemento de tuCasa) conjunto
 * por conjunto, con motivo, tope mensual de costo, frecuencia y parámetros. Ve la bitácora de
 * cada conjunto, el estado y el costo de cada revisión y el consumo por mes para cobrarlo. El
 * contenido de las señales solo lo ven el consejo, el auditor y el revisor fiscal del conjunto.
 */
@Component({
  selector: 'tc-revision-ia',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Vigilancia antifraude con IA</h1>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (estado(); as e) {
      @if (e.configurada) {
        <p class="text-sm">
          Modelo configurado: <span class="font-mono">{{ e.modelo }}</span>
        </p>
      } @else {
        <p class="tc-aviso max-w-3xl" role="status">
          La plataforma no tiene configurado el modelo de IA ni sus precios. Configure
          BEDROCK_MODELO y los precios por millón de tokens para poder habilitar el módulo.
        </p>
      }
    }
    <p class="max-w-3xl text-sm">
      Es un complemento: apagado, el conjunto no ve nada de él. Al encenderlo se avisa al consejo,
      al auditor y al revisor fiscal, y cada cambio queda en la bitácora. Las reglas y la
      estadística revisan todos los registros del periodo; la IA lee solo los soportes de los
      egresos priorizados. Al llegar al tope del mes las revisiones se pausan y solo se le avisa a
      tuCasa.
    </p>

    <div
      class="tc-tabla-contenedor max-w-5xl"
      role="region"
      aria-label="Vigilancia por conjunto"
      tabindex="0"
    >
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col">Conjunto</th>
            <th scope="col">Estado</th>
            <th scope="col">Frecuencia</th>
            <th scope="col">Costo del mes / tope (USD)</th>
            <th scope="col"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (f of filas(); track f.conjunto.id) {
            <tr>
              <td>{{ f.conjunto.nombre }}</td>
              <td>
                @if (f.habilitacion; as h) {
                  <span class="tc-pastilla" [class.tc-ok]="h.habilitada && !pausada(h)">
                    {{ h.habilitada ? (pausada(h) ? 'Pausada por tope' : 'Encendida') : 'Apagada' }}
                  </span>
                } @else {
                  Nunca encendida
                }
              </td>
              <td>{{ f.habilitacion ? frecuencia[f.habilitacion.frecuencia] : '—' }}</td>
              <td>
                @if (f.habilitacion; as h) {
                  {{ h.costoMesUsd }} / {{ h.limiteMensualUsd }}
                } @else {
                  —
                }
              </td>
              <td>
                <button mat-button type="button" (click)="seleccionar(f.conjunto)">
                  Gestionar
                </button>
              </td>
            </tr>
          } @empty {
            <tr>
              <td colspan="5">No hay conjuntos.</td>
            </tr>
          }
        </tbody>
      </table>
    </div>

    @if (seleccionado(); as c) {
      <section aria-labelledby="gestion-ia" class="mt-6 max-w-4xl">
        <h2 id="gestion-ia" class="text-lg">{{ c.nombre }}</h2>
        @if (habilitacionSeleccionada(); as h) {
          <p class="text-sm">
            Encendida el {{ h.habilitadaEn | date: 'dd/MM/yyyy' }}. Motivo: {{ h.motivo }}. Versión
            de reglas <span class="font-mono">{{ h.versionReglas }}</span>.
            @if (!h.habilitada) {
              Apagada el {{ h.deshabilitadaEn | date: 'dd/MM/yyyy' }}:
              {{ h.motivoDeshabilitacion }}.
            }
          </p>
        }
        <form [formGroup]="formulario" (ngSubmit)="habilitar(c)" class="flex flex-col gap-1">
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
            <mat-form-field class="sm:col-span-3">
              <mat-label>Motivo</mat-label>
              <input matInput formControlName="motivo" maxlength="500" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Tope mensual (USD)</mat-label>
              <input matInput formControlName="limiteMensualUsd" inputmode="decimal" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Frecuencia</mat-label>
              <mat-select formControlName="frecuencia">
                @for (fr of frecuencias; track fr[0]) {
                  <mat-option [value]="fr[0]">{{ fr[1] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          @if (habilitacionSeleccionada()) {
            <mat-checkbox formControlName="ajustar">Ajustar los parámetros del motor</mat-checkbox>
            @if (formulario.controls.ajustar.value) {
              <div formGroupName="parametros" class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
                @for (p of parametros; track p[0]) {
                  <mat-form-field>
                    <mat-label>{{ p[1] }}</mat-label>
                    <input matInput [formControlName]="p[0]" inputmode="decimal" />
                  </mat-form-field>
                }
              </div>
            }
          } @else {
            <p class="m-0 text-sm">
              La primera vez se usan los parámetros iniciales del motor; después se pueden ajustar.
            </p>
          }
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado() || !estado()?.configurada">
              {{ habilitacionSeleccionada()?.habilitada ? 'Guardar cambios' : 'Encender' }}
            </button>
          </div>
        </form>

        @if (habilitacionSeleccionada()?.habilitada) {
          <form
            [formGroup]="deshabilitacion"
            (ngSubmit)="deshabilitar(c)"
            class="mt-4 flex flex-col gap-1"
          >
            <h3 class="m-0 text-base">Apagar</h3>
            <mat-form-field>
              <mat-label>Motivo del apagado</mat-label>
              <input matInput formControlName="motivo" maxlength="500" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button
                mat-stroked-button
                class="tc-boton-peligro"
                type="submit"
                [disabled]="ocupado()"
              >
                Apagar la vigilancia
              </button>
            </div>
          </form>

          <form [formGroup]="manual" (ngSubmit)="solicitar(c)" class="mt-4 flex flex-col gap-1">
            <h3 class="m-0 text-base">Revisión fuera del calendario</h3>
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
              <mat-form-field>
                <mat-label>Desde</mat-label>
                <input matInput type="date" formControlName="desde" [max]="ayer" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Hasta</mat-label>
                <input matInput type="date" formControlName="hasta" [max]="ayer" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <div>
              <button mat-stroked-button type="submit" [disabled]="ocupado()">
                Solicitar revisión
              </button>
            </div>
          </form>
        }

        <h3 class="mt-4 text-base">Revisiones</h3>
        <div class="tc-tabla-contenedor" role="region" aria-label="Revisiones" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col">Periodo</th>
                <th scope="col">Estado</th>
                <th scope="col">Registros</th>
                <th scope="col">Soportes leídos</th>
                <th scope="col">Tokens (entrada / salida)</th>
                <th scope="col">Costo (USD)</th>
                <th scope="col">Señales</th>
              </tr>
            </thead>
            <tbody>
              @for (r of revisiones(); track r.id) {
                <tr>
                  <td>
                    {{ r.periodoDesde | date: 'dd/MM/yyyy' }} a
                    {{ r.periodoHasta | date: 'dd/MM/yyyy' }}
                    @if (r.manual) {
                      <br /><span class="text-sm">Manual</span>
                    }
                  </td>
                  <td>
                    <span
                      class="tc-pastilla"
                      [class.tc-ok]="r.estado === 'COMPLETADA'"
                      [class.tc-mal]="r.estado === 'FALLIDA'"
                    >
                      {{ estadoRevision[r.estado] }}
                    </span>
                    @if (r.limiteAlcanzado) {
                      <br /><span class="text-sm">Se detuvo por el tope de costo</span>
                    }
                    @if (r.casosIaSinSenal > 0) {
                      <br /><span class="text-sm"
                        >La IA no encontró nada en {{ r.casosIaSinSenal }} casos que las reglas ya
                        habían señalado</span
                      >
                    }
                    @if (r.error) {
                      <br /><span class="text-sm">{{ r.error }}</span>
                    }
                  </td>
                  <td>{{ r.registrosRevisados }}</td>
                  <td>{{ r.documentosLeidos }}</td>
                  <td>{{ r.tokensEntrada }} / {{ r.tokensSalida }}</td>
                  <td>{{ r.costoEstimadoUsd }}</td>
                  <td>{{ r.senales }}</td>
                </tr>
              } @empty {
                <tr>
                  <td colspan="7">Sin revisiones.</td>
                </tr>
              }
            </tbody>
          </table>
        </div>

        <h3 class="mt-4 text-base">Bitácora</h3>
        <div class="tc-tabla-contenedor" role="region" aria-label="Bitácora" tabindex="0">
          <table class="tc-tabla w-full" data-testid="bitacora-vigilancia">
            <thead>
              <tr>
                <th scope="col">Fecha</th>
                <th scope="col">Acción</th>
                <th scope="col">Motivo</th>
                <th scope="col">Tope (USD)</th>
                <th scope="col">Registró</th>
              </tr>
            </thead>
            <tbody>
              @for (b of bitacora(); track b.id) {
                <tr>
                  <td>{{ b.registradaEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                  <td>{{ accion[b.accion] }}</td>
                  <td>
                    @if (b.accion === 'PAUSADA_POR_TOPE') {
                      Consumo de {{ b.mes }}: {{ b.costoMesUsd }} USD
                    } @else {
                      {{ b.motivo }}
                    }
                  </td>
                  <td>{{ b.limiteMensualUsd ?? '—' }}</td>
                  <td>{{ b.registradaPorNombre ?? 'tuCasa (automático)' }}</td>
                </tr>
              } @empty {
                <tr>
                  <td colspan="5">Sin cambios registrados.</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>
    }

    <section aria-labelledby="consumo-ia" class="mt-6 max-w-5xl">
      <h2 id="consumo-ia" class="text-lg">Consumo por conjunto</h2>
      <p class="m-0 text-sm">Últimos {{ mesesConsumo }} meses, para facturar el complemento.</p>
      <div class="tc-tabla-contenedor" role="region" aria-label="Consumo por conjunto" tabindex="0">
        <table class="tc-tabla w-full" data-testid="consumo-ia">
          <thead>
            <tr>
              <th scope="col">Mes</th>
              <th scope="col">Conjunto</th>
              <th scope="col">Revisiones</th>
              <th scope="col">Soportes leídos</th>
              <th scope="col">Tokens (entrada / salida)</th>
              <th scope="col">Costo (USD)</th>
            </tr>
          </thead>
          <tbody>
            @for (m of consumo(); track m.conjuntoId + m.mes) {
              <tr>
                <td>{{ m.mes }}</td>
                <td>{{ m.conjuntoNombre }}</td>
                <td>{{ m.revisiones }}</td>
                <td>{{ m.documentosLeidos }}</td>
                <td>{{ m.tokensEntrada }} / {{ m.tokensSalida }}</td>
                <td>{{ m.costoUsd }}</td>
              </tr>
            } @empty {
              <tr>
                <td colspan="6">Sin consumo en el periodo.</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class RevisionIA implements OnInit {
  private readonly api = inject(FraudeApi);
  private readonly plataforma = inject(PlataformaApi);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly frecuencia = NOMBRE_FRECUENCIA;
  protected readonly frecuencias = Object.entries(NOMBRE_FRECUENCIA) as [
    FrecuenciaRevision,
    string,
  ][];
  protected readonly estadoRevision = NOMBRE_ESTADO_REVISION;
  protected readonly parametros = PARAMETROS;
  protected readonly ayer = aFechaLocal(new Date(Date.now() - 86_400_000));
  protected readonly estado = signal<EstadoIA | null>(null);
  protected readonly conjuntos = signal<Conjunto[]>([]);
  protected readonly habilitaciones = signal<HabilitacionIA[]>([]);
  protected readonly seleccionado = signal<Conjunto | null>(null);
  protected readonly revisiones = signal<Revision[]>([]);
  protected readonly bitacora = signal<EntradaBitacoraVigilancia[]>([]);
  protected readonly consumo = signal<ConsumoMensualIA[]>([]);
  protected readonly accion = NOMBRE_ACCION_VIGILANCIA;
  protected readonly mesesConsumo = MESES_CONSUMO;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly filas = computed(() => {
    const porConjunto = new Map(this.habilitaciones().map((h) => [h.conjuntoId, h]));
    return this.conjuntos().map((conjunto) => ({
      conjunto,
      habilitacion: porConjunto.get(conjunto.id) ?? null,
    }));
  });
  protected readonly habilitacionSeleccionada = computed(() => {
    const id = this.seleccionado()?.id;
    return this.habilitaciones().find((h) => h.conjuntoId === id) ?? null;
  });

  protected readonly formulario = this.fb.group({
    motivo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(500)]],
    limiteMensualUsd: ['', [Validators.required, Validators.pattern(DOLARES)]],
    frecuencia: ['MENSUAL' as FrecuenciaRevision, Validators.required],
    ajustar: [false],
    parametros: this.fb.group(
      Object.fromEntries(PARAMETROS.map(([clave]) => [clave, ['', Validators.required]])),
    ),
  });
  protected readonly deshabilitacion = this.fb.group({
    motivo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(500)]],
  });
  protected readonly manual = this.fb.group({
    desde: ['', Validators.required],
    hasta: ['', Validators.required],
  });

  constructor() {
    // Los parámetros solo se validan y se envían cuando se decide ajustarlos.
    const parametros = this.formulario.controls.parametros;
    parametros.disable();
    this.formulario.controls.ajustar.valueChanges
      .pipe(takeUntilDestroyed())
      .subscribe((ajustar) => (ajustar ? parametros.enable() : parametros.disable()));
  }

  async ngOnInit(): Promise<void> {
    try {
      const [estado, conjuntos] = await Promise.all([
        this.api.estado(),
        this.plataforma.conjuntos(),
      ]);
      this.estado.set(estado);
      this.conjuntos.set(conjuntos);
      await this.cargarHabilitaciones();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async cargarHabilitaciones(): Promise<void> {
    const [habilitaciones, consumo] = await Promise.all([
      this.api.habilitaciones(),
      this.api.consumo(MESES_CONSUMO),
    ]);
    this.habilitaciones.set(habilitaciones);
    this.consumo.set(consumo);
  }

  /** Encendida, pero con el consumo del mes en el tope: las revisiones están en pausa. */
  protected pausada(h: HabilitacionIA): boolean {
    return h.habilitada && Number(h.costoMesUsd) >= Number(h.limiteMensualUsd);
  }

  protected async seleccionar(conjunto: Conjunto): Promise<void> {
    this.seleccionado.set(conjunto);
    this.error.set('');
    const h = this.habilitacionSeleccionada();
    this.formulario.reset({
      motivo: h?.motivo ?? '',
      limiteMensualUsd: h?.limiteMensualUsd ?? '',
      frecuencia: h?.frecuencia ?? 'MENSUAL',
      ajustar: false,
      parametros: h
        ? Object.fromEntries(PARAMETROS.map(([clave]) => [clave, String(h.parametros[clave])]))
        : {},
    });
    this.deshabilitacion.reset();
    this.manual.reset();
    await this.cargarRevisiones(conjunto);
  }

  private async cargarRevisiones(conjunto: Conjunto): Promise<void> {
    try {
      const [revisiones, bitacora] = await Promise.all([
        this.api.revisiones(conjunto.id),
        this.api.bitacora(conjunto.id),
      ]);
      this.revisiones.set(revisiones);
      this.bitacora.set(bitacora);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async ejecutar(
    conjunto: Conjunto,
    trabajo: () => Promise<unknown>,
    aviso: string,
  ): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await trabajo();
      this.avisos.open(aviso, 'Cerrar', { duration: 4000 });
      await this.cargarHabilitaciones();
      await this.seleccionar(conjunto);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  private entrada(): HabilitacionIAEntrada {
    const v = this.formulario.getRawValue();
    const p = v.parametros as Record<keyof ParametrosRevision, string>;
    return {
      motivo: v.motivo.trim(),
      limiteMensualUsd: v.limiteMensualUsd,
      frecuencia: v.frecuencia,
      parametros:
        v.ajustar && this.habilitacionSeleccionada()
          ? {
              diasHistorial: Number(p.diasHistorial),
              factorDesviacion: p.factorDesviacion,
              pctBajoUmbral: Number(p.pctBajoUmbral),
              diasProveedorNuevo: Number(p.diasProveedorNuevo),
              minRepeticiones: Number(p.minRepeticiones),
              pctConcentracion: Number(p.pctConcentracion),
              diasSinMovimiento: Number(p.diasSinMovimiento),
              maxDocumentosIa: Number(p.maxDocumentosIa),
              pctSobrecosto: Number(p.pctSobrecosto),
              minCotizaciones: Number(p.minCotizaciones),
            }
          : null,
    };
  }

  protected habilitar(c: Conjunto): Promise<void> {
    const entrada = this.entrada();
    return this.ejecutar(c, () => this.api.habilitar(c.id, entrada), 'Vigilancia guardada');
  }

  protected deshabilitar(c: Conjunto): Promise<void> {
    const motivo = this.deshabilitacion.getRawValue().motivo.trim();
    return this.ejecutar(c, () => this.api.deshabilitar(c.id, motivo), 'Vigilancia apagada');
  }

  protected solicitar(c: Conjunto): Promise<void> {
    const { desde, hasta } = this.manual.getRawValue();
    return this.ejecutar(
      c,
      () => this.api.solicitarRevision(c.id, desde, hasta),
      'Revisión en cola',
    );
  }
}
