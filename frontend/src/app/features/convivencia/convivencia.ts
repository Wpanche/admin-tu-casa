import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { GestionApi } from '../../core/api/gestion-api';
import type { Conducta, EstadoSancion, OrigenSancion, Proceso, Unidad } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_SANCION,
  NOMBRE_ORGANO,
  NOMBRE_ORIGEN_SANCION,
} from '../../shared/etiquetas';
import { pesos } from '../parqueaderos/estado-celda';
import { VALIDACION } from '../../shared/validacion';
import { EditorTexto } from '../../shared/editor';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

/**
 * Procesos de convivencia (debido proceso, Ley 675 art. 59 y Ley 1801). La administración los
 * abre; el consejo y la unidad involucrada los consultan.
 */
@Component({
  selector: 'tc-convivencia',
  imports: [
    TABLA_FILTRABLE,
    EditorTexto,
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
    <h1 class="text-2xl">Convivencia</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esAdmin()) {
      <section aria-labelledby="abrir" class="mb-8 max-w-3xl">
        <h2 id="abrir" class="text-lg">Abrir un proceso</h2>
        @if (conductas().length === 0) {
          <p class="tc-aviso">
            Primero configura las conductas sancionables en Configuración › Convivencia.
          </p>
        } @else {
          <form [formGroup]="formulario" (ngSubmit)="abrir()" class="flex flex-col gap-1">
            <div class="flex flex-wrap gap-3">
              <mat-form-field class="flex-1">
                <mat-label>Unidad</mat-label>
                <mat-select formControlName="unidadId">
                  @for (u of unidades(); track u.id) {
                    <mat-option [value]="u.id">{{ u.torreBloque }} {{ u.numero }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="flex-[2]">
                <mat-label>Conducta</mat-label>
                <mat-select formControlName="conductaId">
                  @for (c of conductas(); track c.id) {
                    <mat-option [value]="c.id">{{ c.nombre }} ({{ c.articulo }})</mat-option>
                  }
                </mat-select>
                @if (conducta(); as c) {
                  <mat-hint
                    >Decide: {{ organos[c.organoDecisor] }} · multa
                    {{ pesos(c.valorMulta) }}</mat-hint
                  >
                }
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="flex-1">
                <mat-label>Origen</mat-label>
                <mat-select formControlName="origen">
                  @for (o of listaOrigenes; track o) {
                    <mat-option [value]="o">{{ origenes[o] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <tc-editor-texto
              formControlName="hechos"
              etiqueta="Hechos"
              [maximo]="5000"
              [filas]="4"
            />
            <div>
              <button mat-flat-button type="submit" [disabled]="ocupado()">Abrir proceso</button>
            </div>
          </form>
        }
      </section>
    }

    <div class="flex flex-wrap items-center gap-3">
      <h2 class="m-0 flex-1 text-lg">Procesos</h2>
      <mat-form-field subscriptSizing="dynamic" class="w-56">
        <mat-label>Estado</mat-label>
        <mat-select [value]="filtroEstado()" (selectionChange)="filtroEstado.set($event.value)">
          <mat-option [value]="null">Todos</mat-option>
          @for (e of listaEstados; track e) {
            <mat-option [value]="e">{{ estados[e] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </div>
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por radicado, unidad o conducta" />
    <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Procesos" tabindex="0">
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col" tcColumna="radicado" [tabla]="tabla">Radicado</th>
            <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
            <th scope="col" tcColumna="conducta" [tabla]="tabla">Conducta</th>
            <th scope="col" tcColumna="abierto" [tabla]="tabla">Abierto</th>
            <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
          </tr>
        </thead>
        <tbody>
          @for (p of tabla.filas(); track p.id) {
            <tr>
              <td>
                <a [routerLink]="['/convivencia', p.id]" class="font-mono">{{ p.radicado }}</a>
              </td>
              <td>{{ p.unidadEtiqueta }}</td>
              <td>
                {{ p.conducta }}<br /><span class="text-sm"
                  >{{ p.articulo }} · {{ organos[p.organoDecisor] }}</span
                >
              </td>
              <td>{{ p.abiertoEn | date: 'dd/MM/yyyy' }}</td>
              <td>{{ estados[p.estado] }}</td>
            </tr>
          } @empty {
            @if (listado().length === 0) {
              <tr>
                <td colspan="5">Sin procesos.</td>
              </tr>
            }
          }
        </tbody>
      </table>
    </div>
  `,
})
export class Convivencia {
  private readonly api = inject(GestionApi);
  private readonly conjunto = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly estados = NOMBRE_ESTADO_SANCION;
  protected readonly organos = NOMBRE_ORGANO;
  protected readonly origenes = NOMBRE_ORIGEN_SANCION;
  protected readonly listaEstados = Object.keys(NOMBRE_ESTADO_SANCION) as EstadoSancion[];
  protected readonly listaOrigenes = Object.keys(NOMBRE_ORIGEN_SANCION) as OrigenSancion[];
  protected readonly pesos = pesos;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly filtroEstado = signal<EstadoSancion | null>(null);
  protected readonly listado = signal<Proceso[]>([]);
  protected readonly tabla = new FiltroTabla<Proceso>(
    this.listado,
    [
      { clave: 'radicado', titulo: 'Radicado', valor: (p) => p.radicado, filtro: 'texto' },
      { clave: 'unidad', titulo: 'Unidad', valor: (p) => p.unidadEtiqueta, filtro: 'texto' },
      { clave: 'conducta', titulo: 'Conducta', valor: (p) => p.conducta },
      { clave: 'abierto', titulo: 'Abierto', valor: (p) => p.abiertoEn, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => NOMBRE_ESTADO_SANCION[p.estado] },
    ],
    (p) => `${p.articulo} ${NOMBRE_ORGANO[p.organoDecisor]}`,
  );
  protected readonly conductas = signal<Conducta[]>([]);
  protected readonly unidades = signal<Unidad[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    conductaId: ['', Validators.required],
    origen: ['ADMIN' as OrigenSancion, Validators.required],
    hechos: ['', Validators.required],
  });
  private readonly conductaId = signal('');
  protected readonly conducta = computed(
    () => this.conductas().find((c) => c.id === this.conductaId()) ?? null,
  );

  constructor() {
    this.formulario.controls.conductaId.valueChanges.subscribe((id) => this.conductaId.set(id));
    effect(() => {
      if (this.sesion.conjuntoActivoId() && this.esAdmin())
        untracked(() => void this.cargarCatalogos());
    });
    effect(() => {
      const estado = this.filtroEstado();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(estado));
    });
  }

  private async cargarCatalogos(): Promise<void> {
    try {
      const [conductas, unidades] = await Promise.all([
        this.api.conductas(),
        this.conjunto.unidades(),
      ]);
      this.conductas.set(conductas);
      this.unidades.set(unidades.filter((u) => u.activa));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async cargar(estado: EstadoSancion | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.listado.set(await this.api.procesos(estado));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async abrir(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const proceso = await this.api.abrirProceso({ ...v, hechos: v.hechos.trim(), pqrsId: null });
      await this.router.navigate(['/convivencia', proceso.id]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
