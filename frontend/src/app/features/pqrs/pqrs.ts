import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { ComunidadApi } from '../../core/api/comunidad-api';
import type { EstadoPqrs, Pqrs, ResumenPqrs, TipoPqrs } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_PQRS, NOMBRE_TIPO_PQRS } from '../../shared/etiquetas';
import { unidadesPropias } from '../visitas/unidades-propias';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { EditorTexto } from '../../shared/editor';

/**
 * PQRS: el residente radica peticiones, quejas, reclamos o sugerencias con evidencia opcional;
 * la administración las atiende. Auditoría y revisoría solo ven el resumen.
 */
@Component({
  selector: 'tc-pqrs',
  imports: [
    TABLA_FILTRABLE,
    EditorTexto,
    CampoArchivo,
    DatePipe,
    DecimalPipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">PQRS</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (resumen(); as r) {
      <dl class="mb-6 grid max-w-3xl grid-cols-2 gap-3 sm:grid-cols-5" aria-label="Resumen de PQRS">
        <div>
          <dt class="text-sm">Abiertas</dt>
          <dd class="m-0 text-2xl font-medium">{{ r.abiertas }}</dd>
        </div>
        <div>
          <dt class="text-sm">En proceso</dt>
          <dd class="m-0 text-2xl font-medium">{{ r.enProceso }}</dd>
        </div>
        <div>
          <dt class="text-sm">Resueltas</dt>
          <dd class="m-0 text-2xl font-medium">{{ r.resueltas }}</dd>
        </div>
        <div>
          <dt class="text-sm">Cerradas</dt>
          <dd class="m-0 text-2xl font-medium">{{ r.cerradas }}</dd>
        </div>
        <div>
          <dt class="text-sm">Primera respuesta</dt>
          <dd class="m-0 text-2xl font-medium">
            {{
              r.horasPromedioRespuesta === null
                ? '—'
                : (r.horasPromedioRespuesta | number: '1.0-1') + ' h'
            }}
          </dd>
        </div>
      </dl>
    }

    @if (unidades().length > 0) {
      <section aria-labelledby="radicar" class="mb-8 max-w-2xl">
        <h2 id="radicar" class="text-lg">Radicar una PQRS</h2>
        <form [formGroup]="formulario" (ngSubmit)="radicar()" class="flex flex-col gap-1">
          <div class="flex flex-wrap items-center gap-3">
            @if (unidades().length > 1) {
              <mat-form-field class="flex-1">
                <mat-label>Unidad</mat-label>
                <mat-select formControlName="unidadId">
                  @for (u of unidades(); track u.id) {
                    <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            }
            <mat-button-toggle-group formControlName="tipo" aria-label="Tipo de PQRS">
              @for (t of listaTipos; track t) {
                <mat-button-toggle [value]="t">{{ tipos[t] }}</mat-button-toggle>
              }
            </mat-button-toggle-group>
          </div>
          <mat-form-field>
            <mat-label>Asunto</mat-label>
            <input matInput formControlName="asunto" maxlength="200" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <tc-editor-texto
            formControlName="descripcion"
            etiqueta="Descripción"
            [maximo]="5000"
            [filas]="4"
          />
          <div class="flex flex-wrap items-center gap-3">
            <tc-campo-archivo
              class="basis-full"
              etiqueta="Evidencia (opcional)"
              accept="application/pdf,image/jpeg,image/png"
              [(archivo)]="evidencia"
            />
            <span class="flex-1"></span>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Radicar</button>
          </div>
        </form>
      </section>
    }

    @if (veListado()) {
      <section aria-labelledby="listado">
        <div class="flex flex-wrap items-center gap-3">
          <h2 id="listado" class="m-0 flex-1 text-lg">
            {{ veTodas() ? 'PQRS del conjunto' : 'Mis PQRS' }}
          </h2>
          <mat-form-field subscriptSizing="dynamic" class="w-48">
            <mat-label>Estado</mat-label>
            <mat-select [value]="filtroEstado()" (selectionChange)="filtroEstado.set($event.value)">
              <mat-option [value]="null">Todos</mat-option>
              @for (e of listaEstados; track e) {
                <mat-option [value]="e">{{ estados[e] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        </div>
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por radicado, asunto o unidad" />
        <div
          class="tc-tabla-contenedor mt-2"
          role="region"
          aria-label="Solicitudes PQRS"
          tabindex="0"
        >
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="radicado" [tabla]="tabla">Radicado</th>
                <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
                <th scope="col" tcColumna="asunto" [tabla]="tabla">Asunto</th>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="radicada" [tabla]="tabla">Radicada</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
              </tr>
            </thead>
            <tbody>
              @for (p of tabla.filas(); track p.id) {
                <tr>
                  <td>
                    <a [routerLink]="['/pqrs', p.id]" class="font-mono">{{ p.radicado }}</a>
                  </td>
                  <td>{{ tipos[p.tipo] }}</td>
                  <td>{{ p.asunto }}</td>
                  <td>
                    {{ p.unidadEtiqueta }}<br /><span class="text-sm">{{ p.creadoPorNombre }}</span>
                  </td>
                  <td>{{ p.creadoEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                  <td>{{ estados[p.estado] }}</td>
                </tr>
              } @empty {
                @if (listado().length === 0) {
                  <tr>
                    <td colspan="6">Sin PQRS.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
        </div>
      </section>
    }
  `,
})
export class PqrsListado {
  private readonly api = inject(ComunidadApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipos = NOMBRE_TIPO_PQRS;
  protected readonly estados = NOMBRE_ESTADO_PQRS;
  protected readonly listaTipos = Object.keys(NOMBRE_TIPO_PQRS) as TipoPqrs[];
  protected readonly listaEstados = Object.keys(NOMBRE_ESTADO_PQRS) as EstadoPqrs[];
  protected readonly unidades = unidadesPropias();
  protected readonly veTodas = computed(() => this.sesion.tieneRol('ADMIN', 'CONSEJO'));
  protected readonly veListado = computed(() => this.veTodas() || this.unidades().length > 0);
  private readonly veResumen = computed(() =>
    this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'),
  );
  protected readonly filtroEstado = signal<EstadoPqrs | null>(null);
  protected readonly listado = signal<Pqrs[]>([]);
  protected readonly tabla = new FiltroTabla<Pqrs>(
    this.listado,
    [
      { clave: 'radicado', titulo: 'Radicado', valor: (p) => p.radicado, filtro: 'texto' },
      { clave: 'tipo', titulo: 'Tipo', valor: (p) => NOMBRE_TIPO_PQRS[p.tipo] },
      { clave: 'asunto', titulo: 'Asunto', valor: (p) => p.asunto, filtro: 'texto' },
      { clave: 'unidad', titulo: 'Unidad', valor: (p) => p.unidadEtiqueta, filtro: 'texto' },
      { clave: 'radicada', titulo: 'Radicada', valor: (p) => p.creadoEn, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => NOMBRE_ESTADO_PQRS[p.estado] },
    ],
    (p) => p.creadoPorNombre,
  );
  protected readonly resumen = signal<ResumenPqrs | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected evidencia: File | null = null;

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    tipo: ['PETICION' as TipoPqrs, Validators.required],
    asunto: ['', [Validators.required, Validators.maxLength(200)]],
    descripcion: ['', Validators.required],
  });

  constructor() {
    effect(() => {
      const unidades = this.unidades();
      if (
        unidades.length > 0 &&
        !unidades.some((u) => u.id === this.formulario.controls.unidadId.value)
      ) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
    });
    effect(() => {
      const estado = this.filtroEstado();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(estado));
    });
  }

  private async cargar(estado: EstadoPqrs | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [listado, resumen] = await Promise.all([
        this.veListado() ? this.api.pqrs(estado) : Promise.resolve([]),
        this.veResumen() ? this.api.resumenPqrs() : Promise.resolve(null),
      ]);
      this.listado.set(listado);
      this.resumen.set(resumen);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async radicar(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const pqrs = await this.api.radicar(
        { ...v, asunto: v.asunto.trim(), descripcion: v.descripcion.trim() },
        this.evidencia,
      );
      this.evidencia = null;
      this.avisos.open(`PQRS radicada con el número ${pqrs.radicado}.`, 'Cerrar', {
        duration: 6000,
      });
      await this.router.navigate(['/pqrs', pqrs.id]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
