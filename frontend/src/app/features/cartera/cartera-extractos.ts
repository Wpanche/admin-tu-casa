import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { toSignal } from '@angular/core/rxjs-interop';
import { CarteraApi, type ColumnasExtracto } from '../../core/api/cartera-api';
import type {
  FormatoExtracto,
  ImportacionExtracto,
  MovimientoBancario,
  ResultadoImportacion,
} from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos, NOMBRE_FORMATO_EXTRACTO } from './formato-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

const FORMATOS = Object.keys(NOMBRE_FORMATO_EXTRACTO) as FormatoExtracto[];

/**
 * Importación de extractos bancarios y archivos de recaudo referenciado. Los recaudos con la
 * referencia de la unidad se aplican solos; los demás movimientos quedan para conciliar en la bandeja.
 */
@Component({
  selector: 'tc-cartera-extractos',
  imports: [CampoArchivo, 
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      @if (esAdmin()) {
        <form
          [formGroup]="formulario"
          class="flex max-w-3xl flex-col gap-1"
          (ngSubmit)="importar()"
        >
          <h2 class="m-0 text-lg">Importar archivo del banco</h2>
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <mat-form-field>
              <mat-label>Formato</mat-label>
              <mat-select formControlName="formato">
                @for (f of formatos; track f) {
                  <mat-option [value]="f">{{ nombres[f] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Banco</mat-label>
              <input matInput formControlName="banco" maxlength="80" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          @if (generico()) {
            <p class="m-0 text-sm">
              Escribe el nombre de cada columna tal como aparece en el encabezado del archivo.
            </p>
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
              <mat-form-field>
                <mat-label>Columna de fecha</mat-label>
                <input matInput formControlName="fecha" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Columna de valor (crédito)</mat-label>
                <input matInput formControlName="valor" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Columna de débito (opcional)</mat-label>
                <input matInput formControlName="debito" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Columna de descripción (opcional)</mat-label>
                <input matInput formControlName="descripcion" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Columna de referencia (opcional)</mat-label>
                <input matInput formControlName="referencia" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
          }
          <tc-campo-archivo
            etiqueta="Archivo de recaudo del banco"
            accept=".csv,.xlsx,.txt"
            [obligatorio]="true"
            [(archivo)]="archivo"
          />
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado() || !listo()">
              Importar
            </button>
          </div>
        </form>
      }
      @if (ocupado()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (resultado(); as r) {
        <p class="tc-aviso max-w-3xl" role="status">
          {{ r.importacion.lineas }} líneas leídas: {{ r.importacion.nuevas }} movimientos nuevos,
          {{ r.importacion.conciliadas }} pagos aplicados automáticamente,
          {{ r.repetidas }} repetidos de importaciones anteriores y {{ r.sinReferencia }} sin
          referencia de unidad.
        </p>
      }

      <section aria-labelledby="pendientes-titulo">
        <h2 id="pendientes-titulo" class="mb-1 text-lg">
          Movimientos sin conciliar ({{ pendientes().length }})
        </h2>
        @if (pendientes().length === 0) {
          <p>Todos los ingresos importados están conciliados.</p>
        } @else {
          <tc-barra-tabla [tabla]="tablaPendientes" etiqueta="Buscar por descripción o referencia" />
          <div class="tc-tabla-contenedor max-h-96" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="fecha" [tabla]="tablaPendientes">Fecha</th>
                  <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaPendientes">Valor</th>
                  <th scope="col" tcColumna="banco" [tabla]="tablaPendientes">Banco</th>
                  <th scope="col" tcColumna="descripcion" [tabla]="tablaPendientes">Descripción</th>
                  <th scope="col" tcColumna="referencia" [tabla]="tablaPendientes">Referencia</th>
                </tr>
              </thead>
              <tbody>
                @for (m of tablaPendientes.filas(); track m.id) {
                  <tr>
                    <td>{{ m.fecha | date: 'dd/MM/yyyy' }}</td>
                    <td class="tc-num">{{ pesos(m.valor) }}</td>
                    <td>{{ m.banco }}</td>
                    <td>{{ m.descripcion }}</td>
                    <td>{{ m.referenciaUnidad ?? m.referencia ?? '' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <section aria-labelledby="historial-titulo">
        <h2 id="historial-titulo" class="mb-1 text-lg">Importaciones</h2>
        @if (importaciones().length === 0) {
          <p>Aún no se han importado archivos.</p>
        } @else {
          <tc-barra-tabla [tabla]="tablaImportaciones" etiqueta="Buscar por banco o formato" />
          <div class="tc-tabla-contenedor" role="region" aria-label="Importaciones" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="fecha" [tabla]="tablaImportaciones">Fecha</th>
                <th scope="col" tcColumna="banco" [tabla]="tablaImportaciones">Banco</th>
                <th scope="col" tcColumna="formato" [tabla]="tablaImportaciones">Formato</th>
                <th scope="col" tcColumna="lineas" [tabla]="tablaImportaciones">Líneas</th>
                <th scope="col" tcColumna="nuevas" [tabla]="tablaImportaciones">Nuevas</th>
                <th scope="col" tcColumna="aplicadas" [tabla]="tablaImportaciones">Aplicadas</th>
              </tr>
            </thead>
            <tbody>
              @for (i of tablaImportaciones.filas(); track i.id) {
                <tr>
                  <td>{{ i.importadoEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                  <td>{{ i.banco }}</td>
                  <td>{{ nombres[i.formato] }}</td>
                  <td>{{ i.lineas }}</td>
                  <td>{{ i.nuevas }}</td>
                  <td>{{ i.conciliadas }}</td>
                </tr>
              }
            </tbody>
          </table>
          </div>
        }
      </section>
    </div>
  `,
})
export class CarteraExtractos implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  protected readonly formatos = FORMATOS;
  protected readonly nombres = NOMBRE_FORMATO_EXTRACTO;
  protected readonly pesos = formatearPesos;
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    formato: ['BANCOLOMBIA' as FormatoExtracto, Validators.required],
    banco: ['', [Validators.required, Validators.maxLength(80)]],
    fecha: [''],
    valor: [''],
    debito: [''],
    descripcion: [''],
    referencia: [''],
  });
  private readonly formato = toSignal(this.formulario.controls.formato.valueChanges, {
    initialValue: this.formulario.controls.formato.value,
  });
  protected readonly generico = computed(() => this.formato() === 'GENERICO_CSV');
  private readonly archivo = signal<File | null>(null);
  protected readonly resultado = signal<ResultadoImportacion | null>(null);
  protected readonly pendientes = signal<MovimientoBancario[]>([]);
  protected readonly importaciones = signal<ImportacionExtracto[]>([]);
  protected readonly tablaPendientes = new FiltroTabla<MovimientoBancario>(this.pendientes, [
    { clave: 'fecha', titulo: 'Fecha', valor: (m) => m.fecha, filtro: 'ninguno' },
    { clave: 'valor', titulo: 'Valor', valor: (m) => m.valor, filtro: 'ninguno' },
    { clave: 'banco', titulo: 'Banco', valor: (m) => m.banco },
    { clave: 'descripcion', titulo: 'Descripción', valor: (m) => m.descripcion, filtro: 'texto' },
    { clave: 'referencia', titulo: 'Referencia', valor: (m) => m.referenciaUnidad ?? m.referencia ?? '', filtro: 'texto' },
  ]);
  protected readonly tablaImportaciones = new FiltroTabla<ImportacionExtracto>(this.importaciones, [
    { clave: 'fecha', titulo: 'Fecha', valor: (i) => i.importadoEn, filtro: 'ninguno' },
    { clave: 'banco', titulo: 'Banco', valor: (i) => i.banco },
    { clave: 'formato', titulo: 'Formato', valor: (i) => NOMBRE_FORMATO_EXTRACTO[i.formato] },
    { clave: 'lineas', titulo: 'Líneas', valor: (i) => i.lineas, filtro: 'ninguno' },
    { clave: 'nuevas', titulo: 'Nuevas', valor: (i) => i.nuevas, filtro: 'ninguno' },
    { clave: 'aplicadas', titulo: 'Aplicadas', valor: (i) => i.conciliadas, filtro: 'ninguno' },
  ]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.cargar();
  }

  protected listo(): boolean {
    const v = this.formulario.getRawValue();
    const columnas = !this.generico() || (v.fecha.trim() !== '' && v.valor.trim() !== '');
    return this.formulario.valid && columnas && this.archivo() !== null;
  }

  private async cargar(): Promise<void> {
    try {
      const [pendientes, importaciones] = await Promise.all([
        this.api.movimientos(true),
        this.api.importaciones(),
      ]);
      this.pendientes.set(pendientes);
      this.importaciones.set(importaciones);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    }
  }

  protected async importar(): Promise<void> {
    const archivo = this.archivo();
    if (!archivo || !this.listo()) return;
    const v = this.formulario.getRawValue();
    const opcional = (texto: string): string | null => texto.trim() || null;
    const columnas: ColumnasExtracto | null = this.generico()
      ? {
          fecha: v.fecha.trim(),
          valor: v.valor.trim(),
          debito: opcional(v.debito),
          descripcion: opcional(v.descripcion),
          referencia: opcional(v.referencia),
        }
      : null;
    this.ocupado.set(true);
    this.error.set(null);
    this.resultado.set(null);
    try {
      this.resultado.set(
        await this.api.importarExtracto(v.formato, v.banco.trim(), archivo, columnas),
      );
      await this.cargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
