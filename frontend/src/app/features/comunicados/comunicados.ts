import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ComunidadApi } from '../../core/api/comunidad-api';
import type { CategoriaComunicado, Comunicado } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_CATEGORIA_COMUNICADO } from '../../shared/etiquetas';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';

/**
 * Muro de comunicados del conjunto. La administración publica (con fijados arriba y adjunto
 * opcional); todos los miembros leen. El contenido es texto plano: se respetan los saltos de
 * línea y no se interpreta HTML.
 */
@Component({
  selector: 'tc-comunicados',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCardModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    Vacio,
  ],
  template: `
    <h1 class="text-2xl">Comunicados</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (esAdmin()) {
      <section aria-labelledby="editor" class="mb-8 max-w-3xl">
        <h2 id="editor" class="text-lg">
          {{ editando() ? 'Editar comunicado' : 'Publicar un comunicado' }}
        </h2>
        <form [formGroup]="formulario" (ngSubmit)="guardar()" class="flex flex-col gap-1">
          <div class="flex flex-wrap gap-3">
            <mat-form-field class="flex-[2]">
              <mat-label>Título</mat-label>
              <input matInput formControlName="titulo" maxlength="150" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="flex-1">
              <mat-label>Categoría</mat-label>
              <mat-select formControlName="categoria">
                @for (c of listaCategorias; track c) {
                  <mat-option [value]="c">{{ categorias[c] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-form-field>
            <mat-label>Contenido</mat-label>
            <textarea matInput formControlName="contenido" rows="6" maxlength="10000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap items-center gap-3">
            <mat-checkbox formControlName="fijado">Fijar arriba del muro</mat-checkbox>
            @if (!editando()) {
              <label class="text-sm">
                Adjunto (PDF o imagen, opcional)
                <input
                  type="file"
                  accept="application/pdf,image/jpeg,image/png"
                  (change)="elegirAdjunto($event)"
                />
              </label>
            }
            <span class="flex-1"></span>
            @if (editando()) {
              <button mat-button type="button" (click)="cancelarEdicion()">Cancelar</button>
            }
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              {{ editando() ? 'Guardar' : 'Publicar' }}
            </button>
          </div>
          @if (!editando()) {
            <p class="m-0 text-sm">Se avisa a todos los miembros del conjunto.</p>
          }
        </form>
      </section>
    }

    <div class="mb-2 flex flex-wrap items-center gap-3">
      <h2 class="m-0 flex-1 text-lg">Muro</h2>
      <mat-form-field subscriptSizing="dynamic" class="w-48">
        <mat-label>Categoría</mat-label>
        <mat-select [value]="filtro()" (selectionChange)="filtro.set($event.value)">
          <mat-option [value]="null">Todas</mat-option>
          @for (c of listaCategorias; track c) {
            <mat-option [value]="c">{{ categorias[c] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    </div>
    <div class="flex max-w-3xl flex-col gap-3">
      @for (c of muro(); track c.id) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title>
              @if (c.fijado) {
                <mat-icon class="align-middle" aria-label="Fijado">push_pin</mat-icon>
              }
              {{ c.titulo }}
            </mat-card-title>
            <mat-card-subtitle>
              {{ categorias[c.categoria] }} · {{ c.autorNombre }} ·
              {{ c.publicadoEn | date: 'dd/MM/yyyy HH:mm' }}
              @if (c.editadoEn) {
                · editado
              }
            </mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="m-0 whitespace-pre-line">{{ c.contenido }}</p>
          </mat-card-content>
          @if (c.adjuntoNombre || esAdmin()) {
            <mat-card-actions>
              @if (c.adjuntoNombre) {
                <button mat-button type="button" (click)="adjunto(c)">
                  <mat-icon>attach_file</mat-icon>
                  {{ c.adjuntoNombre }}
                </button>
              }
              @if (esAdmin()) {
                <button mat-button type="button" (click)="editar(c)">Editar</button>
                <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(c)">
                  Retirar
                </button>
              }
            </mat-card-actions>
          }
        </mat-card>
      } @empty {
        <tc-vacio icono="campaign">No hay comunicados publicados.</tc-vacio>
      }
    </div>
  `,
})
export class Comunicados {
  private readonly api = inject(ComunidadApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly categorias = NOMBRE_CATEGORIA_COMUNICADO;
  protected readonly listaCategorias = Object.keys(
    NOMBRE_CATEGORIA_COMUNICADO,
  ) as CategoriaComunicado[];
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly filtro = signal<CategoriaComunicado | null>(null);
  protected readonly muro = signal<Comunicado[]>([]);
  protected readonly editando = signal<Comunicado | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private archivo: File | null = null;

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    titulo: ['', [Validators.required, Validators.maxLength(150)]],
    contenido: ['', [Validators.required, Validators.maxLength(10_000)]],
    categoria: ['GENERAL' as CategoriaComunicado, Validators.required],
    fijado: [false],
  });

  constructor() {
    effect(() => {
      const categoria = this.filtro();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(categoria));
    });
  }

  private async cargar(categoria: CategoriaComunicado | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.muro.set(await this.api.comunicados(categoria));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected elegirAdjunto(evento: Event): void {
    this.archivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
  }

  protected editar(c: Comunicado): void {
    this.editando.set(c);
    this.formulario.setValue({
      titulo: c.titulo,
      contenido: c.contenido,
      categoria: c.categoria,
      fijado: c.fijado,
    });
  }

  protected cancelarEdicion(): void {
    this.editando.set(null);
    this.formulario.reset({ categoria: 'GENERAL' });
  }

  protected async guardar(): Promise<void> {
    const v = this.formulario.getRawValue();
    const entrada = { ...v, titulo: v.titulo.trim(), contenido: v.contenido.trim() };
    const editando = this.editando();
    await this.ejecutar(async () => {
      if (editando) await this.api.editarComunicado(editando.id, entrada);
      else await this.api.publicar(entrada, this.archivo);
      this.archivo = null;
      this.cancelarEdicion();
      this.avisos.open(editando ? 'Comunicado actualizado.' : 'Comunicado publicado.', 'Cerrar', {
        duration: 4000,
      });
    });
  }

  protected async retirar(c: Comunicado): Promise<void> {
    await this.ejecutar(() => this.api.retirarComunicado(c.id));
  }

  protected async adjunto(c: Comunicado): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.adjuntoComunicado(c.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async ejecutar(accion: () => Promise<unknown>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      await this.cargar(this.filtro());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
