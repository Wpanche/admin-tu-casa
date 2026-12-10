import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { ComunidadApi } from '../../core/api/comunidad-api';
import type { DetallePqrs } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { CLASE_ESTADO_PQRS, NOMBRE_ESTADO_PQRS, NOMBRE_TIPO_PQRS } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { EditorTexto, VistaTexto } from '../../shared/editor';

/** Detalle de una PQRS: hilo de mensajes, respuesta oficial de la administración y cierre. */
@Component({
  selector: 'tc-pqrs-detalle',
  imports: [
    EditorTexto,
    VistaTexto,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
  template: `
    <a mat-button routerLink="/pqrs"><mat-icon>arrow_back</mat-icon> PQRS</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (detalle(); as d) {
      <header class="tc-encabezado">
        <div class="tc-encabezado-texto">
          <h1 class="tc-titulo-pagina">
            <span class="font-mono">{{ d.pqrs.radicado }}</span> · {{ d.pqrs.asunto }}
          </h1>
          <p class="tc-lema">
            <span [class]="claseEstado[d.pqrs.estado]">{{ estados[d.pqrs.estado] }}</span>
            {{ tipos[d.pqrs.tipo] }} · {{ d.pqrs.unidadEtiqueta }} · {{ d.pqrs.creadoPorNombre }} ·
            {{ d.pqrs.creadoEn | date: 'dd/MM/yyyy HH:mm' }}
          </p>
        </div>
      </header>

      <section class="tc-panel max-w-3xl" aria-labelledby="descripcion">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>description</mat-icon></span>
          <h2 id="descripcion">Descripción</h2>
        </div>
        <tc-vista-texto [texto]="d.pqrs.descripcion" />
        @if (d.pqrs.tieneEvidencia) {
          <button mat-stroked-button type="button" class="mt-3" (click)="descargar(null)">
            <mat-icon>attach_file</mat-icon> Evidencia
          </button>
        }
      </section>

      <section class="tc-panel max-w-3xl" aria-labelledby="seguimiento">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono"><mat-icon>forum</mat-icon></span>
          <h2 id="seguimiento">Seguimiento</h2>
        </div>
        <ol class="m-0 flex list-none flex-col gap-3 p-0">
          @for (m of d.mensajes; track m.id) {
            <li
              class="rounded-lg border border-solid p-3"
              [style.border-color]="
                m.esRespuestaOficial ? 'var(--mat-sys-primary)' : 'var(--mat-sys-outline-variant)'
              "
            >
              <p class="tc-secundario m-0">
                <strong>{{ m.autorNombre }}</strong>
                {{ m.deAdministracion ? '(administración)' : '' }} ·
                {{ m.creadoEn | date: 'dd/MM/yyyy HH:mm' }}
                @if (m.esRespuestaOficial) {
                  · <strong>Respuesta oficial</strong>
                }
              </p>
              <tc-vista-texto class="mt-1" [texto]="m.mensaje" />
              @if (m.tieneAdjunto) {
                <button mat-button type="button" (click)="descargar(m.id)">
                  <mat-icon>attach_file</mat-icon> Adjunto
                </button>
              }
            </li>
          } @empty {
            <li>Aún no hay respuestas.</li>
          }
        </ol>

        @if (puedeEscribir()) {
          <form [formGroup]="formulario" (ngSubmit)="responder()" class="mt-5 flex flex-col gap-1">
            <tc-editor-texto
              formControlName="mensaje"
              [etiqueta]="esAdmin() ? 'Respuesta' : 'Agregar un comentario'"
              [maximo]="5000"
              [filas]="3"
            />
            <div class="flex flex-wrap items-center gap-3">
              @if (esAdmin()) {
                <mat-checkbox formControlName="respuestaOficial"
                  >Respuesta oficial (marca la PQRS como resuelta)</mat-checkbox
                >
              }
              <tc-campo-archivo
                class="basis-full"
                etiqueta="Adjunto (opcional)"
                accept="application/pdf,image/jpeg,image/png"
                [(archivo)]="adjunto"
              />
              <span class="flex-1"></span>
              <button mat-flat-button type="submit" [disabled]="ocupado()">Enviar</button>
            </div>
          </form>
        }
        @if (puedeEscribir() && d.pqrs.estado === 'RESUELTO') {
          <button
            mat-stroked-button
            type="button"
            class="mt-4"
            [disabled]="ocupado()"
            (click)="cerrar()"
          >
            Cerrar PQRS
          </button>
        }
      </section>
    }
  `,
})
export class PqrsDetalle {
  readonly pqrsId = input.required<string>();

  private readonly api = inject(ComunidadApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipos = NOMBRE_TIPO_PQRS;
  protected readonly estados = NOMBRE_ESTADO_PQRS;
  protected readonly claseEstado = CLASE_ESTADO_PQRS;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly detalle = signal<DetallePqrs | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected adjunto: File | null = null;

  protected readonly puedeEscribir = computed(() => {
    const d = this.detalle();
    // El servidor decide: la administración, quien radicó o su hogar actual en la unidad.
    return !!d && d.pqrs.estado !== 'CERRADO' && d.puedoResponder;
  });

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    mensaje: ['', Validators.required],
    respuestaOficial: [false],
  });

  constructor() {
    effect(() => {
      const id = this.pqrsId();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(id));
    });
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.detalle.set(await this.api.detallePqrs(id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async responder(): Promise<void> {
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      this.detalle.set(
        await this.api.responderPqrs(
          this.pqrsId(),
          v.mensaje.trim(),
          this.esAdmin() && v.respuestaOficial,
          this.adjunto,
        ),
      );
      this.adjunto = null;
      this.formulario.reset();
    });
  }

  protected async cerrar(): Promise<void> {
    await this.ejecutar(async () => this.detalle.set(await this.api.cerrarPqrs(this.pqrsId())));
  }

  protected async descargar(mensajeId: string | null): Promise<void> {
    await this.ejecutar(
      async () =>
        await abrirDescarga(
          async () => (await this.api.evidenciaPqrs(this.pqrsId(), mensajeId)).url,
        ),
    );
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
