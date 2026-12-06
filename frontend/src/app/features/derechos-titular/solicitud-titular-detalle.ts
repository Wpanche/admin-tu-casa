import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { type AmbitoAtencion, DerechosTitularApi } from '../../core/api/derechos-titular-api';
import type { DetalleSolicitudTitular } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_SOLICITUD_TITULAR,
  NOMBRE_TIPO_SOLICITUD_TITULAR,
} from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';
import { clasePlazo, textoPlazo } from './plazo';

/**
 * Atención de una solicitud de un titular: pasarla a trámite, prorrogar una vez con motivo y
 * responder. Si una supresión o revocación procede, se aplica al responder.
 */
@Component({
  selector: 'tc-solicitud-titular-detalle',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
  template: `
    <a mat-button [routerLink]="base()"><mat-icon>arrow_back</mat-icon> Solicitudes</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (detalle(); as d) {
      <h1 class="text-2xl">
        <span class="font-mono">{{ d.solicitud.radicado }}</span> ·
        {{ tipos[d.solicitud.tipo] }}
      </h1>
      <p class="m-0">
        {{ d.solicitud.titularNombre }} ({{ d.solicitud.titularEmail }}) ·
        {{ d.solicitud.conjuntoNombre ?? 'Toda la plataforma' }} · radicada el
        {{ d.solicitud.radicadaEn | date: 'dd/MM/yyyy HH:mm' }} ·
        <strong>{{ estados[d.solicitud.estado] }}</strong>
      </p>
      @if (abierta()) {
        <p>
          <span [class]="clasePlazo(d)">{{ textoPlazo(d) }}</span>
          Respuesta a más tardar el {{ d.solicitud.venceEl | date: 'dd/MM/yyyy' }}.
        </p>
      }
      <p class="max-w-3xl whitespace-pre-line">{{ d.solicitud.descripcion }}</p>
      @if (d.solicitud.motivoProrroga) {
        <p class="max-w-3xl">
          <strong>Prorrogada</strong> el {{ d.solicitud.prorrogadaEn | date: 'dd/MM/yyyy' }}:
          {{ d.solicitud.motivoProrroga }}
        </p>
      }

      @if (d.alcance; as a) {
        <section aria-labelledby="alcance" class="max-w-3xl">
          <h2 id="alcance" class="text-lg">Alcance de la supresión</h2>
          @if (a.rolesVigentes.length > 0) {
            <p class="tc-alerta" role="status">
              El titular tiene roles vigentes ({{ a.rolesVigentes.join(', ') }}). Retíralos desde la
              configuración del conjunto antes de aplicar la supresión.
            </p>
          }
          @if (a.obligaciones.length > 0) {
            <p>La supresión será parcial: hay un deber legal de conservar datos por</p>
            <ul>
              @for (o of a.obligaciones; track o) {
                <li>{{ o }}</li>
              }
            </ul>
          } @else {
            <p>No hay obligaciones que impidan suprimir sus datos.</p>
          }
          @if (a.familiares.length > 0) {
            <p>
              También salen del conjunto las personas de su hogar:
              {{ a.familiares.join(', ') }}.
            </p>
          }
          <p class="tc-aviso">
            Al responder que procede se terminan sus membresías de residente, se anonimiza lo que no
            hay obligación de conservar y se borran sus archivos. No se puede deshacer.
          </p>
        </section>
      }
      @if (abierta() && d.solicitud.tipo === 'RECTIFICACION') {
        <p class="tc-aviso max-w-3xl">
          Corrige el dato en la pantalla donde se administra (unidades, residentes o vehículos) y
          luego responde aquí contándole al titular qué se corrigió.
        </p>
      }

      @if (abierta()) {
        <div class="my-4 flex flex-wrap gap-3">
          @if (d.solicitud.estado === 'RADICADA') {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="tramitar()">
              Pasar a trámite
            </button>
          }
          @if (!d.solicitud.prorrogadaEn && d.diasHabilesRestantes >= 0) {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="prorrogar()">
              Prorrogar plazo
            </button>
          }
        </div>
        <form [formGroup]="formulario" class="flex max-w-3xl flex-col gap-1">
          <mat-form-field>
            <mat-label>Respuesta al titular</mat-label>
            <textarea matInput formControlName="respuesta" rows="6" maxlength="10000"></textarea>
            <mat-hint>Le llega por correo y como notificación.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap gap-3">
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="responder(true)">
              {{ d.alcance ? 'Procede: aplicar la supresión' : 'Resolver' }}
            </button>
            <button
              mat-stroked-button
              type="button"
              [disabled]="ocupado()"
              (click)="responder(false)"
            >
              No procede
            </button>
          </div>
        </form>
      } @else {
        <section aria-labelledby="respuesta" class="max-w-3xl">
          <h2 id="respuesta" class="text-lg">Respuesta</h2>
          <p class="m-0 text-sm">
            {{ d.solicitud.respondidaPor }} ·
            {{ d.solicitud.resueltaEn | date: 'dd/MM/yyyy HH:mm' }}
          </p>
          <p class="whitespace-pre-line">{{ d.solicitud.respuesta }}</p>
          @if (d.solicitud.conservado.length > 0) {
            <h3 class="text-base">Lo que se conserva y por qué</h3>
            <ul>
              @for (c of d.solicitud.conservado; track c) {
                <li>{{ c }}</li>
              }
            </ul>
          }
        </section>
      }
    }
  `,
})
export class SolicitudTitularDetalle {
  readonly solicitudId = input.required<string>();
  /** De la ruta: quién atiende las solicitudes. */
  readonly ambito = input<AmbitoAtencion>('conjunto');

  private readonly api = inject(DerechosTitularApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly tipos = NOMBRE_TIPO_SOLICITUD_TITULAR;
  protected readonly estados = NOMBRE_ESTADO_SOLICITUD_TITULAR;
  protected readonly textoPlazo = textoPlazo;
  protected readonly clasePlazo = clasePlazo;
  protected readonly base = computed(() =>
    this.ambito() === 'plataforma' ? '/plataforma/solicitudes-titular' : '/solicitudes-titular',
  );
  protected readonly detalle = signal<DetalleSolicitudTitular | null>(null);
  protected readonly abierta = computed(() => {
    const estado = this.detalle()?.solicitud.estado;
    return estado === 'RADICADA' || estado === 'EN_TRAMITE';
  });
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    respuesta: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(10000)]],
  });

  constructor() {
    effect(() => {
      const id = this.solicitudId();
      const ambito = this.ambito();
      if (ambito === 'plataforma' || this.sesion.conjuntoActivoId()) {
        untracked(() => void this.cargar(ambito, id));
      }
    });
  }

  private async cargar(ambito: AmbitoAtencion, id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.detalle.set(await this.api.solicitud(ambito, id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected tramitar(): Promise<void> {
    return this.ejecutar(async () =>
      this.detalle.set(await this.api.tramitar(this.ambito(), this.solicitudId())),
    );
  }

  protected async prorrogar(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Prorrogar el plazo',
      etiqueta: 'Motivo de la prórroga',
      descripcion:
        'Solo se puede prorrogar una vez y antes del vencimiento. El titular recibe el motivo y la nueva fecha.',
      accion: 'Prorrogar',
    });
    if (!motivo) return;
    await this.ejecutar(async () => {
      this.detalle.set(await this.api.prorrogar(this.ambito(), this.solicitudId(), motivo.trim()));
      this.avisos.open('Plazo prorrogado. Le avisamos al titular.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async responder(procede: boolean): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    if (
      procede &&
      this.detalle()?.alcance &&
      !(await confirmar(this.dialogo, {
        titulo: 'Aplicar la supresión',
        mensaje:
          'Se terminan sus membresías de residente, se anonimiza lo que no hay obligación de conservar y se borran sus archivos. No se puede deshacer.',
        accion: 'Aplicar',
      }))
    ) {
      return;
    }
    await this.ejecutar(async () => {
      this.detalle.set(
        await this.api.responder(this.ambito(), this.solicitudId(), {
          procede,
          respuesta: this.formulario.getRawValue().respuesta.trim(),
        }),
      );
      this.formulario.reset();
      this.avisos.open('Respuesta enviada al titular.', 'Cerrar', { duration: 4000 });
    });
  }

  private async ejecutar(accion: () => Promise<unknown>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
