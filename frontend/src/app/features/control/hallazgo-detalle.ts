import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import type { DetalleHallazgo } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import {
  NOMBRE_ESTADO_HALLAZGO,
  NOMBRE_EVIDENCIA,
  NOMBRE_SEVERIDAD,
} from '../transparencia/etiquetas-transparencia';
import { VALIDACION } from '../../shared/validacion';

/** Un hallazgo con sus respuestas: la administración responde; el autor lo publica o lo cierra. */
@Component({
  selector: 'tc-hallazgo-detalle',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
  template: `
    <p><a routerLink="/control">← Control y auditoría</a></p>
    @if (!detalle() && !error()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (detalle(); as d) {
      @let h = d.hallazgo;
      <h1 class="text-2xl">Hallazgo {{ h.numero }}: {{ h.titulo }}</h1>
      <p>
        {{ severidad[h.severidad] }} · {{ estado[h.estado] }} · {{ h.autorNombre }} ({{
          roles[h.rolAutor]
        }}) · {{ h.creadoEn | date: 'dd/MM/yyyy' }}
      </p>
      @if (d.vencido) {
        <p class="tc-aviso">La administración no respondió dentro del plazo.</p>
      }
      <p class="max-w-3xl whitespace-pre-line">{{ h.descripcion }}</p>
      @if (h.evidencias.length > 0) {
        <h2 class="text-lg">Evidencias</h2>
        <ul>
          @for (e of h.evidencias; track e.id) {
            <li>
              {{ evidencia[e.tipo] }} <span class="font-mono text-sm">{{ e.id }}</span>
            </li>
          }
        </ul>
      }
      <h2 class="text-lg">Respuestas</h2>
      @for (r of d.respuestas; track r.id) {
        <article class="mb-3 max-w-3xl rounded-lg border border-solid p-3">
          <p class="m-0 text-sm">
            {{ r.autorNombre }} ({{ roles[r.rolAutor] }}) · {{ r.fecha | date: 'dd/MM/yyyy HH:mm' }}
          </p>
          <p class="mb-0 whitespace-pre-line">{{ r.mensaje }}</p>
          @if (r.tieneAdjunto) {
            <button mat-button type="button" (click)="adjunto(r.id)">Ver adjunto</button>
          }
        </article>
      } @empty {
        <p>Sin respuestas todavía.</p>
      }
      @if (d.puedoResponder) {
        <form
          [formGroup]="formulario"
          (ngSubmit)="responder()"
          class="flex max-w-3xl flex-col gap-1"
        >
          <mat-form-field>
            <mat-label>Respuesta</mat-label>
            <textarea matInput formControlName="mensaje" rows="3" maxlength="5000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <label class="text-sm">
            Adjunto (opcional)
            <input
              type="file"
              accept="application/pdf,image/jpeg,image/png"
              (change)="elegirAdjunto($event)"
            />
          </label>
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              Responder
            </button>
          </div>
        </form>
      }
      @if (d.puedoGestionar && h.estado !== 'CERRADO') {
        <div class="mt-4 flex gap-2">
          @if (!h.publicado) {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="publicar()">
              Publicar a los propietarios
            </button>
          }
          <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="cerrar()">
            Cerrar hallazgo
          </button>
        </div>
      }
    }
  `,
})
export class HallazgoDetalle {
  readonly hallazgoId = input.required<string>();

  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly severidad = NOMBRE_SEVERIDAD;
  protected readonly estado = NOMBRE_ESTADO_HALLAZGO;
  protected readonly evidencia = NOMBRE_EVIDENCIA;
  protected readonly roles = NOMBRE_ROL;
  protected readonly detalle = signal<DetalleHallazgo | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private archivo: File | null = null;
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    mensaje: ['', [Validators.required, Validators.maxLength(5000)]],
  });

  constructor() {
    effect(() => {
      const id = this.hallazgoId();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(id));
    });
  }

  private async cargar(id: string): Promise<void> {
    this.error.set('');
    try {
      this.detalle.set(await this.api.detalleHallazgo(id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async ejecutar(accion: () => Promise<DetalleHallazgo>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      this.detalle.set(await accion());
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected elegirAdjunto(evento: Event): void {
    this.archivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
  }

  protected async responder(): Promise<void> {
    const mensaje = this.formulario.getRawValue().mensaje.trim();
    await this.ejecutar(
      () => this.api.responderHallazgo(this.hallazgoId(), mensaje, this.archivo),
      'Respuesta registrada.',
    );
    this.formulario.reset();
    this.archivo = null;
  }

  protected publicar(): Promise<void> {
    return this.ejecutar(
      () => this.api.publicarHallazgo(this.hallazgoId()),
      'Hallazgo publicado a los propietarios.',
    );
  }

  protected cerrar(): Promise<void> {
    return this.ejecutar(() => this.api.cerrarHallazgo(this.hallazgoId()), 'Hallazgo cerrado.');
  }

  protected async adjunto(respuestaId: string): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.adjuntoRespuesta(this.hallazgoId(), respuestaId)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
