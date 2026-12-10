import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { Router, RouterLink } from '@angular/router';
import { LicitacionesApi } from '../../core/api/licitaciones-api';
import type { CategoriaEgreso, ResumenLicitacion } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaHoraLocal, desdeFechaHoraLocal } from '../../shared/fechas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { CLASE_ESTADO_LICITACION, NOMBRE_ESTADO_LICITACION } from './etiquetas-licitaciones';
import { RegistrosProveedor } from './registros-proveedor';

/**
 * Licitaciones del conjunto: la administración invita proveedores, las propuestas quedan
 * selladas hasta el cierre y el consejo vota cuando hay que justificar la elección. En la otra
 * pestaña, los proveedores que se registraron desde la página pública.
 */
@Component({
  selector: 'tc-licitaciones',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTabsModule,
    VALIDACION,
    RegistrosProveedor,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Licitaciones y proveedores</h1>
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Licitaciones">
        <ng-template matTabContent>
          @if (cargando()) {
            <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
          }
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          @if (esAdmin()) {
            <section aria-labelledby="nueva-licitacion" class="mb-8 max-w-3xl pt-4">
              <h2 id="nueva-licitacion" class="text-lg">Nueva licitación</h2>
              @if (categorias().length === 0) {
                <p class="tc-aviso">
                  Configura primero las categorías de gasto (Configuración → Egresos).
                </p>
              }
              <form [formGroup]="formulario" (ngSubmit)="crear()" class="flex flex-col gap-1">
                <mat-form-field>
                  <mat-label>Título</mat-label>
                  <input matInput formControlName="titulo" maxlength="150" />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field>
                  <mat-label>Qué se necesita</mat-label>
                  <textarea
                    matInput
                    formControlName="descripcion"
                    rows="4"
                    maxlength="4000"
                  ></textarea>
                  <mat-hint>Alcance, cantidades, condiciones y forma de pago</mat-hint>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
                  <mat-form-field>
                    <mat-label>Categoría de gasto</mat-label>
                    <mat-select formControlName="categoriaId">
                      @for (c of categorias(); track c.id) {
                        <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
                      }
                    </mat-select>
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Recibe propuestas hasta</mat-label>
                    <input matInput type="datetime-local" formControlName="cierraEn" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                </div>
                <mat-checkbox formControlName="publica">
                  Mostrarla en la página pública del conjunto
                </mat-checkbox>
                <div class="flex justify-end">
                  <button mat-flat-button type="submit" [disabled]="ocupado()">
                    Crear borrador
                  </button>
                </div>
              </form>
            </section>
          }

          <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar licitación" />
          <div
            class="tc-tabla-contenedor mt-4"
            role="region"
            aria-label="Licitaciones"
            tabindex="0"
          >
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="titulo" [tabla]="tabla">Licitación</th>
                  <th scope="col" tcColumna="categoria" [tabla]="tabla">Categoría</th>
                  <th scope="col" tcColumna="cierra" [tabla]="tabla">Cierra</th>
                  <th scope="col" class="tc-num" tcColumna="invitados" [tabla]="tabla">Invitados</th>
                  <th scope="col" class="tc-num" tcColumna="propuestas" [tabla]="tabla">Propuestas</th>
                  <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                </tr>
              </thead>
              <tbody>
                @for (l of tabla.filas(); track l.id) {
                  <tr>
                    <td>
                      <a [routerLink]="['/licitaciones', l.id]">{{ l.titulo }}</a>
                    </td>
                    <td>{{ l.categoriaNombre }}</td>
                    <td>{{ l.cierraEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                    <td class="tc-num">{{ l.invitados }}</td>
                    <td class="tc-num">{{ l.recibidas }}</td>
                    <td>
                      <span class="tc-pastilla" [class]="claseEstado[l.estado]">{{
                        estados[l.estado]
                      }}</span>
                    </td>
                  </tr>
                } @empty {
                  @if (licitaciones().length === 0) {
                    <tr>
                      <td colspan="6">Todavía no hay licitaciones.</td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>
        </ng-template>
      </mat-tab>
      <mat-tab label="Registros de proveedores">
        <ng-template matTabContent>
          <tc-registros-proveedor [esAdmin]="esAdmin()" />
        </ng-template>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class Licitaciones {
  private readonly api = inject(LicitacionesApi);
  private readonly transparencia = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly router = inject(Router);

  protected readonly estados = NOMBRE_ESTADO_LICITACION;
  protected readonly claseEstado = CLASE_ESTADO_LICITACION;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly licitaciones = signal<ResumenLicitacion[]>([]);
  protected readonly tabla = new FiltroTabla<ResumenLicitacion>(this.licitaciones, [
    { clave: 'titulo', titulo: 'Licitación', valor: (l) => l.titulo, filtro: 'texto' },
    { clave: 'categoria', titulo: 'Categoría', valor: (l) => l.categoriaNombre },
    { clave: 'cierra', titulo: 'Cierra', valor: (l) => l.cierraEn, filtro: 'ninguno' },
    { clave: 'invitados', titulo: 'Invitados', valor: (l) => l.invitados, filtro: 'ninguno' },
    { clave: 'propuestas', titulo: 'Propuestas', valor: (l) => l.recibidas, filtro: 'ninguno' },
    { clave: 'estado', titulo: 'Estado', valor: (l) => NOMBRE_ESTADO_LICITACION[l.estado] },
  ]);
  protected readonly categorias = signal<CategoriaEgreso[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    titulo: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(150)]],
    descripcion: ['', [Validators.required, Validators.minLength(20), Validators.maxLength(4000)]],
    categoriaId: ['', Validators.required],
    cierraEn: [aFechaHoraLocal(new Date(Date.now() + 7 * 86_400_000)), Validators.required],
    publica: [true],
  });

  constructor() {
    effect(() => {
      if (!this.sesion.conjuntoActivoId()) return;
      untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.licitaciones.set(await this.api.listar());
      if (this.esAdmin()) {
        this.categorias.set((await this.transparencia.categorias()).filter((c) => c.activa));
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async crear(): Promise<void> {
    if (this.formulario.invalid) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const id = await this.api.crear({
        titulo: v.titulo.trim(),
        descripcion: v.descripcion.trim(),
        categoriaId: v.categoriaId,
        publica: v.publica,
        cierraEn: desdeFechaHoraLocal(v.cierraEn),
      });
      this.avisos.open('Borrador creado. Revísalo, ábrelo e invita proveedores.', 'Cerrar', {
        duration: 5000,
      });
      await this.router.navigate(['/licitaciones', id]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
