import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { DerechosTitularApi } from '../../core/api/derechos-titular-api';
import type { CopiaDatos, MisDatos, TipoSolicitudTitular } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_COPIA_DATOS,
  NOMBRE_ESTADO_SOLICITUD_TITULAR,
  NOMBRE_TIPO_SOLICITUD_TITULAR,
} from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';

/** Valor del selector de ámbito para las solicitudes dirigidas a tuCasa (sin conjunto). */
const PLATAFORMA = 'PLATAFORMA';

/** Qué pide cada tipo de solicitud, en palabras del titular. */
const AYUDA_TIPO: Record<TipoSolicitudTitular, string> = {
  CONSULTA: 'Pregunta qué datos tuyos se guardan, para qué se usan y con quién se comparten.',
  RECTIFICACION:
    'Pide corregir o actualizar un dato. Cuéntanos cuál está mal y cuál es el correcto.',
  SUPRESION:
    'Pide borrar tus datos. Se conserva solo lo que la ley obliga a guardar y te explicamos qué y por qué.',
  REVOCACION:
    'Retira la autorización para tratar tus datos. Equivale a una supresión; mientras se tramita puedes seguir entrando.',
};

/**
 * «Mis datos»: el titular descarga una copia de sus datos y radica consultas y reclamos
 * (Ley 1581 de 2012, arts. 14 y 15) ante su conjunto o ante tuCasa.
 */
@Component({
  selector: 'tc-mis-datos',
  imports: [
    DatePipe,
    DecimalPipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Mis datos</h1>
    <p class="max-w-3xl">
      Tienes derecho a conocer, actualizar, rectificar y pedir que se supriman tus datos personales,
      y a revocar la autorización que diste para tratarlos (Ley 1581 de 2012). Aquí puedes descargar
      todo lo que guardamos de ti y radicar tus solicitudes.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (datos(); as d) {
      <div class="flex max-w-3xl flex-col gap-4">
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-icon mat-card-avatar>download</mat-icon>
            <mat-card-title>Copia de tus datos</mat-card-title>
            <mat-card-subtitle>Un archivo ZIP con un JSON por módulo</mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p>
              La preparamos en unos minutos y te avisamos cuando esté lista. Se puede descargar
              durante {{ d.diasRetencionCopia }} días; después se borra.
            </p>
            @if (d.copias.length > 0) {
              <ul class="m-0 flex list-none flex-col gap-2 p-0" aria-label="Copias solicitadas">
                @for (c of d.copias; track c.id) {
                  <li class="flex flex-wrap items-center gap-3">
                    <span class="flex-1">
                      Pedida el {{ c.solicitadaEn | date: 'dd/MM/yyyy HH:mm' }} ·
                      <strong>{{ estadosCopia[c.estado] }}</strong>
                      @if (c.estado === 'LISTA' && c.expiraEn) {
                        · disponible hasta el {{ c.expiraEn | date: 'dd/MM/yyyy HH:mm' }}
                      }
                      @if (c.tamanoBytes !== null) {
                        · {{ c.tamanoBytes / 1024 | number: '1.0-1' }} KB
                      }
                    </span>
                    @if (c.estado === 'LISTA') {
                      <button mat-stroked-button type="button" (click)="descargar(c)">
                        <mat-icon>download</mat-icon> Descargar
                      </button>
                    }
                  </li>
                }
              </ul>
            }
          </mat-card-content>
          <mat-card-actions>
            <button
              mat-flat-button
              type="button"
              [disabled]="ocupado() || copiaEnCurso()"
              (click)="pedirCopia()"
            >
              {{ copiaEnCurso() ? 'Preparando tu copia…' : 'Preparar una copia' }}
            </button>
          </mat-card-actions>
        </mat-card>

        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-icon mat-card-avatar>gavel</mat-icon>
            <mat-card-title>Radicar una solicitud</mat-card-title>
            <mat-card-subtitle>
              Te respondemos por correo dentro del plazo legal en días hábiles
            </mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-4">
            <form [formGroup]="formulario" (ngSubmit)="radicar()" class="flex flex-col gap-1">
              <mat-form-field>
                <mat-label>Ante quién</mat-label>
                <mat-select formControlName="ambito">
                  @for (a of d.ambitos; track a.conjuntoId) {
                    <mat-option [value]="a.conjuntoId">
                      {{ a.nombre }}{{ a.vigente ? '' : ' (ya no resides allí)' }}
                    </mat-option>
                  }
                  <mat-option [value]="plataforma"
                    >tuCasa (tu cuenta y todos tus conjuntos)</mat-option
                  >
                </mat-select>
                <mat-hint
                  >La administración del conjunto atiende lo del conjunto; tuCasa, lo de la
                  plataforma.</mat-hint
                >
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Tipo de solicitud</mat-label>
                <mat-select formControlName="tipo">
                  @for (t of listaTipos; track t) {
                    <mat-option [value]="t">{{ tipos[t] }}</mat-option>
                  }
                </mat-select>
                <mat-hint>{{ ayuda[tipoElegido()] }}</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Descripción</mat-label>
                <textarea
                  matInput
                  formControlName="descripcion"
                  rows="4"
                  maxlength="5000"
                ></textarea>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-flat-button type="submit" class="self-start" [disabled]="ocupado()">
                Radicar
              </button>
            </form>
          </mat-card-content>
        </mat-card>

        <section aria-labelledby="mis-solicitudes">
          <h2 id="mis-solicitudes" class="text-lg">Mis solicitudes</h2>
          <ul class="m-0 flex list-none flex-col gap-3 p-0">
            @for (s of d.solicitudes; track s.id) {
              <li>
                <mat-card appearance="outlined">
                  <mat-card-header>
                    <mat-card-title>
                      <span class="font-mono">{{ s.radicado }}</span> · {{ tipos[s.tipo] }}
                    </mat-card-title>
                    <mat-card-subtitle>
                      {{ s.conjuntoNombre ?? 'tuCasa' }} · radicada el
                      {{ s.radicadaEn | date: 'dd/MM/yyyy' }} ·
                      <strong>{{ estados[s.estado] }}</strong>
                      @if (s.estado === 'RADICADA' || s.estado === 'EN_TRAMITE') {
                        · respuesta a más tardar el {{ s.venceEl | date: 'dd/MM/yyyy' }}
                      }
                    </mat-card-subtitle>
                  </mat-card-header>
                  <mat-card-content class="!pt-2">
                    <p class="whitespace-pre-line">{{ s.descripcion }}</p>
                    @if (s.motivoProrroga) {
                      <p><strong>Prórroga:</strong> {{ s.motivoProrroga }}</p>
                    }
                    @if (s.respuesta) {
                      <h3 class="text-base">Respuesta</h3>
                      <p class="whitespace-pre-line">{{ s.respuesta }}</p>
                    }
                    @if (s.conservado.length > 0) {
                      <h3 class="text-base">Lo que se conserva y por qué</h3>
                      <ul>
                        @for (c of s.conservado; track c) {
                          <li>{{ c }}</li>
                        }
                      </ul>
                    }
                  </mat-card-content>
                </mat-card>
              </li>
            } @empty {
              <li>No has radicado solicitudes.</li>
            }
          </ul>
        </section>
      </div>
    }
  `,
})
export class MisDatosCuenta implements OnInit {
  private readonly api = inject(DerechosTitularApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly plataforma = PLATAFORMA;
  protected readonly tipos = NOMBRE_TIPO_SOLICITUD_TITULAR;
  protected readonly estados = NOMBRE_ESTADO_SOLICITUD_TITULAR;
  protected readonly estadosCopia = NOMBRE_ESTADO_COPIA_DATOS;
  protected readonly listaTipos = Object.keys(
    NOMBRE_TIPO_SOLICITUD_TITULAR,
  ) as TipoSolicitudTitular[];
  protected readonly ayuda = AYUDA_TIPO;

  protected readonly datos = signal<MisDatos | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly copiaEnCurso = computed(
    () => this.datos()?.copias.some((c) => c.estado === 'PENDIENTE') ?? false,
  );

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    ambito: [PLATAFORMA, Validators.required],
    tipo: ['CONSULTA' as TipoSolicitudTitular, Validators.required],
    descripcion: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(5000)]],
  });
  protected readonly tipoElegido = signal<TipoSolicitudTitular>('CONSULTA');

  constructor() {
    this.formulario.controls.tipo.valueChanges.subscribe((t) => this.tipoElegido.set(t));
  }

  async ngOnInit(): Promise<void> {
    this.cargando.set(true);
    try {
      await this.recargar();
      const vigente = this.datos()?.ambitos.find((a) => a.vigente);
      if (vigente) this.formulario.controls.ambito.setValue(vigente.conjuntoId);
    } finally {
      this.cargando.set(false);
    }
  }

  private async recargar(): Promise<void> {
    this.error.set('');
    try {
      this.datos.set(await this.api.misDatos());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async ejecutar(operacion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await operacion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected pedirCopia(): Promise<void> {
    return this.ejecutar(async () => {
      await this.api.pedirCopia();
      await this.recargar();
      this.avisos.open('Estamos preparando tu copia. Te avisaremos cuando esté lista.', 'Cerrar', {
        duration: 6000,
      });
    });
  }

  protected descargar(copia: CopiaDatos): Promise<void> {
    return this.ejecutar(() =>
      abrirDescarga(async () => (await this.api.descargaCopia(copia.id)).url),
    );
  }

  protected radicar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return Promise.resolve();
    }
    return this.ejecutar(async () => {
      const { ambito, tipo, descripcion } = this.formulario.getRawValue();
      const solicitud = await this.api.radicar({
        conjuntoId: ambito === PLATAFORMA ? null : ambito,
        tipo,
        descripcion: descripcion.trim(),
      });
      this.formulario.controls.descripcion.reset();
      await this.recargar();
      this.avisos.open(`Solicitud radicada con el número ${solicitud.radicado}.`, 'Cerrar', {
        duration: 6000,
      });
    });
  }
}
