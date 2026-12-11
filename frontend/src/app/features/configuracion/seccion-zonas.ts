import { MatTimepickerModule } from '@angular/material/timepicker';
import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { claveConcepto } from './seccion-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoPesos } from '../../shared/campo-pesos';

const PREFIJO = 'zonas.';
const ZONA = 'zonas.zona.';
const ZONA_NUEVA = 'zonas.zona.nueva.';
const TRAMOS = 'zonas.tramos_devolucion';
/** Anticipación máxima de un tramo (un año en horas; el servidor valida lo mismo). */
const MAX_HORAS_TRAMO = 8760;

interface TramoJson {
  horasMinimas: number;
  porcentaje: number;
}

function esTramos(valor: unknown): valor is TramoJson[] {
  return Array.isArray(valor) && valor.every((t) => typeof t === 'object' && t !== null);
}

/** Problemas de la política (vacía si es válida): sin horas repetidas y con un tramo desde 0. */
export function erroresTramos(tramos: readonly TramoJson[]): string[] {
  const errores: string[] = [];
  const horas = tramos.map((t) => t.horasMinimas);
  if (new Set(horas).size !== horas.length) errores.push('Hay tramos con las mismas horas.');
  if (!horas.includes(0)) errores.push('Debe haber un tramo desde 0 horas de anticipación.');
  return errores;
}
/** Reglas generales de reservas: etiqueta y rango (el servidor valida lo mismo). */
const REGLAS = {
  horas_vencimiento_pendiente: {
    etiqueta: 'Horas para confirmar una reserva pendiente',
    min: 1,
    max: 720,
  },
  max_reservas_activas: { etiqueta: 'Reservas activas por unidad en una zona', min: 1, max: 50 },
  horas_pago_externo: {
    etiqueta: 'Horas para que un externo pague una reserva aprobada',
    min: 1,
    max: 168,
  },
} as const;
type Regla = keyof typeof REGLAS;
const LISTA_REGLAS = Object.keys(REGLAS) as Regla[];

interface ZonaJson {
  nombre: string;
  descripcion: string | null;
  capacidad: number;
  valorAlquiler: number;
  requiereAprobacion: boolean;
  bloquearSiEnMora: boolean;
  horarioApertura: string;
  horarioCierre: string;
  maxHoras: number;
  anticipacionDias: number;
  activa: boolean;
  esencial: boolean;
  alquilerExternos: boolean;
  valorExternos: number;
}

function esZona(valor: unknown): valor is ZonaJson {
  return typeof valor === 'object' && valor !== null && 'horarioApertura' in valor;
}

/**
 * Reglas generales de reservas (vencimiento de las pendientes y tope de reservas activas por
 * unidad) y zonas comunes reservables: horario, capacidad, alquiler, aprobación, bloqueo por mora y si la
 * zona es esencial (una esencial nunca se restringe por mora ni por sanción).
 */
@Component({
  selector: 'tc-seccion-zonas',
  imports: [
    CampoPesos,
    MatTimepickerModule,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <form
      [formGroup]="formulario"
      (ngSubmit)="proponer()"
      class="flex max-w-4xl flex-col gap-2 pt-4"
    >
      <p class="m-0 text-sm">
        Una zona con valor de alquiler o que requiere aprobación deja la reserva pendiente hasta que
        la administración la confirma. Bloquear por mora impide reservar a las unidades con saldo
        vencido. Una zona esencial no se bloquea por mora ni se restringe por una sanción de
        convivencia (Ley 675, art. 59, num. 3). Una zona que se alquila a externos aparece en la
        página pública del conjunto: quien no vive aquí la pide, la administración la aprueba y la
        persona paga en línea con Wompi o con la llave Bre-B.
      </p>
      <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
        @for (regla of reglas; track regla) {
          <mat-form-field>
            <mat-label>{{ etiquetaRegla(regla) }}</mat-label>
            <input
              matInput
              type="number"
              [formControlName]="regla"
              [min]="rango(regla).min"
              [max]="rango(regla).max"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
      </div>
      <p class="m-0 text-sm">
        Una reserva pendiente de pago o de aprobación se cancela sola al pasar ese plazo (o al
        llegar su hora de inicio). El tope cuenta las reservas pendientes y confirmadas que la
        unidad aún no ha usado en una misma zona.
      </p>
      @if (tramos.length > 0) {
        <fieldset class="rounded-lg border border-solid p-3">
          <legend class="px-1">Devolución al cancelar una reserva pagada</legend>
          <p class="m-0 mb-2 text-sm">
            Se devuelve el porcentaje del tramo con más horas que alcance la anticipación de la
            cancelación respecto al inicio de la reserva. Debe haber un tramo desde 0 horas. Si
            cancela la administración, se devuelve todo el alquiler.
          </p>
          <div formArrayName="tramos" class="flex flex-col">
            @for (tramo of tramos.controls; track tramo; let i = $index) {
              <div [formGroupName]="i" class="flex flex-wrap gap-x-3">
                <mat-form-field class="min-w-0 flex-1">
                  <mat-label>Desde (horas de anticipación)</mat-label>
                  <input
                    matInput
                    type="number"
                    formControlName="horasMinimas"
                    min="0"
                    [max]="maxHorasTramo"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field class="min-w-0 flex-1">
                  <mat-label>Porcentaje que se devuelve</mat-label>
                  <input matInput type="number" formControlName="porcentaje" min="0" max="100" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                @if (tramos.enabled && tramos.length > 1) {
                  <button mat-button type="button" (click)="quitarTramo(i)">Quitar</button>
                }
              </div>
            }
          </div>
          @if (tramos.enabled) {
            <button mat-stroked-button type="button" (click)="agregarTramo()">
              <mat-icon>add</mat-icon>
              Agregar tramo
            </button>
          }
        </fieldset>
      }
      <div formArrayName="zonas" class="flex flex-col gap-3">
        @for (grupo of zonas.controls; track grupo; let i = $index) {
          <fieldset [formGroupName]="i" class="rounded-lg border border-solid p-3">
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
              <mat-form-field>
                <mat-label>Nombre</mat-label>
                <input matInput formControlName="nombre" maxlength="100" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Descripción y reglas de uso</mat-label>
                <input matInput formControlName="descripcion" maxlength="1000" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <div class="grid grid-cols-2 gap-x-3 sm:grid-cols-4">
              <mat-form-field>
                <mat-label>Abre</mat-label>
                <input matInput [matTimepicker]="selectorHora1" formControlName="horarioApertura" />
                <mat-timepicker-toggle
                  matIconSuffix
                  [for]="selectorHora1"
                  aria-label="Elegir la hora"
                />
                <mat-timepicker #selectorHora1 interval="30m" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Cierra</mat-label>
                <input matInput [matTimepicker]="selectorHora2" formControlName="horarioCierre" />
                <mat-timepicker-toggle
                  matIconSuffix
                  [for]="selectorHora2"
                  aria-label="Elegir la hora"
                />
                <mat-timepicker #selectorHora2 interval="30m" />
                @if (cierraAlDiaSiguiente(grupo.value)) {
                  <mat-hint>Del día siguiente</mat-hint>
                }
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Máximo de horas</mat-label>
                <input matInput type="number" formControlName="maxHoras" min="1" max="24" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Días de anticipación</mat-label>
                <input
                  matInput
                  type="number"
                  formControlName="anticipacionDias"
                  min="1"
                  max="365"
                />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Capacidad (personas)</mat-label>
                <input matInput type="number" formControlName="capacidad" min="1" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Valor del alquiler</mat-label>
                <span matTextPrefix>$&nbsp;</span>
                <input tcPesos matInput formControlName="valorAlquiler" min="0" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              @if (grupo.controls.alquilerExternos.value) {
                <mat-form-field>
                  <mat-label>Valor para externos</mat-label>
                  <span matTextPrefix>$&nbsp;</span>
                  <input tcPesos matInput formControlName="valorExternos" min="0" />
                  <mat-hint>Por franja; 0 si no se cobra</mat-hint>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
            </div>
            <div class="flex flex-wrap items-center gap-x-4">
              <mat-checkbox formControlName="requiereAprobacion">Requiere aprobación</mat-checkbox>
              <mat-checkbox formControlName="bloquearSiEnMora"
                >Bloquear si la unidad está en mora</mat-checkbox
              >
              <mat-checkbox formControlName="esencial">Zona esencial</mat-checkbox>
              <mat-checkbox formControlName="alquilerExternos">Se alquila a externos</mat-checkbox>
              @if (grupo.controls.id.value) {
                <mat-checkbox formControlName="activa">Activa</mat-checkbox>
              } @else if (!soloLectura()) {
                <button mat-button type="button" (click)="zonas.removeAt(i)">Quitar</button>
              }
            </div>
          </fieldset>
        } @empty {
          <p class="m-0">Aún no hay zonas comunes configuradas.</p>
        }
      </div>
      @if (!soloLectura()) {
        <div>
          <button mat-stroked-button type="button" (click)="agregar()">
            <mat-icon>add</mat-icon>
            Agregar zona
          </button>
        </div>
      }
      @if (pendientes().size > 0) {
        <p class="m-0 text-sm">
          Hay solicitudes pendientes para algunas zonas; no se pueden editar todavía.
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div>
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
        </div>
      }
    </form>
  `,
})
export class SeccionZonas {
  /** Un cierre menor o igual que la apertura es del día siguiente (un salón de 6:00 a 3:00). */
  protected cierraAlDiaSiguiente(z: { horarioApertura?: string; horarioCierre?: string }): boolean {
    return !!z.horarioApertura && !!z.horarioCierre && z.horarioCierre <= z.horarioApertura;
  }

  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly reglas = LISTA_REGLAS;
  protected readonly formulario = this.fb.group({
    horas_vencimiento_pendiente: [
      48,
      [Validators.required, Validators.min(1), Validators.max(720)],
    ],
    max_reservas_activas: [2, [Validators.required, Validators.min(1), Validators.max(50)]],
    horas_pago_externo: [24, [Validators.required, Validators.min(1), Validators.max(168)]],
    tramos: this.fb.array<ReturnType<SeccionZonas['tramo']>>([]),
    zonas: this.fb.array<ReturnType<SeccionZonas['grupo']>>([]),
  });
  protected readonly maxHorasTramo = MAX_HORAS_TRAMO;

  protected get tramos(): FormArray<ReturnType<SeccionZonas['tramo']>> {
    return this.formulario.controls.tramos;
  }

  private tramo(t: TramoJson) {
    return this.fb.group({
      horasMinimas: [
        t.horasMinimas,
        [Validators.required, Validators.min(0), Validators.max(MAX_HORAS_TRAMO)],
      ],
      porcentaje: [t.porcentaje, [Validators.required, Validators.min(0), Validators.max(100)]],
    });
  }

  protected agregarTramo(): void {
    this.tramos.push(this.tramo({ horasMinimas: 24, porcentaje: 100 }));
  }

  protected quitarTramo(indice: number): void {
    this.tramos.removeAt(indice);
  }

  /** Tramos del formulario ordenados por horas, como los guarda el servidor. */
  private valorTramos(): TramoJson[] {
    return this.tramos
      .getRawValue()
      .map((t) => ({ horasMinimas: Number(t.horasMinimas), porcentaje: Number(t.porcentaje) }))
      .sort((a, b) => a.horasMinimas - b.horasMinimas);
  }

  protected etiquetaRegla(regla: Regla): string {
    return REGLAS[regla].etiqueta;
  }

  protected rango(regla: Regla): { min: number; max: number } {
    return REGLAS[regla];
  }

  protected get zonas(): FormArray<ReturnType<SeccionZonas['grupo']>> {
    return this.formulario.controls.zonas;
  }

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () =>
      this.configuracion().secciones.find((s) => s.seccion === 'ZONAS_COMUNES')?.parametros ?? [],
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

  private grupo(id: string | null, z: ZonaJson) {
    return this.fb.group({
      id: [id],
      nombre: [z.nombre, [Validators.required, Validators.maxLength(100)]],
      descripcion: [z.descripcion ?? '', Validators.maxLength(1000)],
      capacidad: [z.capacidad, [Validators.required, Validators.min(1), Validators.max(5000)]],
      valorAlquiler: [z.valorAlquiler, [Validators.required, Validators.min(0)]],
      requiereAprobacion: [z.requiereAprobacion],
      bloquearSiEnMora: [z.bloquearSiEnMora],
      horarioApertura: [z.horarioApertura, Validators.required],
      horarioCierre: [z.horarioCierre, Validators.required],
      maxHoras: [z.maxHoras, [Validators.required, Validators.min(1), Validators.max(24)]],
      anticipacionDias: [
        z.anticipacionDias,
        [Validators.required, Validators.min(1), Validators.max(365)],
      ],
      activa: [z.activa],
      esencial: [z.esencial ?? false],
      alquilerExternos: [z.alquilerExternos ?? false],
      valorExternos: [z.valorExternos ?? 0, [Validators.required, Validators.min(0)]],
    });
  }

  /**
   * Una zona esencial nunca se restringe (ni por mora ni por una sanción de convivencia) y no se
   * alquila a externos.
   */
  private atarEsencial(grupo: ReturnType<SeccionZonas['grupo']>): void {
    const { esencial, bloquearSiEnMora, alquilerExternos } = grupo.controls;
    const aplicar = (marcada: boolean): void => {
      for (const control of [bloquearSiEnMora, alquilerExternos]) {
        if (marcada) {
          control.setValue(false);
          control.disable({ emitEvent: false });
        } else if (esencial.enabled) {
          control.enable({ emitEvent: false });
        }
      }
    };
    aplicar(esencial.value);
    esencial.valueChanges.subscribe(aplicar);
  }

  private cargar(): void {
    this.zonas.clear();
    this.tramos.clear();
    const bloqueada = this.soloLectura() || this.configuracion().solicitudOperacion !== null;
    const valores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    for (const regla of LISTA_REGLAS) {
      const control = this.formulario.controls[regla];
      const valor = valores.get(`${PREFIJO}${regla}`);
      if (valor !== undefined) control.setValue(Number(valor));
      if (bloqueada || this.pendientes().has(`${PREFIJO}${regla}`)) control.disable();
      else control.enable();
    }
    const tramos = valores.get(TRAMOS);
    for (const t of esTramos(tramos) ? tramos : []) this.tramos.push(this.tramo(t));
    if (bloqueada || this.pendientes().has(TRAMOS) || !esTramos(tramos)) this.tramos.disable();
    else this.tramos.enable();
    for (const p of this.parametros()) {
      if (!p.parametro.startsWith(ZONA) || !esZona(p.valor)) continue;
      const grupo = this.grupo(p.parametro.slice(ZONA.length), p.valor);
      if (bloqueada || p.pendiente) grupo.disable();
      else this.atarEsencial(grupo);
      this.zonas.push(grupo);
    }
  }

  protected agregar(): void {
    const grupo = this.grupo(null, {
      nombre: '',
      descripcion: null,
      capacidad: 1,
      valorAlquiler: 0,
      requiereAprobacion: false,
      bloquearSiEnMora: false,
      horarioApertura: '',
      horarioCierre: '',
      maxHoras: 1,
      anticipacionDias: 1,
      activa: true,
      esencial: false,
      alquilerExternos: false,
      valorExternos: 0,
    });
    this.atarEsencial(grupo);
    this.zonas.push(grupo);
  }

  private cambios(): CambioPropuesto[] {
    const anteriores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    const cambios: CambioPropuesto[] = [];
    for (const regla of LISTA_REGLAS) {
      const control = this.formulario.controls[regla];
      const parametro = `${PREFIJO}${regla}`;
      const anterior = anteriores.get(parametro);
      if (control.enabled && anterior !== undefined && Number(control.value) !== anterior) {
        cambios.push({ parametro, valor: Number(control.value) });
      }
    }
    const anteriorTramos = anteriores.get(TRAMOS);
    if (this.tramos.enabled && anteriorTramos !== undefined) {
      const tramos = this.valorTramos();
      if (JSON.stringify(tramos) !== JSON.stringify(anteriorTramos)) {
        cambios.push({
          parametro: TRAMOS,
          valor: tramos as unknown as CambioPropuesto['valor'],
        });
      }
    }
    const usadas = new Set<string>();
    for (const grupo of this.zonas.controls) {
      if (grupo.disabled) continue;
      const { id, ...v } = grupo.getRawValue();
      const valor: ZonaJson = {
        ...v,
        nombre: v.nombre.trim(),
        descripcion: v.descripcion.trim() || null,
        capacidad: Number(v.capacidad),
        valorAlquiler: Number(v.valorAlquiler),
        maxHoras: Number(v.maxHoras),
        anticipacionDias: Number(v.anticipacionDias),
        valorExternos: Number(v.valorExternos),
      };
      if (id) {
        if (JSON.stringify(valor) !== JSON.stringify(anteriores.get(`${ZONA}${id}`))) {
          cambios.push({
            parametro: `${ZONA}${id}`,
            valor: valor as unknown as CambioPropuesto['valor'],
          });
        }
      } else {
        const clave = claveConcepto(valor.nombre, usadas);
        usadas.add(clave);
        cambios.push({
          parametro: `${ZONA_NUEVA}${clave}`,
          valor: valor as unknown as CambioPropuesto['valor'],
        });
      }
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    if (this.tramos.enabled) {
      if (this.tramos.invalid) {
        this.tramos.markAllAsTouched();
        this.error.set('Revisa los tramos de devolución.');
        return;
      }
      const errores = erroresTramos(this.valorTramos());
      if (errores.length > 0) {
        this.error.set(errores.join(' '));
        return;
      }
    }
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
