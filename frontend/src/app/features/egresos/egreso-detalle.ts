import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import type {
  DecisionVoto,
  DetalleEgreso,
  EstadoEgreso,
  MovimientoBancario,
} from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos } from '../cartera/formato-cartera';
import {
  NOMBRE_DECISION,
  NOMBRE_ESTADO_EGRESO,
  NOMBRE_MEDIO_PAGO_EGRESO,
} from '../transparencia/etiquetas-transparencia';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

const ANULABLES: ReadonlySet<EstadoEgreso> = new Set([
  'BORRADOR',
  'PENDIENTE_APROBACION',
  'APROBADO',
  'RECHAZADO',
]);

/** Detalle de un egreso: soporte, votación del consejo, pago y débito bancario. */
@Component({
  selector: 'tc-egreso-detalle',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <p><a routerLink="/egresos">← Egresos</a></p>
    @if (cargando() && !detalle()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (detalle(); as d) {
      @let e = d.egreso;
      <h1 class="text-2xl">Egreso {{ e.anio }}-{{ e.numero }}</h1>
      <dl class="grid max-w-4xl grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
        <div>
          <dt class="text-sm">Estado</dt>
          <dd class="m-0">{{ estados[e.estado] }}</dd>
        </div>
        <div>
          <dt class="text-sm">Valor</dt>
          <dd class="m-0">{{ pesos(e.valor) }}</dd>
        </div>
        <div>
          <dt class="text-sm">Proveedor</dt>
          <dd class="m-0">{{ e.proveedorNombre }} · NIT {{ e.proveedorNit }}</dd>
        </div>
        <div>
          <dt class="text-sm">Categoría</dt>
          <dd class="m-0">{{ e.categoriaNombre }}</dd>
        </div>
        <div>
          <dt class="text-sm">Fecha</dt>
          <dd class="m-0">{{ e.fecha | date: 'dd/MM/yyyy' }}</dd>
        </div>
        <div>
          <dt class="text-sm">Medio de pago</dt>
          <dd class="m-0">{{ medios[e.medioPago] }}</dd>
        </div>
        <div class="sm:col-span-2">
          <dt class="text-sm">Descripción</dt>
          <dd class="m-0">{{ e.descripcion }}</dd>
        </div>
        @if (e.reglaAprobacion) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Regla de aprobación</dt>
            <dd class="m-0">
              {{
                e.reglaAprobacion === 'UNANIMIDAD'
                  ? 'Unanimidad del consejo'
                  : 'Mayoría del consejo'
              }}
              @if (e.valorAcumulado !== null) {
                (acumulado con el proveedor en 30 días: {{ pesos(e.valorAcumulado) }})
              }
            </dd>
          </div>
        }
        @if (e.urgente) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Pago urgente</dt>
            <dd class="m-0">{{ e.motivoUrgencia }}</dd>
          </div>
        }
        @if (e.fechaPago) {
          <div>
            <dt class="text-sm">Pagado</dt>
            <dd class="m-0">{{ e.fechaPago | date: 'dd/MM/yyyy' }}</dd>
          </div>
          @if (e.retenciones > 0) {
            <div>
              <dt class="text-sm">Retenciones</dt>
              <dd class="m-0">
                {{ pesos(e.retenciones) }} (neto pagado: {{ pesos(e.valor - e.retenciones) }})
              </dd>
            </div>
          }
          <div>
            <dt class="text-sm">Débito bancario</dt>
            <dd class="m-0">{{ e.movimientoBancarioId ? 'Ligado al extracto' : 'Sin ligar' }}</dd>
          </div>
        }
        @if (e.motivoAnulacion) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Motivo de anulación</dt>
            <dd class="m-0">{{ e.motivoAnulacion }}</dd>
          </div>
        }
        <div class="sm:col-span-2">
          <dt class="text-sm">Registrado</dt>
          <dd class="m-0">
            {{ e.registradoPorNombre }} · {{ e.registradoEn | date: 'dd/MM/yyyy HH:mm' }}
          </dd>
        </div>
      </dl>
      <div class="my-4 flex flex-wrap gap-2">
        <button mat-stroked-button type="button" (click)="descargar('soporte')">Ver soporte</button>
        @if (e.tieneComprobante) {
          <button mat-stroked-button type="button" (click)="descargar('comprobante')">
            Ver comprobante de pago
          </button>
        }
        @if (esAdmin() && e.estado === 'BORRADOR') {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="enviar()">
            Enviar al consejo
          </button>
        }
        @if (esAdmin() && anulable()) {
          <button mat-button type="button" [disabled]="ocupado()" (click)="anular()">Anular</button>
        }
      </div>

      @if (d.escrutinio; as s) {
        <section aria-labelledby="votacion" class="mb-6 max-w-3xl">
          <h2 id="votacion" class="text-lg">Votación del consejo</h2>
          <p>
            A favor: {{ s.aFavor }} · En contra: {{ s.enContra }} · Consejeros habilitados:
            {{ s.habilitados }}
          </p>
          <ul>
            @for (v of d.votos; track v.consejeroId) {
              <li>
                {{ v.consejeroNombre }}: {{ decisiones[v.decision] }} ({{
                  v.fecha | date: 'dd/MM/yyyy HH:mm'
                }})
                @if (v.comentario) {
                  — {{ v.comentario }}
                }
              </li>
            }
          </ul>
          @if (d.puedoVotar) {
            <div class="flex gap-2">
              <button
                mat-flat-button
                type="button"
                [disabled]="ocupado()"
                (click)="votar('APROBAR')"
              >
                Aprobar
              </button>
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="votar('RECHAZAR')"
              >
                Rechazar
              </button>
            </div>
          }
        </section>
      }

      @if (esAdmin() && (e.estado === 'APROBADO' || e.estado === 'BORRADOR')) {
        <section aria-labelledby="pago" class="mb-6 max-w-3xl">
          <h2 id="pago" class="text-lg">
            {{ e.estado === 'APROBADO' ? 'Registrar el pago' : 'Pago urgente' }}
          </h2>
          @if (e.estado === 'BORRADOR') {
            <p class="text-sm">
              Solo para emergencias: el pago se registra antes de la aprobación y el consejo debe
              ratificarlo después.
            </p>
          }
          <form [formGroup]="pago" (ngSubmit)="pagar()" class="flex flex-col gap-1">
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
              <mat-form-field>
                <mat-label>Fecha del pago</mat-label>
                <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaPago" />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
                <mat-datepicker #selectorFecha1 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Retenciones (opcional)</mat-label>
                <span matTextPrefix>$&nbsp;</span>
                <input tcPesos matInput min="0" formControlName="retenciones" />
                <mat-hint>El banco debita el valor menos las retenciones</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Débito del extracto (opcional)</mat-label>
                <mat-select formControlName="movimientoId">
                  <mat-option value="">Ligar después</mat-option>
                  @for (m of debitosDelValor(); track m.id) {
                    <mat-option [value]="m.id">{{ m.fecha }} · {{ m.descripcion }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            @if (e.estado === 'BORRADOR') {
              <mat-form-field>
                <mat-label>Motivo de la urgencia</mat-label>
                <textarea matInput formControlName="motivo" rows="2" maxlength="1000"></textarea>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            }
            <tc-campo-archivo
              etiqueta="Comprobante de pago"
              accept="application/pdf,image/jpeg,image/png"
              [obligatorio]="true"
              [(archivo)]="comprobante"
            />
            <div>
              <button mat-flat-button type="submit" [disabled]="!comprobante() || ocupado()">
                Registrar pago
              </button>
            </div>
          </form>
        </section>
      }

      @if (esAdmin() && e.fechaPago && !e.movimientoBancarioId && e.estado !== 'ANULADO') {
        <section aria-labelledby="debito" class="mb-6 max-w-3xl">
          <h2 id="debito" class="text-lg">Ligar el débito bancario</h2>
          @if (debitosDelValor().length === 0) {
            <p>
              No hay débitos sin ligar por {{ pesos(e.valor - e.retenciones) }} en los extractos
              cargados.
            </p>
          } @else {
            <div class="flex flex-wrap items-center gap-2">
              <mat-form-field subscriptSizing="dynamic" class="min-w-72">
                <mat-label>Débito</mat-label>
                <mat-select
                  [value]="debitoElegido()"
                  (selectionChange)="debitoElegido.set($event.value)"
                >
                  @for (m of debitosDelValor(); track m.id) {
                    <mat-option [value]="m.id">{{ m.fecha }} · {{ m.descripcion }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <button
                mat-flat-button
                type="button"
                [disabled]="!debitoElegido() || ocupado()"
                (click)="ligar()"
              >
                Ligar
              </button>
            </div>
          }
        </section>
      }
    }
  `,
})
export class EgresoDetalle {
  readonly egresoId = input.required<string>();

  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly estados = NOMBRE_ESTADO_EGRESO;
  protected readonly medios = NOMBRE_MEDIO_PAGO_EGRESO;
  protected readonly decisiones = NOMBRE_DECISION;
  protected readonly pesos = formatearPesos;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly detalle = signal<DetalleEgreso | null>(null);
  private readonly debitos = signal<MovimientoBancario[]>([]);
  /** Débitos por el neto del egreso: su valor menos las retenciones del pago (las ya
   * registradas o, antes de pagar, las que se escriben en el formulario). */
  protected readonly debitosDelValor = computed(() => {
    const e = this.detalle()?.egreso;
    if (!e) return [];
    const retenciones = e.fechaPago ? e.retenciones : Number(this.retencionesEscritas()) || 0;
    return this.debitos().filter((m) => m.valor === e.valor - retenciones);
  });
  protected readonly debitoElegido = signal<string | null>(null);
  protected readonly comprobante = signal<File | null>(null);
  protected readonly anulable = computed(() => {
    const e = this.detalle()?.egreso;
    return e !== undefined && ANULABLES.has(e.estado);
  });
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly pago = inject(NonNullableFormBuilder).group({
    fechaPago: [aFechaLocal(new Date()), Validators.required],
    movimientoId: [''],
    retenciones: [0, Validators.min(0)],
    motivo: [''],
  });
  protected readonly retencionesEscritas = toSignal(this.pago.controls.retenciones.valueChanges, {
    initialValue: 0,
  });

  constructor() {
    effect(() => {
      const id = this.egresoId();
      if (!this.sesion.conjuntoActivoId()) return;
      untracked(() => void this.cargar(id));
    });
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.ver(await this.api.detalleEgreso(id));
      if (this.esAdmin()) this.debitos.set(await this.api.debitosPendientes());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private ver(detalle: DetalleEgreso): void {
    this.detalle.set(detalle);
    const motivo = this.pago.controls.motivo;
    if (detalle.egreso.estado === 'BORRADOR') motivo.setValidators([Validators.required]);
    else motivo.clearValidators();
    motivo.updateValueAndValidity();
  }

  private async ejecutar(accion: () => Promise<DetalleEgreso>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      this.ver(await accion());
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected enviar(): Promise<void> {
    return this.ejecutar(
      () => this.api.enviarEgreso(this.egresoId()),
      'Egreso enviado al consejo.',
    );
  }

  protected async votar(decision: DecisionVoto): Promise<void> {
    const comentario = await pedirTexto(this.dialogo, {
      titulo: decision === 'APROBAR' ? 'Aprobar el egreso' : 'Rechazar el egreso',
      etiqueta: 'Comentario',
      accion: decision === 'APROBAR' ? 'Aprobar' : 'Rechazar',
      obligatorio: decision === 'RECHAZAR',
    });
    if (comentario === null) return;
    await this.ejecutar(
      () => this.api.votarEgreso(this.egresoId(), decision, comentario.trim() || null),
      'Voto registrado.',
    );
  }

  protected async anular(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Anular el egreso',
      etiqueta: 'Motivo de la anulación',
      accion: 'Anular',
    });
    if (motivo === null) return;
    await this.ejecutar(() => this.api.anularEgreso(this.egresoId(), motivo), 'Egreso anulado.');
  }

  protected async pagar(): Promise<void> {
    const comprobante = this.comprobante();
    const detalle = this.detalle();
    if (!comprobante || !detalle) return;
    const v = this.pago.getRawValue();
    const datos = {
      fechaPago: v.fechaPago,
      comprobante,
      movimientoId: v.movimientoId || null,
      retenciones: Number(v.retenciones) || null,
    };
    const urgente = detalle.egreso.estado === 'BORRADOR';
    await this.ejecutar(
      () =>
        urgente
          ? this.api.pagarUrgente(this.egresoId(), v.motivo.trim(), datos)
          : this.api.pagarEgreso(this.egresoId(), datos),
      urgente ? 'Pago urgente registrado; el consejo debe ratificarlo.' : 'Pago registrado.',
    );
  }

  protected ligar(): Promise<void> {
    const movimiento = this.debitoElegido();
    if (!movimiento) return Promise.resolve();
    return this.ejecutar(
      () => this.api.ligarDebito(this.egresoId(), movimiento),
      'Débito ligado al egreso.',
    );
  }

  protected async descargar(cual: 'soporte' | 'comprobante'): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.archivoEgreso(this.egresoId(), cual)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
