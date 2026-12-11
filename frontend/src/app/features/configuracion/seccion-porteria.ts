import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { MatTimepickerModule } from '@angular/material/timepicker';

const PREFIJO = 'porteria.';
/** Días ISO: 1 = lunes … 7 = domingo. */
const DIAS = [
  { valor: 1, texto: 'Lun' },
  { valor: 2, texto: 'Mar' },
  { valor: 3, texto: 'Mié' },
  { valor: 4, texto: 'Jue' },
  { valor: 5, texto: 'Vie' },
  { valor: 6, texto: 'Sáb' },
  { valor: 7, texto: 'Dom' },
] as const;

type Campo =
  | 'minutos_espera_aprobacion'
  | 'meses_retencion_visitantes'
  | 'trasteo_requiere_aprobacion'
  | 'trasteo_dias'
  | 'trasteo_hora_inicio'
  | 'trasteo_hora_fin'
  | 'dias_recordatorio_correspondencia'
  | 'horas_max_duracion_visita'
  | 'dias_max_antelacion_visita';

/** Portería: tiempo de espera de aprobación, retención de datos y reglas de trasteos. */
@Component({
  selector: 'tc-seccion-porteria',
  imports: [
    MatTimepickerModule,
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <form
      [formGroup]="formulario"
      (ngSubmit)="proponer()"
      class="flex max-w-xl flex-col gap-1 pt-4"
    >
      <mat-form-field>
        <mat-label>{{ etiqueta('minutos_espera_aprobacion') }}</mat-label>
        <input matInput type="number" formControlName="minutos_espera_aprobacion" />
        <mat-hint
          >Si el residente no responde en este tiempo, la portería aplica el protocolo del
          conjunto.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('meses_retencion_visitantes') }}</mat-label>
        <input matInput type="number" formControlName="meses_retencion_visitantes" />
        <mat-hint
          >Después de este plazo se anonimizan el nombre, el documento y el teléfono de los
          visitantes.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('dias_recordatorio_correspondencia') }}</mat-label>
        <input matInput type="number" formControlName="dias_recordatorio_correspondencia" />
        <mat-hint
          >Se le recuerda al hogar lo que sigue sin recoger, y se repite cada tantos días.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('horas_max_duracion_visita') }}</mat-label>
        <input matInput type="number" formControlName="horas_max_duracion_visita" />
        <mat-hint>Una visita que registra el residente no puede durar más de estas horas.</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('dias_max_antelacion_visita') }}</mat-label>
        <input matInput type="number" formControlName="dias_max_antelacion_visita" />
        <mat-hint>Las visitas se registran como máximo con estos días de anticipación.</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>

      <h3 class="mt-4 text-base">Trasteos</h3>
      <mat-checkbox formControlName="trasteo_requiere_aprobacion">{{
        etiqueta('trasteo_requiere_aprobacion')
      }}</mat-checkbox>
      <p class="mb-1 mt-3 text-sm">{{ etiqueta('trasteo_dias') }}</p>
      <mat-button-toggle-group
        multiple
        formControlName="trasteo_dias"
        aria-label="Días permitidos para trasteos"
      >
        @for (d of dias; track d.valor) {
          <mat-button-toggle [value]="d.valor">{{ d.texto }}</mat-button-toggle>
        }
      </mat-button-toggle-group>
      <div class="mt-3 flex gap-3">
        <mat-form-field class="flex-1">
          <mat-label>{{ etiqueta('trasteo_hora_inicio') }}</mat-label>
          <input matInput [matTimepicker]="selectorHora1" formControlName="trasteo_hora_inicio" />
          <mat-timepicker-toggle matIconSuffix [for]="selectorHora1" aria-label="Elegir la hora" />
          <mat-timepicker #selectorHora1 interval="30m" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>{{ etiqueta('trasteo_hora_fin') }}</mat-label>
          <input matInput [matTimepicker]="selectorHora2" formControlName="trasteo_hora_fin" />
          <mat-timepicker-toggle matIconSuffix [for]="selectorHora2" aria-label="Elegir la hora" />
          <mat-timepicker #selectorHora2 interval="30m" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      @if (sinHorario()) {
        <p class="tc-aviso m-0">
          {{
            soloLectura()
              ? 'La administración aún no define días y horario de trasteos; mientras tanto los residentes no pueden solicitarlos.'
              : 'Mientras no definas días y horario, los residentes no pueden solicitar trasteos.'
          }}
        </p>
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
export class SeccionPorteria {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly dias = DIAS;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    minutos_espera_aprobacion: [0, [Validators.required, Validators.min(1)]],
    meses_retencion_visitantes: [0, [Validators.required, Validators.min(1)]],
    trasteo_requiere_aprobacion: [false],
    trasteo_dias: [[] as number[]],
    trasteo_hora_inicio: [''],
    trasteo_hora_fin: [''],
    dias_recordatorio_correspondencia: [
      0,
      [Validators.required, Validators.min(0), Validators.max(30)],
    ],
    horas_max_duracion_visita: [0, [Validators.required, Validators.min(1), Validators.max(720)]],
    dias_max_antelacion_visita: [0, [Validators.required, Validators.min(1), Validators.max(365)]],
  });

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'PORTERIA')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () =>
      new Set(
        this.parametros()
          .filter((p) => p.pendiente)
          .map((p) => p.parametro.replace(PREFIJO, '')),
      ),
  );
  protected readonly sinHorario = computed(() => {
    const valores = new Map(
      this.parametros().map((p) => [p.parametro.replace(PREFIJO, ''), p.valor]),
    );
    const dias = valores.get('trasteo_dias');
    return !Array.isArray(dias) || dias.length === 0 || !valores.get('trasteo_hora_inicio');
  });

  constructor() {
    effect(() => {
      for (const p of this.parametros()) {
        const campo = p.parametro.replace(PREFIJO, '') as Campo;
        const control = this.formulario.controls[campo];
        // Parámetros de la sección que se editan en otra pestaña (p. ej. parqueaderos).
        if (!control) continue;
        control.setValue(this.aFormulario(campo, p.valor) as never);
        if (this.soloLectura() || p.pendiente || this.configuracion().solicitudOperacion)
          control.disable();
        else control.enable();
      }
    });
  }

  protected etiqueta(campo: Campo): string {
    return this.parametros().find((p) => p.parametro === `${PREFIJO}${campo}`)?.etiqueta ?? campo;
  }

  private aFormulario(campo: Campo, valor: unknown): unknown {
    switch (campo) {
      case 'trasteo_dias':
        return Array.isArray(valor) ? valor.map(Number) : [];
      case 'trasteo_requiere_aprobacion':
        return valor === true;
      case 'trasteo_hora_inicio':
      case 'trasteo_hora_fin':
        return typeof valor === 'string' ? valor : '';
      default:
        return typeof valor === 'number' ? valor : 0;
    }
  }

  private aApi(campo: Campo, valor: unknown): unknown {
    if (campo === 'trasteo_dias') return [...(valor as number[])].sort((a, b) => a - b);
    if (campo === 'trasteo_hora_inicio' || campo === 'trasteo_hora_fin')
      return valor === '' ? null : valor;
    return valor;
  }

  protected async proponer(): Promise<void> {
    const cambios: CambioPropuesto[] = [];
    for (const p of this.parametros()) {
      const campo = p.parametro.replace(PREFIJO, '') as Campo;
      const control = this.formulario.controls[campo];
      if (!control || control.disabled) continue;
      const nuevo = this.aApi(campo, control.value);
      const anterior = this.aApi(campo, this.aFormulario(campo, p.valor));
      if (JSON.stringify(nuevo) !== JSON.stringify(anterior)) {
        cambios.push({ parametro: p.parametro, valor: nuevo as CambioPropuesto['valor'] });
      }
    }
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
