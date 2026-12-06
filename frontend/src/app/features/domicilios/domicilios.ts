import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { DomiciliosApi } from '../../core/api/domicilios-api';
import type {
  AppEnConjunto,
  DomicilioEsperado,
  VinculacionDomicilios,
} from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaHoraLocal, desdeFechaHoraLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import { unidadesHabitadas } from '../visitas/unidades-propias';
import { type DatosDialogoVinculacion, DialogoVinculacion } from './dialogo-vinculacion';
import { descripcionDomicilio, NOMBRE_ESTADO_DOMICILIO } from './etiquetas-domicilios';

/** Franja propuesta al abrir el formulario; el residente la ajusta (máximo 12 horas). */
const HORAS_SUGERIDAS = 1;

interface FilaApp {
  readonly app: AppEnConjunto;
  readonly unidadId: string;
  readonly unidadEtiqueta: string;
  readonly vinculacion: VinculacionDomicilios | undefined;
}

/**
 * Residente: avisa a portería que espera un domicilio (de cualquier app) y vincula las apps que
 * el conjunto aceptó, para que ellas mismas avisen cuando un pedido va en camino.
 */
@Component({
  selector: 'tc-domicilios',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    Vacio,
  ],
  template: `
    <h1 class="tc-titulo-pagina">Mis domicilios</h1>
    @if (unidades().length === 0) {
      <tc-vacio icono="home">No vives en ninguna unidad de este conjunto.</tc-vacio>
    } @else {
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }

      <section class="max-w-xl" aria-labelledby="espero">
        <h2 id="espero" class="tc-titulo-seccion">Espero un domicilio</h2>
        <p class="tc-secundario mt-0 text-sm">
          Sirve con cualquier app o comercio. Portería pedirá la cédula del domiciliario al llegar.
        </p>
        <form [formGroup]="formulario" (ngSubmit)="esperar()" class="flex flex-col gap-1">
          @if (unidades().length > 1) {
            <mat-form-field>
              <mat-label>Unidad</mat-label>
              <mat-select formControlName="unidadId">
                @for (u of unidades(); track u.id) {
                  <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>App (opcional)</mat-label>
              <input matInput formControlName="aplicacion" maxlength="100" autocomplete="off" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>Comercio (opcional)</mat-label>
              <input matInput formControlName="comercio" maxlength="100" autocomplete="off" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>Desde</mat-label>
              <input matInput type="datetime-local" formControlName="desde" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>Hasta</mat-label>
              <input matInput type="datetime-local" formControlName="hasta" />
              <mat-hint>Máximo 12 horas.</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Avisar a portería</button>
          </div>
        </form>
      </section>

      <section class="mt-6" aria-labelledby="esperados">
        <h2 id="esperados" class="tc-titulo-seccion">Domicilios en curso</h2>
        @if (esperados().length === 0) {
          <tc-vacio icono="delivery_dining">No esperas ningún domicilio ahora.</tc-vacio>
        } @else {
          <ul class="m-0 list-none p-0">
            @for (d of esperados(); track d.id) {
              <li class="flex flex-wrap items-center gap-2 border-0 border-b border-solid py-2">
                <span class="min-w-48 flex-1">
                  <strong>{{ descripcion(d) }}</strong> → {{ d.unidadEtiqueta }}
                  <span class="tc-secundario">
                    · {{ estados[d.estado] }}
                    @if (d.llegadaEstimada) {
                      · llega el {{ d.llegadaEstimada | date: 'd MMM, HH:mm' }}
                    } @else {
                      · del {{ d.desde | date: 'd MMM, HH:mm' }} al
                      {{ d.venceEn | date: 'd MMM, HH:mm' }}
                    }
                  </span>
                </span>
                @if (d.estado === 'ESPERADO') {
                  <button
                    mat-stroked-button
                    type="button"
                    [disabled]="ocupado()"
                    [attr.aria-label]="'Cancelar ' + descripcion(d)"
                    (click)="cancelar(d)"
                  >
                    Cancelar
                  </button>
                }
              </li>
            }
          </ul>
        }
      </section>

      <section class="mt-6" aria-labelledby="apps">
        <h2 id="apps" class="tc-titulo-seccion">Apps vinculadas</h2>
        @if (filas().length === 0) {
          <tc-vacio icono="link_off">
            El conjunto no tiene apps de domicilios integradas. Usa «Espero un domicilio» con
            cualquier app.
          </tc-vacio>
        } @else {
          <p class="tc-secundario mt-0 text-sm">
            Una app vinculada avisa a portería cuando tu pedido va en camino. Solo recibe un
            identificador de entrega, nunca tus datos.
          </p>
          <ul class="m-0 list-none p-0">
            @for (f of filas(); track f.app.id + f.unidadId) {
              <li class="flex flex-wrap items-center gap-2 border-0 border-b border-solid py-2">
                <span class="min-w-48 flex-1">
                  <strong>{{ f.app.nombre }}</strong>
                  @if (unidades().length > 1) {
                    → {{ f.unidadEtiqueta }}
                  }
                  <span class="tc-secundario">
                    @if (f.vinculacion?.estado === 'VINCULADA') {
                      · Vinculada desde el {{ f.vinculacion?.vinculadaEn | date: 'd MMM y' }}
                    } @else if (f.vinculacion) {
                      · Código pendiente, vence a las
                      {{ f.vinculacion.codigoVenceEn | date: 'HH:mm' }}
                    } @else {
                      · Sin vincular
                    }
                  </span>
                </span>
                @if (f.vinculacion?.estado !== 'VINCULADA') {
                  <button
                    mat-stroked-button
                    type="button"
                    [disabled]="ocupado()"
                    [attr.aria-label]="'Vincular ' + f.app.nombre"
                    (click)="vincular(f)"
                  >
                    {{ f.vinculacion ? 'Nuevo código' : 'Vincular' }}
                  </button>
                }
                @if (f.vinculacion) {
                  <button
                    mat-stroked-button
                    type="button"
                    [disabled]="ocupado()"
                    [attr.aria-label]="'Desvincular ' + f.app.nombre"
                    (click)="desvincular(f.vinculacion)"
                  >
                    Desvincular
                  </button>
                }
              </li>
            }
          </ul>
        }
      </section>
    }
  `,
})
export class Domicilios {
  private readonly api = inject(DomiciliosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly unidades = unidadesHabitadas();
  protected readonly estados = NOMBRE_ESTADO_DOMICILIO;
  protected readonly descripcion = descripcionDomicilio;
  protected readonly apps = signal<AppEnConjunto[]>([]);
  protected readonly vinculaciones = signal<VinculacionDomicilios[]>([]);
  protected readonly esperados = signal<DomicilioEsperado[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  /** Una fila por app aceptada y unidad donde vive el residente. */
  protected readonly filas = computed<FilaApp[]>(() =>
    this.apps()
      .filter((a) => a.aceptada)
      .flatMap((app) =>
        this.unidades().map((u) => ({
          app,
          unidadId: u.id,
          unidadEtiqueta: u.etiqueta,
          vinculacion: this.vinculaciones().find(
            (v) => v.appId === app.id && v.unidadId === u.id,
          ),
        })),
      ),
  );

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    aplicacion: ['', Validators.maxLength(100)],
    comercio: ['', Validators.maxLength(100)],
    desde: ['', Validators.required],
    hasta: ['', Validators.required],
  });

  constructor() {
    this.reiniciarFranja();
    effect(() => {
      const unidades = this.unidades();
      const control = this.formulario.controls.unidadId;
      if (unidades.length > 0 && !unidades.some((u) => u.id === control.value)) {
        control.setValue(unidades[0].id);
      }
      if (unidades.length > 0) untracked(() => void this.cargar());
    });
  }

  private reiniciarFranja(): void {
    const ahora = new Date();
    const fin = new Date(ahora.getTime() + HORAS_SUGERIDAS * 3_600_000);
    this.formulario.patchValue({ desde: aFechaHoraLocal(ahora), hasta: aFechaHoraLocal(fin) });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      const [apps, vinculaciones, esperados] = await Promise.all([
        this.api.apps(),
        this.api.vinculaciones(),
        this.api.esperados(),
      ]);
      this.apps.set(apps);
      this.vinculaciones.set(vinculaciones);
      this.esperados.set(esperados);
      this.error.set('');
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async esperar(): Promise<void> {
    if (this.formulario.invalid) return;
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      await this.api.esperar({
        unidadId: v.unidadId,
        aplicacion: v.aplicacion.trim() || null,
        comercio: v.comercio.trim() || null,
        desde: desdeFechaHoraLocal(v.desde),
        hasta: desdeFechaHoraLocal(v.hasta),
      });
      this.formulario.reset({ unidadId: v.unidadId });
      this.reiniciarFranja();
      this.avisos.open('Portería ya sabe que esperas un domicilio.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async cancelar(domicilio: DomicilioEsperado): Promise<void> {
    await this.ejecutar(async () => {
      await this.api.cancelar(domicilio.id);
      this.avisos.open('Domicilio cancelado.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async vincular(fila: FilaApp): Promise<void> {
    const ref = this.dialogo.open<DialogoVinculacion, DatosDialogoVinculacion>(
      DialogoVinculacion,
      {
        data: {
          appId: fila.app.id,
          appNombre: fila.app.nombre,
          unidadId: fila.unidadId,
          unidadEtiqueta: fila.unidadEtiqueta,
        },
        width: '32rem',
      },
    );
    await firstValueFrom(ref.afterClosed());
    await this.cargar();
  }

  protected async desvincular(vinculacion: VinculacionDomicilios): Promise<void> {
    await this.ejecutar(async () => {
      await this.api.desvincular(vinculacion.id);
      this.avisos.open(`${vinculacion.appNombre} quedó desvinculada.`, 'Cerrar', {
        duration: 4000,
      });
    });
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
