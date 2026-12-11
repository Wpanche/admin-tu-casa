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
import type {
  CambioPropuesto,
  Configuracion,
  OrganoDecisor,
  Solicitud,
} from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ORGANO } from '../../shared/etiquetas';
import { claveConcepto } from './seccion-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoPesos } from '../../shared/campo-pesos';

const PREFIJO = 'convivencia.';
const CONDUCTA = 'convivencia.conducta.';
const CONDUCTA_NUEVA = 'convivencia.conducta.nueva.';
const PLAZOS = ['dias_descargos', 'dias_recurso'] as const;
type Plazo = (typeof PLAZOS)[number];

interface ConductaJson {
  nombre: string;
  articulo: string;
  organoDecisor: OrganoDecisor;
  valorMulta: number;
  activa: boolean;
  diasRestriccion: number;
}

function esConducta(valor: unknown): valor is ConductaJson {
  return typeof valor === 'object' && valor !== null && 'organoDecisor' in valor;
}

/** Convivencia: plazos del debido proceso y conductas sancionables del reglamento. */
@Component({
  selector: 'tc-seccion-convivencia',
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
      class="flex max-w-4xl flex-col gap-2 pt-4"
    >
      <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
        @for (plazo of plazos; track plazo) {
          <mat-form-field>
            <mat-label>{{ etiqueta(plazo) }}</mat-label>
            <input matInput type="number" [formControlName]="plazo" min="1" max="30" />
          </mat-form-field>
        }
      </div>
      <p class="m-0 text-sm">
        Los días hábiles cuentan de lunes a viernes. La multa nunca supera dos veces la cuota
        ordinaria mensual de la unidad (Ley 675, art. 59): si la conducta tiene un valor mayor, la
        decisión la ajusta al tope. La restricción impide a la unidad reservar zonas comunes no
        esenciales durante esos días, contados desde que la sanción queda en firme (art. 59, num.
        3); 0 significa sin restricción.
      </p>
      <h3 class="mt-2 text-base">Conductas sancionables</h3>
      <div formArrayName="conductas" class="flex flex-col gap-2">
        @for (grupo of conductas.controls; track grupo; let i = $index) {
          <div
            [formGroupName]="i"
            class="grid grid-cols-1 items-center gap-x-3 rounded-lg border border-solid p-2 sm:grid-cols-[2fr_1fr_1.2fr_1fr_1fr_auto]"
          >
            <mat-form-field>
              <mat-label>Conducta</mat-label>
              <input matInput formControlName="nombre" maxlength="200" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Artículo del reglamento</mat-label>
              <input matInput formControlName="articulo" maxlength="80" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Decide</mat-label>
              <mat-select formControlName="organoDecisor">
                @for (o of organos; track o[0]) {
                  <mat-option [value]="o[0]">{{ o[1] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Multa</mat-label>
              <span matTextPrefix>$&nbsp;</span>
              <input tcPesos matInput formControlName="valorMulta" min="0" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Restricción (días)</mat-label>
              <input matInput type="number" formControlName="diasRestriccion" min="0" max="365" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            @if (grupo.controls.id.value) {
              <mat-checkbox formControlName="activa">Activa</mat-checkbox>
            } @else if (!soloLectura()) {
              <button mat-button type="button" (click)="conductas.removeAt(i)">Quitar</button>
            }
          </div>
        } @empty {
          <p class="m-0">
            Aún no hay conductas configuradas; sin ellas no se pueden abrir procesos.
          </p>
        }
      </div>
      @if (!soloLectura()) {
        <div>
          <button mat-stroked-button type="button" (click)="agregar()">
            <mat-icon>add</mat-icon>
            Agregar conducta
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
        <div>
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
        </div>
      }
    </form>
  `,
})
export class SeccionConvivencia {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly plazos = PLAZOS;
  protected readonly organos = Object.entries(NOMBRE_ORGANO) as [OrganoDecisor, string][];
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = this.fb.group({
    dias_descargos: [1, [Validators.required, Validators.min(1), Validators.max(30)]],
    dias_recurso: [1, [Validators.required, Validators.min(1), Validators.max(30)]],
    conductas: this.fb.array<ReturnType<SeccionConvivencia['grupo']>>([]),
  });

  protected get conductas(): FormArray<ReturnType<SeccionConvivencia['grupo']>> {
    return this.formulario.controls.conductas;
  }

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'CONVIVENCIA')?.parametros ?? [],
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

  private grupo(id: string | null, c: ConductaJson) {
    return this.fb.group({
      id: [id],
      nombre: [c.nombre, [Validators.required, Validators.maxLength(200)]],
      articulo: [c.articulo, [Validators.required, Validators.maxLength(80)]],
      organoDecisor: [c.organoDecisor, Validators.required],
      valorMulta: [c.valorMulta, [Validators.required, Validators.min(0)]],
      activa: [c.activa],
      diasRestriccion: [
        c.diasRestriccion ?? 0,
        [Validators.required, Validators.min(0), Validators.max(365)],
      ],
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
    for (const plazo of PLAZOS) {
      const control = this.formulario.controls[plazo];
      control.setValue(Number(valores.get(`${PREFIJO}${plazo}`) ?? 1));
      if (this.bloqueado(`${PREFIJO}${plazo}`)) control.disable();
      else control.enable();
    }
    this.conductas.clear();
    for (const p of this.parametros()) {
      if (!p.parametro.startsWith(CONDUCTA) || !esConducta(p.valor)) continue;
      const grupo = this.grupo(p.parametro.slice(CONDUCTA.length), p.valor);
      if (this.bloqueado(p.parametro)) grupo.disable();
      this.conductas.push(grupo);
    }
  }

  protected etiqueta(plazo: Plazo): string {
    return this.parametros().find((p) => p.parametro === `${PREFIJO}${plazo}`)?.etiqueta ?? plazo;
  }

  protected agregar(): void {
    this.conductas.push(
      this.grupo(null, {
        nombre: '',
        articulo: '',
        organoDecisor: 'CONSEJO',
        valorMulta: 0,
        activa: true,
        diasRestriccion: 0,
      }),
    );
  }

  private cambios(): CambioPropuesto[] {
    const anteriores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    const cambios: CambioPropuesto[] = [];
    for (const plazo of PLAZOS) {
      const control = this.formulario.controls[plazo];
      const parametro = `${PREFIJO}${plazo}`;
      if (control.enabled && Number(control.value) !== anteriores.get(parametro)) {
        cambios.push({ parametro, valor: Number(control.value) });
      }
    }
    const usadas = new Set<string>();
    for (const grupo of this.conductas.controls) {
      if (grupo.disabled) continue;
      const { id, ...v } = grupo.getRawValue();
      const valor = {
        ...v,
        nombre: v.nombre.trim(),
        articulo: v.articulo.trim(),
        valorMulta: Number(v.valorMulta),
        diasRestriccion: Number(v.diasRestriccion),
      };
      if (id) {
        if (JSON.stringify(valor) !== JSON.stringify(anteriores.get(`${CONDUCTA}${id}`))) {
          cambios.push({ parametro: `${CONDUCTA}${id}`, valor });
        }
      } else {
        const clave = claveConcepto(valor.nombre, usadas);
        usadas.add(clave);
        cambios.push({ parametro: `${CONDUCTA_NUEVA}${clave}`, valor });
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
