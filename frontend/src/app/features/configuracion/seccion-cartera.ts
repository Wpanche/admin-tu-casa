import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { CampoPesos } from '../../shared/campo-pesos';

const PREFIJO = 'cartera.';
const TASA = 'cartera.tasa_mora';
const CONCEPTO = 'cartera.concepto.';
const CONCEPTO_NUEVO = 'cartera.concepto.nuevo.';

/** El fondo de imprevistos no aparece: lo calcula la facturación con su porcentaje. */
const TIPOS_CONCEPTO = [
  { valor: 'ORDINARIA', texto: 'Cuota ordinaria' },
  { valor: 'EXTRAORDINARIA', texto: 'Cuota extraordinaria' },
  { valor: 'MULTA', texto: 'Multa' },
  { valor: 'OTRO', texto: 'Otro' },
] as const;

type Campo =
  | 'dia_emision'
  | 'dia_limite_pago'
  | 'facturacion_automatica'
  | 'porcentaje_fondo_imprevistos'
  | 'vigencia_certificado_dias';
const CAMPOS: readonly Campo[] = [
  'dia_emision',
  'dia_limite_pago',
  'facturacion_automatica',
  'porcentaje_fondo_imprevistos',
  'vigencia_certificado_dias',
];

interface ConceptoJson {
  nombre: string;
  tipo: string;
  porCoeficiente: boolean;
  valorBase: number;
  activo: boolean;
}

function esConcepto(valor: unknown): valor is ConceptoJson {
  return typeof valor === 'object' && valor !== null && 'nombre' in valor && 'valorBase' in valor;
}

/** Clave estable para un concepto nuevo a partir de su nombre (minúsculas, números y guiones). */
export function claveConcepto(nombre: string, usadas: ReadonlySet<string>): string {
  const base =
    nombre
      .normalize('NFD')
      .replace(/[̀-ͯ]/g, '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 34) || 'concepto';
  let clave = base;
  for (let n = 2; usadas.has(clave); n++) clave = `${base}-${n}`;
  return clave;
}

/** Cartera: fechas de facturación, fondo de imprevistos, tasa de mora y conceptos de cobro. */
@Component({
  selector: 'tc-seccion-cartera',
  imports: [
    CampoPesos,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form
      [formGroup]="formulario"
      (ngSubmit)="proponer()"
      class="flex max-w-3xl flex-col gap-1 pt-4"
    >
      <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
        <mat-form-field>
          <mat-label>{{ etiqueta('dia_emision') }}</mat-label>
          <input matInput type="number" formControlName="dia_emision" min="1" max="28" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>{{ etiqueta('dia_limite_pago') }}</mat-label>
          <input matInput type="number" formControlName="dia_limite_pago" min="1" max="28" />
          <mat-hint
            >Desde el día siguiente la cuenta queda vencida y causa intereses de mora.</mat-hint
          >
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>{{ etiqueta('porcentaje_fondo_imprevistos') }}</mat-label>
          <input matInput formControlName="porcentaje_fondo_imprevistos" inputmode="decimal" />
          <mat-hint>Mínimo 1 % (Ley 675, art. 35). Se suma a cada cuenta de cobro.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>{{ etiqueta('vigencia_certificado_dias') }}</mat-label>
          <input
            matInput
            type="number"
            formControlName="vigencia_certificado_dias"
            min="1"
            max="90"
          />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-checkbox formControlName="facturacion_automatica">{{
        etiqueta('facturacion_automatica')
      }}</mat-checkbox>

      <h3 class="mt-4 text-base">Tasa de mora</h3>
      <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2" formGroupName="tasa">
        <mat-form-field>
          <mat-label>Tasa mensual (%)</mat-label>
          <input matInput formControlName="tasaMensual" inputmode="decimal" />
          <mat-hint
            >No puede superar el tope legal (1,5 veces el interés bancario corriente).</mat-hint
          >
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Rige desde</mat-label>
          <input matInput type="month" formControlName="vigenteDesde" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>

      <h3 class="mt-4 text-base">Conceptos de cobro</h3>
      <p class="m-0 text-sm">
        Por coeficiente: el valor base es el total del conjunto y a cada unidad le corresponde según
        su coeficiente. Sin coeficiente: cada unidad paga el valor base.
      </p>
      <div formArrayName="conceptos" class="flex flex-col gap-2">
        @for (grupo of conceptos.controls; track grupo; let i = $index) {
          <div
            [formGroupName]="i"
            class="grid grid-cols-1 items-center gap-x-3 rounded-lg border border-solid p-2 sm:grid-cols-[2fr_1.4fr_1.2fr_auto]"
          >
            <mat-form-field>
              <mat-label>Nombre</mat-label>
              <input matInput formControlName="nombre" maxlength="80" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Tipo</mat-label>
              <mat-select formControlName="tipo">
                @for (t of tipos; track t.valor) {
                  <mat-option [value]="t.valor">{{ t.texto }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Valor base</mat-label>
              <span matTextPrefix>$&nbsp;</span>
              <input tcPesos matInput formControlName="valorBase" min="0" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div class="flex flex-col">
              <mat-checkbox formControlName="porCoeficiente">Por coeficiente</mat-checkbox>
              @if (grupo.controls.id.value) {
                <mat-checkbox formControlName="activo">Activo</mat-checkbox>
              } @else if (!soloLectura()) {
                <button mat-button type="button" (click)="quitar(i)">Quitar</button>
              }
            </div>
          </div>
        }
      </div>
      @if (!soloLectura()) {
        <div>
          <button mat-stroked-button type="button" (click)="agregar()">
            <mat-icon>add</mat-icon>
            Agregar concepto
          </button>
        </div>
      }
      @if (pendientes().size > 0) {
        <p class="m-0 text-sm">
          Hay solicitudes pendientes para algunos de estos datos; no se pueden editar todavía.
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div class="mt-2">
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
        </div>
      }
    </form>
  `,
})
export class SeccionCartera {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly tipos = TIPOS_CONCEPTO;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = this.fb.group({
    dia_emision: [1, [Validators.required, Validators.min(1), Validators.max(28)]],
    dia_limite_pago: [1, [Validators.required, Validators.min(1), Validators.max(28)]],
    facturacion_automatica: [false],
    porcentaje_fondo_imprevistos: [
      '',
      [Validators.required, Validators.pattern(/^\d{1,3}([.,]\d{1,2})?$/)],
    ],
    vigencia_certificado_dias: [30, [Validators.required, Validators.min(1), Validators.max(90)]],
    tasa: this.fb.group({
      tasaMensual: ['', Validators.pattern(/^\d{1,2}([.,]\d{1,4})?$/)],
      vigenteDesde: [''],
    }),
    conceptos: this.fb.array<ReturnType<SeccionCartera['grupoConcepto']>>([]),
  });

  protected get conceptos(): FormArray<ReturnType<SeccionCartera['grupoConcepto']>> {
    return this.formulario.controls.conceptos;
  }

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'CARTERA')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () =>
      new Set(
        this.parametros()
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );

  constructor() {
    effect(() => this.cargar());
  }

  private grupoConcepto(id: string | null, datos: ConceptoJson) {
    return this.fb.group({
      id: [id],
      nombre: [datos.nombre, [Validators.required, Validators.maxLength(80)]],
      tipo: [datos.tipo, Validators.required],
      porCoeficiente: [datos.porCoeficiente],
      valorBase: [datos.valorBase, [Validators.required, Validators.min(0)]],
      activo: [datos.activo],
    });
  }

  private bloqueado(parametro: string): boolean {
    return (
      this.soloLectura() ||
      this.pendientes().has(parametro) ||
      this.configuracion().solicitudOperacion !== null
    );
  }

  private cargar(): void {
    const valores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    for (const campo of CAMPOS) {
      const control = this.formulario.controls[campo];
      const valor = valores.get(`${PREFIJO}${campo}`);
      control.setValue(
        (campo === 'facturacion_automatica'
          ? valor === true
          : campo === 'porcentaje_fondo_imprevistos'
            ? String(valor ?? '')
            : Number(valor ?? 0)) as never,
      );
      this.habilitar(control, !this.bloqueado(`${PREFIJO}${campo}`));
    }
    const tasa = valores.get(TASA) as
      { tasaMensual?: string; vigenteDesde?: string } | null | undefined;
    this.formulario.controls.tasa.setValue({
      tasaMensual: tasa?.tasaMensual ?? '',
      vigenteDesde: tasa?.vigenteDesde ?? '',
    });
    this.habilitar(this.formulario.controls.tasa, !this.bloqueado(TASA));
    this.conceptos.clear();
    for (const p of this.parametros()) {
      if (!p.parametro.startsWith(CONCEPTO) || !esConcepto(p.valor)) continue;
      const grupo = this.grupoConcepto(p.parametro.slice(CONCEPTO.length), p.valor);
      this.habilitar(grupo, !this.bloqueado(p.parametro));
      this.conceptos.push(grupo);
    }
  }

  private habilitar(control: { enable(): void; disable(): void }, activo: boolean): void {
    if (activo) control.enable();
    else control.disable();
  }

  protected etiqueta(campo: Campo): string {
    return this.parametros().find((p) => p.parametro === `${PREFIJO}${campo}`)?.etiqueta ?? campo;
  }

  protected agregar(): void {
    this.conceptos.push(
      this.grupoConcepto(null, {
        nombre: '',
        tipo: 'ORDINARIA',
        porCoeficiente: true,
        valorBase: 0,
        activo: true,
      }),
    );
  }

  protected quitar(indice: number): void {
    this.conceptos.removeAt(indice);
  }

  private cambios(): CambioPropuesto[] {
    const cambios: CambioPropuesto[] = [];
    const anteriores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    const distinto = (a: unknown, b: unknown): boolean => JSON.stringify(a) !== JSON.stringify(b);
    for (const campo of CAMPOS) {
      const control = this.formulario.controls[campo];
      if (control.disabled) continue;
      const parametro = `${PREFIJO}${campo}`;
      const valor =
        campo === 'porcentaje_fondo_imprevistos'
          ? String(control.value).replace(',', '.')
          : control.value;
      if (distinto(valor, anteriores.get(parametro))) cambios.push({ parametro, valor });
    }
    const tasa = this.formulario.controls.tasa;
    if (tasa.enabled && tasa.value.tasaMensual && tasa.value.vigenteDesde) {
      const valor = {
        tasaMensual: String(tasa.value.tasaMensual).replace(',', '.'),
        vigenteDesde: tasa.value.vigenteDesde,
      };
      if (distinto(valor, anteriores.get(TASA))) cambios.push({ parametro: TASA, valor });
    }
    const usadas = new Set<string>();
    for (const grupo of this.conceptos.controls) {
      if (grupo.disabled) continue;
      const { id, nombre, tipo, porCoeficiente, valorBase, activo } = grupo.getRawValue();
      const valor = {
        nombre: nombre.trim(),
        tipo,
        porCoeficiente,
        valorBase: Number(valorBase),
        activo,
      };
      if (id) {
        if (distinto(valor, anteriores.get(`${CONCEPTO}${id}`)))
          cambios.push({ parametro: `${CONCEPTO}${id}`, valor });
      } else {
        const clave = claveConcepto(valor.nombre, usadas);
        usadas.add(clave);
        const nuevo = { nombre: valor.nombre, tipo, porCoeficiente, valorBase: valor.valorBase };
        cambios.push({ parametro: `${CONCEPTO_NUEVO}${clave}`, valor: nuevo });
      }
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    const cambios = this.cambios();
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, cambios));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
