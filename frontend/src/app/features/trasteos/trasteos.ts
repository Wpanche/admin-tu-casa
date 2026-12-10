import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import type { EstadoTrasteo, TipoTrasteo, Trasteo } from '../../core/api/tipos';
import { TrasteosApi } from '../../core/api/trasteos-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_TRASTEO, NOMBRE_TIPO_TRASTEO } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { unidadesPropias } from '../visitas/unidades-propias';
import { DialogoTrasteoPorteria } from './dialogo-trasteo-porteria';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { MatTooltipModule } from '@angular/material/tooltip';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';
import { MatTimepickerModule } from '@angular/material/timepicker';

const DOCUMENTO = /^[A-Za-z0-9.\- ]{3,30}$/;

/**
 * Trasteos: el residente los solicita; la administración los aprueba o rechaza; portería ve los
 * del día, verifica el personal al iniciar y registra novedades al terminar.
 */
@Component({
  selector: 'tc-trasteos',
  imports: [
    MatTimepickerModule,
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    MatTooltipModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Trasteos</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esGuarda()) {
      <section aria-labelledby="del-dia" class="mb-8">
        <h2 id="del-dia" class="text-lg">Hoy</h2>
        <ul class="m-0 max-w-4xl list-none p-0">
          @for (t of delDia(); track t.id) {
            <li class="flex flex-wrap items-center gap-2 border-0 border-b border-solid border-[var(--mat-sys-outline-variant)] py-2">
              <span class="flex-1">
                <strong>{{ t.unidadEtiqueta }}</strong> · {{ tipos[t.tipo] }} · {{ t.horaInicio.slice(0, 5) }}–{{ t.horaFin.slice(0, 5) }}
                · <span class="font-mono">{{ t.placaVehiculo }}</span> · {{ t.personal.length }} personas · {{ estados[t.estado] }}
              </span>
              @if (t.estado === 'APROBADO') {
                <button mat-flat-button type="button" (click)="porteria(t, 'INICIO')">Iniciar</button>
              }
              @if (t.estado === 'EN_CURSO') {
                <button mat-flat-button type="button" (click)="porteria(t, 'FIN')">Terminar</button>
              }
            </li>
          } @empty {
            <li>No hay trasteos para hoy.</li>
          }
        </ul>
      </section>
    }

    @if (unidades().length > 0) {
      <section aria-labelledby="solicitar" class="mb-8 max-w-2xl">
        <h2 id="solicitar" class="text-lg">Solicitar un trasteo</h2>
        <form [formGroup]="formulario" (ngSubmit)="solicitar()" class="flex flex-col gap-1">
          <div class="flex flex-wrap gap-3">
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
            <mat-button-toggle-group formControlName="tipo" aria-label="Tipo de trasteo" class="self-center">
              @for (t of listaTipos; track t) {
                <mat-button-toggle [value]="t">{{ tipos[t] }}</mat-button-toggle>
              }
            </mat-button-toggle-group>
          </div>
          <div class="flex flex-wrap gap-3">
            <mat-form-field class="flex-1">
              <mat-label>Fecha</mat-label>
              <input matInput [matDatepicker]="selectorFecha1" formControlName="fecha" [min]="hoy" />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Desde</mat-label>
              <input matInput [matTimepicker]="selectorHora1" formControlName="horaInicio" />
              <mat-timepicker-toggle matIconSuffix [for]="selectorHora1" aria-label="Elegir la hora" />
              <mat-timepicker #selectorHora1 interval="30m" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Hasta</mat-label>
              <input matInput [matTimepicker]="selectorHora2" formControlName="horaFin" />
              <mat-timepicker-toggle matIconSuffix [for]="selectorHora2" aria-label="Elegir la hora" />
              <mat-timepicker #selectorHora2 interval="30m" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="flex flex-wrap gap-3">
            <mat-form-field class="flex-1">
              <mat-label>Placa del vehículo</mat-label>
              <input matInput formControlName="placaVehiculo" autocomplete="off" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Empresa de mudanzas (opcional)</mat-label>
              <input matInput formControlName="empresa" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <h3 class="m-0 text-base">Personal</h3>
          <div formArrayName="personal" class="flex flex-col">
            @for (p of personal.controls; track p; let i = $index) {
              <div [formGroupName]="i" class="flex flex-wrap items-center gap-3">
                <mat-form-field class="flex-1">
                  <mat-label>Nombre</mat-label>
                  <input matInput formControlName="nombre" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field class="flex-1">
                  <mat-label>Documento</mat-label>
                  <input matInput formControlName="documento" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <button mat-icon-button type="button" (click)="quitarPersona(i)" [disabled]="personal.length === 1" aria-label="Quitar persona" matTooltip="Quitar persona">
                  <mat-icon>remove_circle_outline</mat-icon>
                </button>
              </div>
            }
          </div>
          <div class="flex gap-2">
            <button mat-button type="button" (click)="agregarPersona()"><mat-icon>add</mat-icon> Agregar persona</button>
            <span class="flex-1"></span>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Solicitar</button>
          </div>
        </form>
      </section>
    }

    <section aria-labelledby="listado">
      <div class="flex flex-wrap items-center gap-3">
        <h2 id="listado" class="m-0 flex-1 text-lg">{{ esAdmin() ? 'Solicitudes' : 'Mis trasteos' }}</h2>
        @if (esAdmin()) {
          <mat-form-field subscriptSizing="dynamic" class="w-48">
            <mat-label>Estado</mat-label>
            <mat-select [value]="filtroEstado()" (selectionChange)="filtroEstado.set($event.value)">
              <mat-option [value]="null">Todos</mat-option>
              @for (e of listaEstados; track e) {
                <mat-option [value]="e">{{ estados[e] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        }
      </div>
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por unidad o placa" />
      <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Trasteos" tabindex="0">
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
            <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
            <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
            <th scope="col" tcColumna="vehiculo" [tabla]="tabla">Vehículo</th>
            <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
            <th scope="col"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (t of tabla.filas(); track t.id) {
            <tr>
              <td>{{ t.unidadEtiqueta }}<br /><span class="text-sm">{{ t.solicitadoPorNombre }}</span></td>
              <td>{{ t.fecha | date: 'dd/MM/yyyy' }} {{ t.horaInicio.slice(0, 5) }}–{{ t.horaFin.slice(0, 5) }}</td>
              <td>{{ tipos[t.tipo] }}</td>
              <td><span class="font-mono">{{ t.placaVehiculo }}</span> · {{ t.personal.length }} personas</td>
              <td>
                {{ estados[t.estado] }}
                @if (t.motivoRechazo) {
                  <br /><span class="text-sm">{{ t.motivoRechazo }}</span>
                }
                @if (t.novedadesDanos) {
                  <br /><span class="tc-error text-sm">Novedad: {{ t.novedadesDanos }}</span>
                }
              </td>
              <td class="whitespace-nowrap">
                @if (esAdmin() && t.estado === 'SOLICITADO') {
                  <button mat-flat-button type="button" [disabled]="ocupado()" (click)="resolver(t, true)">Aprobar</button>
                  <button mat-button type="button" [disabled]="ocupado()" (click)="resolver(t, false)">Rechazar</button>
                }
                @if (!esAdmin() && (t.estado === 'SOLICITADO' || t.estado === 'APROBADO')) {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar(t)">Cancelar</button>
                }
                @if (t.tieneFotoNovedad) {
                  <button mat-button type="button" (click)="foto(t)">Foto</button>
                }
              </td>
            </tr>
          } @empty {
            @if (listado().length === 0) {
              <tr><td colspan="6">Sin trasteos.</td></tr>
            }
          }
        </tbody>
      </table>
      </div>
    </section>
  `,
})
export class Trasteos {
  private readonly api = inject(TrasteosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly tipos = NOMBRE_TIPO_TRASTEO;
  protected readonly estados = NOMBRE_ESTADO_TRASTEO;
  protected readonly listaTipos = Object.keys(NOMBRE_TIPO_TRASTEO) as TipoTrasteo[];
  protected readonly listaEstados = Object.keys(NOMBRE_ESTADO_TRASTEO) as EstadoTrasteo[];
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly unidades = unidadesPropias();
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly esGuarda = computed(() => this.sesion.tieneRol('GUARD'));
  protected readonly filtroEstado = signal<EstadoTrasteo | null>('SOLICITADO');
  protected readonly listado = signal<Trasteo[]>([]);
  protected readonly tabla = new FiltroTabla<Trasteo>(
    this.listado,
    [
      { clave: 'unidad', titulo: 'Unidad', valor: (t) => t.unidadEtiqueta, filtro: 'texto' },
      { clave: 'fecha', titulo: 'Fecha', valor: (t) => `${t.fecha}T${t.horaInicio}`, filtro: 'ninguno' },
      { clave: 'tipo', titulo: 'Tipo', valor: (t) => NOMBRE_TIPO_TRASTEO[t.tipo] },
      { clave: 'vehiculo', titulo: 'Vehículo', valor: (t) => t.placaVehiculo, filtro: 'texto' },
      { clave: 'estado', titulo: 'Estado', valor: (t) => NOMBRE_ESTADO_TRASTEO[t.estado] },
    ],
    (t) => `${t.solicitadoPorNombre} ${t.motivoRechazo ?? ''} ${t.novedadesDanos ?? ''}`,
  );
  protected readonly delDia = signal<Trasteo[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = this.fb.group({
    unidadId: ['', Validators.required],
    tipo: ['ENTRADA' as TipoTrasteo, Validators.required],
    fecha: ['', Validators.required],
    horaInicio: ['', Validators.required],
    horaFin: ['', Validators.required],
    placaVehiculo: ['', [Validators.required, Validators.maxLength(10)]],
    empresa: [''],
    personal: this.fb.array([this.nuevaPersona()]),
  });

  protected get personal() {
    return this.formulario.controls.personal;
  }

  constructor() {
    effect(() => {
      const unidades = this.unidades();
      if (unidades.length > 0 && !unidades.some((u) => u.id === this.formulario.controls.unidadId.value)) {
        this.formulario.controls.unidadId.setValue(unidades[0].id);
      }
    });
    effect(() => {
      const estado = this.esAdmin() ? this.filtroEstado() : null;
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(estado));
    });
  }

  private nuevaPersona() {
    return this.fb.group({
      nombre: ['', [Validators.required, Validators.maxLength(200)]],
      documento: ['', [Validators.required, Validators.pattern(DOCUMENTO)]],
    });
  }

  protected agregarPersona(): void {
    this.personal.push(this.nuevaPersona());
  }

  protected quitarPersona(indice: number): void {
    this.personal.removeAt(indice);
  }

  private async cargar(estado: EstadoTrasteo | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [listado, delDia] = await Promise.all([
        this.api.listar({ estado: estado ?? undefined }),
        this.esGuarda() ? this.api.delDia() : Promise.resolve([]),
      ]);
      this.listado.set(listado);
      this.delDia.set(delDia);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private recargar(): Promise<void> {
    return this.cargar(this.esAdmin() ? this.filtroEstado() : null);
  }

  protected async solicitar(): Promise<void> {
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      await this.api.solicitar({
        unidadId: v.unidadId,
        tipo: v.tipo,
        fecha: v.fecha,
        horaInicio: v.horaInicio,
        horaFin: v.horaFin,
        placaVehiculo: v.placaVehiculo.replace(/[\s-]/g, '').toUpperCase(),
        empresa: v.empresa.trim() || null,
        personal: v.personal.map((p) => ({
          nombre: p.nombre.trim(),
          documento: p.documento.replace(/[.\-\s]/g, '').toUpperCase(),
        })),
      });
      this.personal.clear();
      this.personal.push(this.nuevaPersona());
      this.formulario.reset({ unidadId: v.unidadId, tipo: v.tipo });
      this.avisos.open('Trasteo solicitado.', 'Cerrar', { duration: 4000 });
    });
  }

  protected async resolver(trasteo: Trasteo, aprobar: boolean): Promise<void> {
    let motivo: string | null = null;
    if (!aprobar) {
      motivo = await pedirTexto(this.dialogo, {
        titulo: 'Rechazar trasteo',
        etiqueta: 'Motivo (se envía al residente)',
        accion: 'Rechazar',
        obligatorio: true,
      });
      if (motivo === null) return;
    }
    await this.ejecutar(() => this.api.resolver(trasteo.id, aprobar, motivo));
  }

  protected async cancelar(trasteo: Trasteo): Promise<void> {
    await this.ejecutar(() => this.api.cancelar(trasteo.id));
  }

  protected async porteria(trasteo: Trasteo, accion: 'INICIO' | 'FIN'): Promise<void> {
    const resultado = await firstValueFrom(
      this.dialogo
        .open(DialogoTrasteoPorteria, { data: { trasteo, accion }, width: '100%', maxWidth: '560px' })
        .afterClosed(),
    );
    if (resultado) await this.recargar();
  }

  protected async foto(trasteo: Trasteo): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.foto(trasteo.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async ejecutar(accion: () => Promise<unknown>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      await this.recargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
