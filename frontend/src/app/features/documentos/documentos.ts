import { DatePipe } from '@angular/common';
import { Component, type ElementRef, computed, effect, inject, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RegistrosApi } from '../../core/api/registros-api';
import type { CategoriaDocumento, Documento } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_CATEGORIA } from '../../shared/etiquetas';

/** Repositorio documental: reglamento, manual de convivencia, actas y estados financieros. */
@Component({
  selector: 'tc-documentos',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
  ],
  template: `
    <h1 class="text-2xl">Documentos</h1>
    <mat-form-field class="w-72">
      <mat-label>Categoría</mat-label>
      <mat-select [value]="categoria()" (valueChange)="categoria.set($event)">
        <mat-option [value]="null">Todas</mat-option>
        @for (c of categorias; track c[0]) {
          <mat-option [value]="c[0]">{{ c[1] }}</mat-option>
        }
      </mat-select>
    </mat-form-field>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <ul class="m-0 list-none p-0">
      @for (d of documentos(); track d.id) {
        <li class="flex flex-wrap items-center gap-2 border-b py-2">
          <div class="flex-1">
            <strong>{{ d.titulo }}</strong>
            <span class="block text-sm opacity-70">
              {{ nombres[d.categoria] }} · {{ d.creadoEn | date: 'dd/MM/yyyy' }}
              @if (esAdmin()) {
                · {{ d.visibleParaResidentes ? 'Visible para residentes' : 'Solo órganos de control' }}
              }
            </span>
          </div>
          <button mat-button type="button" (click)="descargar(d)"><mat-icon>download</mat-icon> Descargar</button>
          @if (esAdmin()) {
            <button mat-button type="button" (click)="cambiarVisibilidad(d)">
              {{ d.visibleParaResidentes ? 'Ocultar a residentes' : 'Publicar a residentes' }}
            </button>
            <button mat-button type="button" (click)="retirar(d)">Retirar</button>
          }
        </li>
      } @empty {
        @if (!cargando()) {
          <li>No hay documentos.</li>
        }
      }
    </ul>

    @if (esAdmin()) {
      <form class="mt-6 flex max-w-xl flex-col gap-1" (ngSubmit)="publicar()" aria-labelledby="publicar">
        <h2 id="publicar" class="text-lg">Publicar documento (PDF)</h2>
        <mat-form-field>
          <mat-label>Título</mat-label>
          <input matInput name="titulo" [(ngModel)]="nuevo.titulo" required maxlength="200" />
        </mat-form-field>
        <mat-form-field>
          <mat-label>Categoría</mat-label>
          <mat-select name="categoria" [(ngModel)]="nuevo.categoria" required>
            @for (c of categorias; track c[0]) {
              <mat-option [value]="c[0]">{{ c[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-checkbox name="visible" [(ngModel)]="nuevo.visible">Visible para residentes</mat-checkbox>
        <p class="m-0 text-sm">Los estados financieros nunca se muestran a arrendatarios.</p>
        <input #entradaArchivo type="file" accept="application/pdf" aria-label="Archivo PDF" (change)="elegir($event)" />
        <div>
          <button mat-flat-button type="submit" class="mt-2" [disabled]="!archivo() || !nuevo.titulo.trim() || ocupado()">
            Publicar
          </button>
        </div>
      </form>
    }
  `,
})
export class Documentos {
  private readonly api = inject(RegistrosApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);
  private readonly entradaArchivo = viewChild<ElementRef<HTMLInputElement>>('entradaArchivo');

  protected readonly nombres = NOMBRE_CATEGORIA;
  protected readonly categorias = Object.entries(NOMBRE_CATEGORIA) as [CategoriaDocumento, string][];
  protected readonly categoria = signal<CategoriaDocumento | null>(null);
  protected readonly documentos = signal<Documento[]>([]);
  protected readonly archivo = signal<File | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected nuevo: { titulo: string; categoria: CategoriaDocumento; visible: boolean } = {
    titulo: '',
    categoria: 'REGLAMENTO_PH',
    visible: true,
  };

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar(this.categoria());
    });
  }

  private async cargar(categoria: CategoriaDocumento | null): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.documentos.set(await this.api.documentos(categoria ?? undefined));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected elegir(evento: Event): void {
    this.archivo.set((evento.target as HTMLInputElement).files?.[0] ?? null);
  }

  protected async publicar(): Promise<void> {
    const archivo = this.archivo();
    if (!archivo) return;
    this.ocupado.set(true);
    try {
      await this.api.publicarDocumento(archivo, this.nuevo.titulo.trim(), this.nuevo.categoria, this.nuevo.visible);
      this.avisos.open('Documento publicado.', 'Cerrar', { duration: 4000 });
      this.nuevo = { ...this.nuevo, titulo: '' };
      this.archivo.set(null);
      // El campo de archivo conserva el PDF elegido aunque la señal quede vacía: se limpia
      // para que no parezca listo para publicarse otra vez.
      const entrada = this.entradaArchivo()?.nativeElement;
      if (entrada) entrada.value = '';
      await this.cargar(this.categoria());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async descargar(d: Documento): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.descargaDocumento(d.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async cambiarVisibilidad(d: Documento): Promise<void> {
    await this.accion(() =>
      this.api.actualizarDocumento(d.id, { titulo: d.titulo, visibleParaResidentes: !d.visibleParaResidentes }),
    );
  }

  protected async retirar(d: Documento): Promise<void> {
    const confirmado = await confirmar(this.dialogo, {
      titulo: 'Retirar documento',
      mensaje: `«${d.titulo}» dejará de estar disponible para todos en el repositorio documental.`,
      accion: 'Retirar',
    });
    if (!confirmado) return;
    await this.accion(() => this.api.retirarDocumento(d.id));
  }

  private async accion(ejecutar: () => Promise<unknown>): Promise<void> {
    try {
      await ejecutar();
      await this.cargar(this.categoria());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
