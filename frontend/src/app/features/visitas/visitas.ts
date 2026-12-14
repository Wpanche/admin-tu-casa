import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { Visita } from '../../core/api/tipos';
import { VisitasApi } from '../../core/api/visitas-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_VISITA } from '../../shared/etiquetas';
import { aFechaHoraLocal, desdeFechaHoraLocal } from '../../shared/fechas';
import { DialogoQr } from './dialogo-qr';
import { unidadesHabitadas } from './unidades-propias';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';

/** Horas de validez propuestas al abrir el formulario; el residente las ajusta. */
const HORAS_SUGERIDAS = 4;

/** Residente: autoriza visitas, comparte el QR y consulta el historial de su unidad. */
@Component({
  selector: 'tc-visitas',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    Vacio,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Mis visitas</h1>
    @if (unidades().length === 0) {
      <tc-vacio icono="home">No vives en ninguna unidad de este conjunto: solo quien reside en la unidad autoriza visitas.</tc-vacio>
    } @else {
      <section class="max-w-xl" aria-labelledby="nueva-visita">
        <h2 id="nueva-visita" class="text-lg">Autorizar una visita</h2>
        <form [formGroup]="formulario" (ngSubmit)="registrar()" class="flex flex-col gap-1">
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
          <mat-form-field>
            <mat-label>Nombre del visitante</mat-label>
            <input matInput formControlName="nombreVisitante" autocomplete="off" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Documento de identidad</mat-label>
            <input matInput formControlName="documentoVisitante" autocomplete="off" />
            <mat-hint>Portería lo compara con el documento físico.</mat-hint>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <mat-form-field>
              <mat-label>Celular (opcional)</mat-label>
              <input matInput formControlName="telefonoVisitante" type="tel" autocomplete="off" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Placa del vehículo (opcional)</mat-label>
              <input matInput formControlName="placaVehiculo" autocomplete="off" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <mat-form-field>
              <mat-label>Desde</mat-label>
              <input matInput type="datetime-local" formControlName="fechaInicio" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Hasta</mat-label>
              <input matInput type="datetime-local" formControlName="fechaFin" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-checkbox formControlName="avisoPrivacidadInformado">
            Informé al visitante que sus datos se usan solo para controlar su ingreso y se anonimizan según la
            política de datos del conjunto.
          </mat-checkbox>
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          <div class="mt-2">
            <button mat-flat-button type="submit" [disabled]="ocupado()">Generar QR</button>
          </div>
        </form>
      </section>

      <section class="mt-8 max-w-4xl" aria-labelledby="historial-visitas">
        <h2 id="historial-visitas" class="text-lg">Historial</h2>
        @if (cargando()) {
          <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
        }
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar visitante" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Historial" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="visitante" [tabla]="tabla">Visitante</th>
              <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
              <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
              <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
              <th scope="col"><span class="sr-only">Acciones</span></th>
            </tr>
          </thead>
          <tbody>
            @for (v of tabla.filas(); track v.id) {
              <tr>
                <td>{{ v.nombreVisitante ?? 'Datos anonimizados' }}</td>
                <td>{{ v.unidadEtiqueta }}</td>
                <td>{{ v.fechaInicio | date: 'dd/MM HH:mm' }} – {{ v.fechaFin | date: 'dd/MM HH:mm' }}</td>
                <td>{{ estados[v.estado] }}</td>
                <td class="whitespace-nowrap">
                  @if (v.estado === 'PENDIENTE' && v.origen === 'PREVIA' && v.codigoQr) {
                    <button mat-button type="button" (click)="verQr(v)">Ver QR</button>
                    <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar(v)">Cancelar</button>
                  }
                </td>
              </tr>
            } @empty {
              @if (historial().length === 0) {
                <tr><td colspan="5">Aún no hay visitas.</td></tr>
              }
            }
          </tbody>
        </table>
        </div>
      </section>
    }
  `,
})
export class Visitas {
  private readonly api = inject(VisitasApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly unidades = unidadesHabitadas();
  protected readonly estados = NOMBRE_ESTADO_VISITA;
  protected readonly historialPorUnidad = signal<Visita[]>([]);
  protected readonly historial = computed(() =>
    [...this.historialPorUnidad()].sort((a, b) => b.creadaEn.localeCompare(a.creadaEn)),
  );
  protected readonly tabla = new FiltroTabla<Visita>(
    this.historial,
    [
      {
        clave: 'visitante',
        titulo: 'Visitante',
        valor: (v) => v.nombreVisitante ?? 'Datos anonimizados',
        filtro: 'texto',
      },
      { clave: 'unidad', titulo: 'Unidad', valor: (v) => v.unidadEtiqueta },
      // Vigencia: se ordena por el inicio.
      { clave: 'vigencia', titulo: 'Vigencia', valor: (v) => v.fechaInicio, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (v) => NOMBRE_ESTADO_VISITA[v.estado] },
    ],
    (v) => `${v.documentoVisitante ?? ''} ${v.placaVehiculo ?? ''}`,
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    nombreVisitante: ['', [Validators.required, Validators.maxLength(200)]],
    documentoVisitante: ['', [Validators.required, Validators.pattern(/^[A-Za-z0-9.\- ]{3,30}$/)]],
    telefonoVisitante: ['', Validators.pattern(/^\+?[0-9 ]{7,20}$/)],
    placaVehiculo: ['', Validators.maxLength(10)],
    fechaInicio: ['', Validators.required],
    fechaFin: ['', Validators.required],
    avisoPrivacidadInformado: [false, Validators.requiredTrue],
  });

  constructor() {
    this.reiniciarFechas();
    effect(() => {
      const unidades = this.unidades();
      if (unidades.length > 0 && !unidades.some((u) => u.id === this.formulario.controls.unidadId.value)) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
      void this.cargar();
    });
  }

  private reiniciarFechas(): void {
    const ahora = new Date();
    const fin = new Date(ahora.getTime() + HORAS_SUGERIDAS * 3_600_000);
    this.formulario.patchValue({ fechaInicio: aFechaHoraLocal(ahora), fechaFin: aFechaHoraLocal(fin) });
  }

  private async cargar(): Promise<void> {
    const unidades = this.unidades();
    if (unidades.length === 0) return;
    this.cargando.set(true);
    try {
      const listas = await Promise.all(unidades.map((u) => this.api.historial(u.id)));
      this.historialPorUnidad.set(listas.flat());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async registrar(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      const visita = await this.api.registrar({
        unidadId: v.unidadId,
        nombreVisitante: v.nombreVisitante.trim(),
        documentoVisitante: v.documentoVisitante.replace(/[.\-\s]/g, '').toUpperCase(),
        telefonoVisitante: v.telefonoVisitante.replace(/\s/g, '') || null,
        placaVehiculo: v.placaVehiculo.replace(/[\s-]/g, '').toUpperCase() || null,
        fechaInicio: desdeFechaHoraLocal(v.fechaInicio),
        fechaFin: desdeFechaHoraLocal(v.fechaFin),
        // El formulario exige marcarlo (requiredTrue).
        avisoPrivacidadInformado: true,
      });
      this.formulario.reset({ unidadId: v.unidadId });
      this.reiniciarFechas();
      this.verQr(visita);
      await this.cargar();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected verQr(visita: Visita): void {
    this.dialogo.open(DialogoQr, { data: visita, maxWidth: '420px', width: '100%' });
  }

  protected async cancelar(visita: Visita): Promise<void> {
    this.ocupado.set(true);
    try {
      await this.api.cancelar(visita.id);
      this.avisos.open('Autorización cancelada.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
