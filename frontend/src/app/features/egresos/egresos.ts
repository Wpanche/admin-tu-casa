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
import { GestionApi } from '../../core/api/gestion-api';
import type {
  CategoriaEgreso,
  Egreso,
  EstadoEgreso,
  MedioPagoEgreso,
  Proveedor,
} from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos } from '../cartera/formato-cartera';
import {
  NOMBRE_ESTADO_EGRESO,
  NOMBRE_MEDIO_PAGO_EGRESO,
} from '../transparencia/etiquetas-transparencia';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

/**
 * Egresos del conjunto: la administración los registra con su soporte y los envía al consejo;
 * el consejo los aprueba o rechaza; auditoría y revisoría los consultan.
 */
@Component({
  selector: 'tc-egresos',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Egresos</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esAdmin()) {
      <section aria-labelledby="registrar" class="mb-8 max-w-3xl">
        <h2 id="registrar" class="text-lg">Registrar un egreso</h2>
        @if (categorias().length === 0) {
          <p class="tc-aviso">
            Configura primero las categorías de gasto (Configuración → Egresos).
          </p>
        }
        <form [formGroup]="formulario" (ngSubmit)="registrar()" class="flex flex-col gap-1">
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
            <mat-form-field>
              <mat-label>Fecha</mat-label>
              <input matInput [matDatepicker]="selectorFecha1" formControlName="fecha" />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Categoría</mat-label>
              <mat-select formControlName="categoriaId">
                @for (c of categorias(); track c.id) {
                  <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Proveedor</mat-label>
              <mat-select formControlName="proveedorId">
                @for (p of proveedores(); track p.id) {
                  <mat-option [value]="p.id">{{ p.nombre }} ({{ p.nit }})</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Valor</mat-label>
              <span matTextPrefix>$&nbsp;</span>
              <input tcPesos matInput formControlName="valor" min="1" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Medio de pago</mat-label>
              <mat-select formControlName="medioPago">
                @for (m of medios; track m[0]) {
                  <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-form-field>
            <mat-label>Descripción</mat-label>
            <textarea matInput formControlName="descripcion" rows="2" maxlength="1000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap items-center gap-3">
            <tc-campo-archivo
              class="basis-full"
              etiqueta="Soporte (factura o cuenta de cobro)"
              accept="application/pdf,image/jpeg,image/png"
              [obligatorio]="true"
              [(archivo)]="soporte"
            />
            <span class="flex-1"></span>
            <button mat-flat-button type="submit" [disabled]="!soporte() || ocupado()">
              Registrar
            </button>
          </div>
        </form>
      </section>
    }

    <section aria-labelledby="listado">
      <div class="flex flex-wrap items-center gap-3">
        <h2 id="listado" class="m-0 flex-1 text-lg">Egresos registrados</h2>
        <mat-form-field subscriptSizing="dynamic" class="w-64">
          <mat-label>Estado</mat-label>
          <mat-select [value]="filtro()" (selectionChange)="filtro.set($event.value)">
            <mat-option [value]="null">Todos</mat-option>
            @for (e of estados; track e[0]) {
              <mat-option [value]="e[0]">{{ e[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
      </div>
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por número, proveedor o concepto" />
      <div
        class="tc-tabla-contenedor mt-2"
        role="region"
        aria-label="Egresos registrados"
        tabindex="0"
      >
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="numero" [tabla]="tabla">Número</th>
              <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
              <th scope="col" tcColumna="proveedor" [tabla]="tabla">Proveedor y concepto</th>
              <th scope="col" tcColumna="categoria" [tabla]="tabla">Categoría</th>
              <th scope="col" class="text-right tc-num" tcColumna="valor" [tabla]="tabla">Valor</th>
              <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
            </tr>
          </thead>
          <tbody>
            @for (e of tabla.filas(); track e.id) {
              <tr>
                <td>
                  <a [routerLink]="['/egresos', e.id]" class="font-mono"
                    >{{ e.anio }}-{{ e.numero }}</a
                  >
                </td>
                <td>{{ e.fecha | date: 'dd/MM/yyyy' }}</td>
                <td>
                  {{ e.proveedorNombre }}<br /><span class="text-sm">{{ e.descripcion }}</span>
                </td>
                <td>{{ e.categoriaNombre }}</td>
                <td class="tc-num">{{ pesos(e.valor) }}</td>
                <td>
                  {{ nombreEstado[e.estado] }}
                  @if (e.urgente) {
                    <br /><span class="text-sm">Pago urgente</span>
                  }
                </td>
              </tr>
            } @empty {
              @if (egresos().length === 0) {
                <tr>
                  <td colspan="6">Sin egresos.</td>
                </tr>
              }
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class Egresos {
  private readonly api = inject(TransparenciaApi);
  private readonly gestion = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly nombreEstado = NOMBRE_ESTADO_EGRESO;
  protected readonly estados = Object.entries(NOMBRE_ESTADO_EGRESO) as [EstadoEgreso, string][];
  protected readonly medios = Object.entries(NOMBRE_MEDIO_PAGO_EGRESO) as [
    MedioPagoEgreso,
    string,
  ][];
  protected readonly pesos = formatearPesos;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly filtro = signal<EstadoEgreso | null>(null);
  protected readonly egresos = signal<Egreso[]>([]);
  protected readonly tabla = new FiltroTabla<Egreso>(
    this.egresos,
    [
      { clave: 'numero', titulo: 'Número', valor: (e) => `${e.anio}-${e.numero}`, filtro: 'texto' },
      { clave: 'fecha', titulo: 'Fecha', valor: (e) => e.fecha, filtro: 'ninguno' },
      { clave: 'proveedor', titulo: 'Proveedor', valor: (e) => e.proveedorNombre, filtro: 'texto' },
      { clave: 'categoria', titulo: 'Categoría', valor: (e) => e.categoriaNombre },
      { clave: 'valor', titulo: 'Valor', valor: (e) => e.valor, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (e) => NOMBRE_ESTADO_EGRESO[e.estado] },
    ],
    (e) => `${e.descripcion} ${e.urgente ? 'Pago urgente' : ''}`,
  );
  protected readonly categorias = signal<CategoriaEgreso[]>([]);
  protected readonly proveedores = signal<Proveedor[]>([]);
  protected readonly soporte = signal<File | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    fecha: [aFechaLocal(new Date()), Validators.required],
    categoriaId: ['', Validators.required],
    proveedorId: ['', Validators.required],
    valor: [0, [Validators.required, Validators.min(1)]],
    medioPago: ['TRANSFERENCIA' as MedioPagoEgreso, Validators.required],
    descripcion: ['', [Validators.required, Validators.maxLength(1000)]],
  });

  constructor() {
    effect(() => {
      if (!this.sesion.conjuntoActivoId()) return;
      const filtro = this.filtro();
      untracked(() => void this.cargar(filtro));
    });
  }

  private async cargar(filtro: EstadoEgreso | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.egresos.set(await this.api.egresos(filtro ? [filtro] : []));
      if (this.esAdmin()) {
        const [categorias, proveedores] = await Promise.all([
          this.api.categorias(),
          this.gestion.proveedores(),
        ]);
        this.categorias.set(categorias.filter((c) => c.activa));
        this.proveedores.set(proveedores.filter((p) => p.activo));
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async registrar(): Promise<void> {
    const soporte = this.soporte();
    if (!soporte) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const egreso = await this.api.registrarEgreso({
        ...v,
        descripcion: v.descripcion.trim(),
        valor: Number(v.valor),
        soporte,
      });
      this.avisos.open('Egreso registrado. Revísalo y envíalo al consejo.', 'Cerrar', {
        duration: 5000,
      });
      await this.router.navigate(['/egresos', egreso.id]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
