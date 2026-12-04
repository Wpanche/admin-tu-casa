import { DatePipe } from '@angular/common';
import { Component, effect, inject, signal, untracked } from '@angular/core';
import {
  FormsModule,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { FraudeApi } from '../../core/api/fraude-api';
import type { EstadoSenal, SenalRiesgo, SeveridadHallazgo } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_SEVERIDAD } from '../transparencia/etiquetas-transparencia';
import {
  NOMBRE_ESTADO_SENAL,
  NOMBRE_ORIGEN_SENAL,
  NOMBRE_SEVERIDAD_SENAL,
  NOMBRE_TIPO_SENAL,
} from './etiquetas-fraude';
import { VALIDACION } from '../../shared/validacion';

type Accion = 'descartar' | 'convertir';

/**
 * Bandeja de señales de riesgo del consejo, del auditor del mes y del revisor fiscal (solo con la
 * vigilancia antifraude encendida). Cada señal se toma, se descarta con motivo o se convierte en
 * hallazgo de auditoría; ninguna se borra. El administrador no la ve.
 */
@Component({
  selector: 'tc-senales',
  imports: [
    DatePipe,
    FormsModule,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Señales de riesgo</h1>
    <p class="max-w-3xl text-sm">
      Las encuentran las reglas, la estadística y la IA en las revisiones periódicas. Una señal no
      es una acusación: revísela con los soportes y descártela con un motivo o conviértala en
      hallazgo para que la administración responda. La IA solo alerta con evidencia: no sanciona
      ni bloquea pagos.
    </p>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <mat-form-field class="w-64">
      <mat-label>Estado</mat-label>
      <mat-select [ngModel]="filtro()" (ngModelChange)="filtrar($event)">
        <mat-option [value]="null">Todas</mat-option>
        @for (e of estados; track e[0]) {
          <mat-option [value]="e[0]">{{ e[1] }}</mat-option>
        }
      </mat-select>
    </mat-form-field>

    @for (s of senales(); track s.id) {
      <article class="tc-tarjeta mb-3 max-w-4xl" [attr.data-testid]="'senal-' + s.numero">
        <h2 class="m-0 text-base font-medium">
          {{ s.numero }}. {{ tipo[s.tipo] }}
          <span class="tc-pastilla" [class.tc-mal]="s.severidad === 'ALTA'">
            {{ severidad[s.severidad] }}
          </span>
        </h2>
        <p class="m-0 text-sm">
          {{ origen[s.origen] }} · confianza {{ porcentaje(s.confianza) }} · periodo
          {{ s.periodoDesde | date: 'dd/MM/yyyy' }} a {{ s.periodoHasta | date: 'dd/MM/yyyy' }} ·
          {{ estado[s.estado] }}
          @if (s.revisadaPorNombre) {
            ({{ s.revisadaPorNombre }}, {{ s.revisadaEn | date: 'dd/MM/yyyy HH:mm' }})
          }
        </p>
        <p class="my-2">{{ s.explicacion }}</p>
        <ul class="m-0 text-sm">
          @for (e of s.evidencias; track e.id) {
            <li>
              @if (e.tipo === 'EGRESO') {
                <a [routerLink]="['/egresos', e.id]">Ver egreso</a>
              } @else {
                {{ e.tipo }} <span class="font-mono">{{ e.id }}</span>
              }
            </li>
          }
        </ul>
        @if (s.motivoDescarte) {
          <p class="m-0 text-sm">Motivo del descarte: {{ s.motivoDescarte }}</p>
        }
        @if (s.hallazgoId) {
          <p class="m-0 text-sm">
            <a [routerLink]="['/control/hallazgos', s.hallazgoId]">Ver el hallazgo</a>
          </p>
        }
        @if (abierta(s)) {
          <div class="mt-2 flex flex-wrap gap-2">
            @if (s.estado === 'NUEVA') {
              <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="tomar(s)">
                Tomar en revisión
              </button>
            }
            <button mat-stroked-button type="button" (click)="abrir(s, 'descartar')">
              Descartar
            </button>
            <button mat-flat-button type="button" (click)="abrir(s, 'convertir')">
              Convertir en hallazgo
            </button>
          </div>
        }
        @if (seleccion()?.id === s.id && accion() === 'descartar') {
          <form [formGroup]="descarte" (ngSubmit)="descartar(s)" class="mt-2 flex flex-col">
            <mat-form-field>
              <mat-label>Motivo del descarte</mat-label>
              <textarea matInput formControlName="motivo" rows="2" maxlength="500"></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Confirmar descarte
              </button>
            </div>
          </form>
        }
        @if (seleccion()?.id === s.id && accion() === 'convertir') {
          <form [formGroup]="conversion" (ngSubmit)="convertir(s)" class="mt-2 flex flex-col">
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-[2fr_1fr]">
              <mat-form-field>
                <mat-label>Título del hallazgo</mat-label>
                <input matInput formControlName="titulo" maxlength="150" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Severidad</mat-label>
                <mat-select formControlName="severidad">
                  @for (v of severidades; track v[0]) {
                    <mat-option [value]="v[0]">{{ v[1] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-form-field>
              <mat-label>Descripción</mat-label>
              <textarea matInput formControlName="descripcion" rows="3" maxlength="5000"></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Crear hallazgo
              </button>
            </div>
          </form>
        }
      </article>
    } @empty {
      <p>No hay señales{{ filtro() ? ' en este estado' : '' }}.</p>
    }
  `,
})
export class Senales {
  private readonly api = inject(FraudeApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly tipo = NOMBRE_TIPO_SENAL;
  protected readonly origen = NOMBRE_ORIGEN_SENAL;
  protected readonly severidad = NOMBRE_SEVERIDAD_SENAL;
  protected readonly estado = NOMBRE_ESTADO_SENAL;
  protected readonly estados = Object.entries(NOMBRE_ESTADO_SENAL) as [EstadoSenal, string][];
  protected readonly severidades = Object.entries(NOMBRE_SEVERIDAD) as [
    SeveridadHallazgo,
    string,
  ][];
  protected readonly senales = signal<SenalRiesgo[]>([]);
  protected readonly filtro = signal<EstadoSenal | null>(null);
  protected readonly seleccion = signal<SenalRiesgo | null>(null);
  protected readonly accion = signal<Accion | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly descarte = this.fb.group({
    motivo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(500)]],
  });
  protected readonly conversion = this.fb.group({
    titulo: ['', [Validators.required, Validators.maxLength(150)]],
    severidad: ['OBSERVACION' as SeveridadHallazgo, Validators.required],
    descripcion: ['', [Validators.required, Validators.maxLength(5000)]],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  protected abierta(s: SenalRiesgo): boolean {
    return s.estado === 'NUEVA' || s.estado === 'EN_REVISION';
  }

  protected porcentaje(confianza: string): string {
    return `${Math.round(Number(confianza) * 100)} %`;
  }

  protected filtrar(estado: EstadoSenal | null): void {
    this.filtro.set(estado);
    void this.cargar();
  }

  protected abrir(s: SenalRiesgo, accion: Accion): void {
    this.seleccion.set(s);
    this.accion.set(accion);
    this.descarte.reset();
    this.conversion.reset({
      titulo: this.tipo[s.tipo],
      severidad: s.severidad === 'ALTA' ? 'ALERTA' : 'OBSERVACION',
      descripcion: s.explicacion,
    });
  }

  private async cargar(): Promise<void> {
    this.error.set('');
    try {
      this.senales.set(await this.api.senales(this.filtro()));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async ejecutar(trabajo: () => Promise<unknown>, aviso: string): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await trabajo();
      this.seleccion.set(null);
      this.accion.set(null);
      this.avisos.open(aviso, 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected tomar(s: SenalRiesgo): Promise<void> {
    return this.ejecutar(() => this.api.tomar(s.id), 'Señal en revisión');
  }

  protected descartar(s: SenalRiesgo): Promise<void> {
    const motivo = this.descarte.getRawValue().motivo.trim();
    return this.ejecutar(() => this.api.descartar(s.id, motivo), 'Señal descartada');
  }

  protected async convertir(s: SenalRiesgo): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const hallazgo = await this.api.convertir(s.id, this.conversion.getRawValue());
      this.avisos.open('Hallazgo creado', 'Cerrar', { duration: 4000 });
      await this.router.navigate(['/control/hallazgos', hallazgo.id]);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
