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
  EstadoIA,
  FrecuenciaRevision,
  HabilitacionIA,
  HabilitacionIAEntrada,
  ParametrosRevision,
  RevisionIA as Revision,
} from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { NOMBRE_ESTADO_REVISION, NOMBRE_FRECUENCIA } from '../control/etiquetas-fraude';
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
];

/**
 * SUPER_ADMIN: habilita la revisión de fraude con IA conjunto por conjunto (límite mensual de
 * costo, frecuencia y parámetros) y ve el estado y el costo de cada revisión. El contenido de
 * las señales solo lo ven el consejo y el auditor del conjunto.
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
    <h1 class="text-2xl">Revisión de fraude con IA</h1>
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
      Al habilitar un conjunto se avisa al consejo y queda en el historial. Las reglas y la
      estadística revisan todos los registros del periodo; la IA lee solo los soportes de los
      egresos priorizados y se detiene al llegar al límite mensual de costo.
    </p>

    <div class="tc-tabla-contenedor max-w-5xl" role="region" aria-label="Revisión de fraude con IA" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col">Conjunto</th>
          <th scope="col">Estado</th>
          <th scope="col">Frecuencia</th>
          <th scope="col">Costo del mes / límite (USD)</th>
          <th scope="col"><span class="sr-only">Acciones</span></th>
        </tr>
      </thead>
      <tbody>
        @for (f of filas(); track f.conjunto.id) {
          <tr>
            <td>{{ f.conjunto.nombre }}</td>
            <td>
              @if (f.habilitacion; as h) {
                <span class="tc-pastilla" [class.tc-ok]="h.habilitada">
                  {{ h.habilitada ? 'Habilitada' : 'Deshabilitada' }}
                </span>
              } @else {
                Sin habilitar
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
              <button mat-button type="button" (click)="seleccionar(f.conjunto)">Gestionar</button>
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
            Habilitada el {{ h.habilitadaEn | date: 'dd/MM/yyyy' }}. Motivo: {{ h.motivo }}. Versión
            de reglas <span class="font-mono">{{ h.versionReglas }}</span>.
            @if (!h.habilitada) {
              Deshabilitada el {{ h.deshabilitadaEn | date: 'dd/MM/yyyy' }}:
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
              <mat-label>Límite mensual (USD)</mat-label>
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
            <button
              mat-flat-button
              type="submit"
              [disabled]="ocupado() || !estado()?.configurada">
              {{ habilitacionSeleccionada()?.habilitada ? 'Guardar cambios' : 'Habilitar' }}
            </button>
          </div>
        </form>

        @if (habilitacionSeleccionada()?.habilitada) {
          <form
            [formGroup]="deshabilitacion"
            (ngSubmit)="deshabilitar(c)"
            class="mt-4 flex flex-col gap-1"
          >
            <h3 class="m-0 text-base">Deshabilitar</h3>
            <mat-form-field>
              <mat-label>Motivo de la deshabilitación</mat-label>
              <input matInput formControlName="motivo" maxlength="500" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button
                mat-stroked-button
                class="tc-boton-peligro"
                type="submit"
                [disabled]="ocupado()">
                Deshabilitar el módulo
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
                    <br /><span class="text-sm">Se detuvo por el límite de costo</span>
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
      </section>
    }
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
    this.habilitaciones.set(await this.api.habilitaciones());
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
      this.revisiones.set(await this.api.revisiones(conjunto.id));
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
            }
          : null,
    };
  }

  protected habilitar(c: Conjunto): Promise<void> {
    const entrada = this.entrada();
    return this.ejecutar(c, () => this.api.habilitar(c.id, entrada), 'Habilitación guardada');
  }

  protected deshabilitar(c: Conjunto): Promise<void> {
    const motivo = this.deshabilitacion.getRawValue().motivo.trim();
    return this.ejecutar(c, () => this.api.deshabilitar(c.id, motivo), 'Módulo deshabilitado');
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
