import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Acceso, CategoriaMinuta, Minuta as Entrada } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_CATEGORIA_MINUTA, NOMBRE_METODO, NOMBRE_TIPO_ACCESO } from '../../shared/etiquetas';
import { aFechaLocal, rangoDelDia } from '../../shared/fechas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

/** Minuta digital de portería (solo se agregan entradas) y registro de accesos, con filtros. */
@Component({
  selector: 'tc-minuta',
  imports: [SELECTOR_FECHA, CampoArchivo, 
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTabsModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Minuta de portería</h1>
    <div class="flex flex-wrap items-center gap-3">
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Día</mat-label>
        <input matInput [matDatepicker]="selectorFecha1" [ngModel]="dia()" (ngModelChange)="dia.set($event)" />
        <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
        <mat-datepicker #selectorFecha1 />
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic" class="w-56">
        <mat-label>Categoría</mat-label>
        <mat-select [value]="categoria()" (selectionChange)="categoria.set($event.value)">
          <mat-option [value]="null">Todas</mat-option>
          @for (c of categorias; track c) {
            <mat-option [value]="c">{{ nombres[c] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Minuta">
        @if (esGuarda()) {
          <form class="flex max-w-2xl flex-col gap-1 pt-4" (ngSubmit)="anotar()">
            <div class="flex flex-wrap gap-3">
              <mat-form-field class="w-56">
                <mat-label>Categoría</mat-label>
                <mat-select [(ngModel)]="nuevaCategoria" name="categoria" required>
                  @for (c of categorias; track c) {
                    <mat-option [value]="c">{{ nombres[c] }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <tc-campo-archivo etiqueta="Foto (opcional)" accept="image/*" capture="environment" [(archivo)]="foto" />
            </div>
            <mat-form-field>
              <mat-label>Descripción</mat-label>
              <textarea matInput rows="3" maxlength="2000" [(ngModel)]="descripcion" name="descripcion" required></textarea>
              <mat-hint>Las anotaciones no se pueden editar ni borrar.</mat-hint>
            </mat-form-field>
            <div class="mt-2">
              <button mat-flat-button type="submit" [disabled]="!nuevaCategoria || !descripcion.trim() || ocupado()">
                Anotar
              </button>
            </div>
          </form>
        }
        <ul class="mt-4 max-w-3xl list-none p-0">
          @for (e of entradas(); track e.id) {
            <li class="border-0 border-b border-solid border-[var(--mat-sys-outline-variant)] py-2">
              <p class="m-0 text-sm opacity-70">
                {{ e.creadoEn | date: 'HH:mm' }} · {{ nombres[e.categoria] }} · {{ e.guardaNombre }}
              </p>
              <p class="m-0 whitespace-pre-line">{{ e.descripcion }}</p>
              @if (e.tieneFoto) {
                <button mat-button type="button" (click)="verFoto(e)">Ver foto</button>
              }
            </li>
          } @empty {
            <li class="pt-2">Sin anotaciones ese día.</li>
          }
        </ul>
      </mat-tab>
      <mat-tab label="Accesos">
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por persona, placa o unidad" />
        <div class="tc-tabla-contenedor mt-4" role="region" aria-label="Minuta" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="entrada" [tabla]="tabla">Entrada</th>
              <th scope="col" tcColumna="salida" [tabla]="tabla">Salida</th>
              <th scope="col" tcColumna="persona" [tabla]="tabla">Persona</th>
              <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
              <th scope="col" tcColumna="validacion" [tabla]="tabla">Validación</th>
              <th scope="col" tcColumna="guarda" [tabla]="tabla">Guarda</th>
            </tr>
          </thead>
          <tbody>
            @for (a of tabla.filas(); track a.id) {
              <tr>
                <td>{{ a.horaEntrada | date: 'HH:mm' }}</td>
                <td>{{ a.horaSalida ? (a.horaSalida | date: 'HH:mm') : '—' }}</td>
                <td>
                  {{ a.nombrePersona ?? 'Datos anonimizados' }} · {{ tiposAcceso[a.tipo] }}
                  @if (a.placa) {
                    <span class="font-mono">· {{ a.placa }}</span>
                  }
                </td>
                <td>{{ a.unidadEtiqueta }}</td>
                <td>
                  {{ metodos[a.metodoValidacion] }}{{ a.documentoVerificado ? ' · documento verificado' : '' }}
                  @if (a.observaciones) {
                    <br /><span class="text-sm">{{ a.observaciones }}</span>
                  }
                </td>
                <td>{{ a.guardaNombre }}</td>
              </tr>
            } @empty {
              @if (accesos().length === 0) {
                <tr><td colspan="6">Sin accesos ese día.</td></tr>
              }
            }
          </tbody>
        </table>
        </div>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class Minuta {
  private readonly api = inject(PorteriaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly nombres = NOMBRE_CATEGORIA_MINUTA;
  protected readonly categorias = Object.keys(NOMBRE_CATEGORIA_MINUTA) as CategoriaMinuta[];
  protected readonly tiposAcceso = NOMBRE_TIPO_ACCESO;
  protected readonly metodos = NOMBRE_METODO;
  protected readonly esGuarda = computed(() => this.sesion.tieneRol('GUARD'));
  protected readonly dia = signal(aFechaLocal(new Date()));
  protected readonly categoria = signal<CategoriaMinuta | null>(null);
  protected readonly entradas = signal<Entrada[]>([]);
  protected readonly accesos = signal<Acceso[]>([]);
  protected readonly tabla = new FiltroTabla<Acceso>(
    this.accesos,
    [
      { clave: 'entrada', titulo: 'Entrada', valor: (a) => a.horaEntrada, filtro: 'ninguno' },
      { clave: 'salida', titulo: 'Salida', valor: (a) => a.horaSalida, filtro: 'ninguno' },
      {
        clave: 'persona',
        titulo: 'Persona',
        valor: (a) => `${a.nombrePersona ?? 'Datos anonimizados'} · ${NOMBRE_TIPO_ACCESO[a.tipo]}`,
        filtro: 'texto',
      },
      { clave: 'unidad', titulo: 'Unidad', valor: (a) => a.unidadEtiqueta, filtro: 'texto' },
      {
        clave: 'validacion',
        titulo: 'Validación',
        valor: (a) => NOMBRE_METODO[a.metodoValidacion] + (a.documentoVerificado ? ' · documento verificado' : ''),
      },
      { clave: 'guarda', titulo: 'Guarda', valor: (a) => a.guardaNombre },
    ],
    (a) => `${a.placa ?? ''} ${a.observaciones ?? ''}`,
  );
  protected readonly foto = signal<File | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected nuevaCategoria: CategoriaMinuta | null = null;
  protected descripcion = '';

  constructor() {
    effect(() => {
      const dia = this.dia();
      const categoria = this.categoria();
      if (this.sesion.conjuntoActivoId() && dia) untracked(() => void this.cargar(dia, categoria));
    });
  }

  private async cargar(dia: string, categoria: CategoriaMinuta | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const rango = rangoDelDia(dia);
      const [entradas, accesos] = await Promise.all([
        this.api.minuta({ ...rango, categoria: categoria ?? undefined }),
        this.api.accesos(rango),
      ]);
      this.entradas.set(entradas);
      this.accesos.set(accesos);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async anotar(): Promise<void> {
    if (!this.nuevaCategoria) return;
    this.ocupado.set(true);
    try {
      await this.api.anotar(this.nuevaCategoria, this.descripcion.trim(), this.foto());
      this.descripcion = '';
      this.foto.set(null);
      this.avisos.open('Anotación guardada.', 'Cerrar', { duration: 4000 });
      this.dia.set(aFechaLocal(new Date()));
      await this.cargar(this.dia(), this.categoria());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async verFoto(entrada: Entrada): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.fotoMinuta(entrada.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
