import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Acceso, MetodoValidacion, VisitaPorteria } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_VISITA, NOMBRE_METODO } from '../../shared/etiquetas';

export interface DatosDialogoVisita {
  readonly visita: VisitaPorteria;
  /** Cómo se encontró la autorización (QR, código, documento, unidad). */
  readonly metodo: MetodoValidacion;
}

/** Resultado: el ingreso registrado, o `llamar` si el guarda quiere llamar a la unidad. */
export type ResultadoDialogoVisita = Acceso | 'llamar' | undefined;

/** Cada cuánto se consulta la respuesta del residente mientras el visitante espera. */
const CONSULTA_MS = 3000;

/** Minutos antes de su franja en que un visitante con visita previa ya puede entrar (backend). */
const TOLERANCIA_LLEGADA_MIN = 30;

/**
 * Validación de una visita en portería: confirma el documento físico y registra el ingreso.
 * Para visitantes sin autorización previa muestra la espera de la respuesta del residente y,
 * si vence el tiempo, el registro por protocolo del conjunto.
 */
@Component({
  selector: 'tc-dialogo-visita',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
  ],
  template: `
    <h2 mat-dialog-title>{{ visita().nombreVisitante ?? 'Visitante' }}</h2>
    <mat-dialog-content>
      <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt class="font-medium">Unidad</dt>
        <dd class="m-0">{{ visita().unidadEtiqueta }}</dd>
        <dt class="font-medium">Documento</dt>
        <dd class="m-0 font-mono text-lg">{{ visita().documentoVisitante ?? '—' }}</dd>
        @if (visita().placaVehiculo) {
          <dt class="font-medium">Vehículo</dt>
          <dd class="m-0 font-mono">{{ visita().placaVehiculo }}</dd>
        }
        <dt class="font-medium">Autorizó</dt>
        <dd class="m-0">{{ visita().autorizadaPor }}</dd>
        <dt class="font-medium">Estado</dt>
        <dd class="m-0">{{ estados[visita().estado] }}</dd>
        <dt class="font-medium">Encontrada por</dt>
        <dd class="m-0">{{ metodos[datos.metodo] }}</dd>
      </dl>

      <p class="sr-only" role="status">{{ anuncio() }}</p>
      @switch (fase()) {
        @case ('ESPERANDO') {
          <div class="tc-alerta mt-4">
            <p class="m-0">
              Esperando la respuesta del residente · quedan
              <strong aria-live="off">{{ restante() }}</strong>.
            </p>
            <p class="m-0 text-sm">
              Se le avisó por notificación. También puedes llamar a la unidad.
            </p>
          </div>
        }
        @case ('PROTOCOLO') {
          <div class="tc-aviso mt-4">
            <p class="m-0">
              El residente no respondió a tiempo. Aplica el protocolo del conjunto (por ejemplo,
              citófono) y describe qué hiciste y quién autorizó.
            </p>
          </div>
          <mat-form-field class="mt-2 w-full">
            <mat-label>Protocolo aplicado</mat-label>
            <textarea matInput rows="3" [(ngModel)]="observaciones" required></textarea>
          </mat-form-field>
        }
        @case ('RECHAZADA') {
          <p class="tc-error mt-4 text-lg" role="alert">
            <strong>El residente rechazó el ingreso.</strong> No permitas el paso.
          </p>
        }
        @case ('NO_VIGENTE') {
          <p class="tc-error mt-4" role="alert">
            @if (temprana()) {
              La visita empieza a las {{ visita().fechaInicio | date: 'HH:mm' }}; puede entrar desde
              {{ toleranciaMin }} minutos antes. Pídele que espere o llama a la unidad.
            } @else {
              Esta autorización no está vigente (vigencia
              {{ visita().fechaInicio | date: 'dd/MM HH:mm' }} –
              {{ visita().fechaFin | date: 'dd/MM HH:mm' }}). No registres el ingreso.
            }
          </p>
        }
        @case ('APROBACION_VENCIDA') {
          <p class="tc-error mt-4" role="alert">
            <strong>La aprobación del residente venció</strong> (el ingreso se registra en los
            minutos siguientes a la aprobación). Pide una nueva aprobación.
          </p>
        }
        @case ('CERRADA') {
          <p class="tc-error mt-4" role="alert">{{ motivoCerrada() }}</p>
        }
        @case ('INGRESO') {
          @if (visita().origen === 'EN_PORTERIA') {
            <p class="mt-4 text-lg">
              <mat-icon class="align-middle">check_circle</mat-icon> El residente aprobó el ingreso.
            </p>
            <p class="m-0 text-sm">
              Registra el ingreso antes de las {{ visita().fechaFin | date: 'HH:mm' }} · quedan
              <strong aria-live="off">{{ restante() }}</strong>.
            </p>
          }
        }
      }

      @if (fase() === 'INGRESO' || fase() === 'PROTOCOLO') {
        <mat-checkbox class="mt-3 block" [(ngModel)]="documentoVerificado">
          Verifiqué el documento de identidad físico y coincide con el registrado.
        </mat-checkbox>
        @if (fase() === 'INGRESO') {
          <mat-form-field class="mt-2 w-full">
            <mat-label>Observaciones (opcional)</mat-label>
            <input matInput [(ngModel)]="observaciones" maxlength="500" />
          </mat-form-field>
        }
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cerrar</button>
      @if (fase() === 'ESPERANDO' || fase() === 'PROTOCOLO') {
        <button mat-button type="button" (click)="ref.close('llamar')">
          <mat-icon>call</mat-icon> Llamar
        </button>
      }
      @if (fase() === 'INGRESO') {
        <button
          mat-flat-button
          type="button"
          [disabled]="!documentoVerificado || ocupado()"
          (click)="registrar()"
        >
          Registrar ingreso
        </button>
      }
      @if (fase() === 'PROTOCOLO') {
        <button
          mat-flat-button
          type="button"
          [disabled]="!documentoVerificado || !observaciones.trim() || ocupado()"
          (click)="protocolo()"
        >
          Registrar por protocolo
        </button>
      }
    </mat-dialog-actions>
  `,
})
export class DialogoVisita {
  protected readonly datos = inject<DatosDialogoVisita>(MAT_DIALOG_DATA);
  protected readonly ref =
    inject<MatDialogRef<DialogoVisita, ResultadoDialogoVisita>>(MatDialogRef);
  private readonly api = inject(PorteriaApi);

  protected readonly estados = NOMBRE_ESTADO_VISITA;
  protected readonly metodos = NOMBRE_METODO;
  protected readonly toleranciaMin = TOLERANCIA_LLEGADA_MIN;
  protected readonly visita = signal(this.datos.visita);
  protected readonly ahora = signal(Date.now());
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected documentoVerificado = false;
  protected observaciones = '';

  protected readonly fase = computed<
    | 'ESPERANDO'
    | 'PROTOCOLO'
    | 'RECHAZADA'
    | 'NO_VIGENTE'
    | 'APROBACION_VENCIDA'
    | 'INGRESO'
    | 'CERRADA'
  >(() => {
    const v = this.visita();
    if (v.estado === 'ESPERANDO_RESIDENTE') {
      return this.ahora() < new Date(v.fechaFin).getTime() ? 'ESPERANDO' : 'PROTOCOLO';
    }
    // La tarea periódica vence la espera sin respuesta: la portería sigue el protocolo.
    if (v.estado === 'EXPIRADO' && v.origen === 'EN_PORTERIA') return 'PROTOCOLO';
    if (v.estado === 'RECHAZADO') return 'RECHAZADA';
    if (v.estado === 'PENDIENTE' && v.origen === 'EN_PORTERIA') {
      // La aprobación solo da una ventana para registrar el ingreso.
      return this.ahora() <= new Date(v.fechaFin).getTime() ? 'INGRESO' : 'APROBACION_VENCIDA';
    }
    if (v.estado === 'PENDIENTE') return v.vigente ? 'INGRESO' : 'NO_VIGENTE';
    return 'CERRADA';
  });

  /** El visitante llegó antes de su franja (y antes de la tolerancia). */
  protected readonly temprana = computed(
    () => this.ahora() < new Date(this.visita().fechaInicio).getTime(),
  );

  /** Por qué una autorización usada, cancelada o vencida ya no da paso. */
  protected readonly motivoCerrada = computed(() => {
    switch (this.visita().estado) {
      case 'USADO':
        return 'Esta autorización ya se usó. No permitas el paso sin una nueva autorización.';
      case 'CANCELADO':
        return 'El residente canceló esta visita. No permitas el paso.';
      default:
        return 'Esta autorización venció. No permitas el paso sin una nueva autorización.';
    }
  });

  /** Texto estable para el lector de pantalla: cambia solo cuando cambia la fase, no cada segundo. */
  protected readonly anuncio = computed(() => {
    switch (this.fase()) {
      case 'ESPERANDO':
        return 'Esperando la respuesta del residente.';
      case 'PROTOCOLO':
        return 'El residente no respondió a tiempo: aplica el protocolo del conjunto.';
      case 'INGRESO':
        return this.visita().origen === 'EN_PORTERIA' ? 'El residente aprobó el ingreso.' : '';
      default:
        // El rechazo y la autorización vencida ya se anuncian como alerta.
        return '';
    }
  });

  protected readonly restante = computed(() => {
    const segundos = Math.max(
      0,
      Math.round((new Date(this.visita().fechaFin).getTime() - this.ahora()) / 1000),
    );
    return `${Math.floor(segundos / 60)}:${String(segundos % 60).padStart(2, '0')}`;
  });

  constructor() {
    const reloj = setInterval(() => this.ahora.set(Date.now()), 1000);
    const consulta = setInterval(() => void this.consultar(), CONSULTA_MS);
    inject(DestroyRef).onDestroy(() => {
      clearInterval(reloj);
      clearInterval(consulta);
    });
  }

  private async consultar(): Promise<void> {
    // Solo mientras se espera al residente; si la espera vence (EXPIRADO), la fase pasa a
    // PROTOCOLO y no hay más respuesta que esperar.
    if (this.visita().estado !== 'ESPERANDO_RESIDENTE') return;
    try {
      this.visita.set(await this.api.visita(this.visita().id));
    } catch {
      // Reintenta en la próxima consulta.
    }
  }

  protected async registrar(): Promise<void> {
    const metodo: MetodoValidacion =
      this.visita().origen === 'EN_PORTERIA' ? 'APROBACION_RESIDENTE' : this.datos.metodo;
    await this.ejecutar(() =>
      this.api.registrarIngreso(this.visita().id, {
        metodo,
        documentoVerificado: this.documentoVerificado,
        observaciones: this.observaciones.trim() || null,
      }),
    );
  }

  protected async protocolo(): Promise<void> {
    await this.ejecutar(() =>
      this.api.aplicarProtocolo(this.visita().id, {
        documentoVerificado: this.documentoVerificado,
        observaciones: this.observaciones.trim(),
      }),
    );
  }

  private async ejecutar(accion: () => Promise<Acceso>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(await accion());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
