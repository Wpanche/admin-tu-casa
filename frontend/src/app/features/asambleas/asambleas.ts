import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { AsambleasApi } from '../../core/api/asambleas-api';
import { ErrorApi } from '../../core/api/tipos';
import type { Asamblea, ConvocatoriaAsamblea } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { Vacio } from '../../shared/vacio';
import {
  CLASE_ESTADO_ASAMBLEA,
  NOMBRE_ESTADO_ASAMBLEA,
  NOMBRE_MODALIDAD,
  NOMBRE_TIPO_ASAMBLEA,
} from './etiquetas-asambleas';
import { FormularioConvocatoria } from './formulario-convocatoria';

/**
 * Asambleas del conjunto: la administración convoca; los propietarios (y sus apoderados)
 * ven la convocatoria, dan poder y participan; el consejo y los órganos de control consultan.
 */
@Component({
  selector: 'tc-asambleas',
  imports: [
    DatePipe,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    FormularioConvocatoria,
    Vacio,
  ],
  template: `
    <div class="flex flex-wrap items-center gap-3">
      <h1 class="m-0 flex-1 text-2xl">Asambleas</h1>
      @if (esAdmin() && !convocando()) {
        <button mat-flat-button type="button" (click)="convocando.set(true)">
          <mat-icon aria-hidden="true">add</mat-icon> Convocar asamblea
        </button>
      }
    </div>
    <p class="tc-secundario mt-2 max-w-3xl">
      La convocatoria llega a todos los propietarios. Quien no pueda asistir da su poder desde la
      app. Durante la reunión el quórum se mide con los coeficientes presentes y cada votación deja
      constancia del quórum al abrirla y al cerrarla.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (convocando()) {
      <section class="tc-tarjeta max-w-3xl" aria-labelledby="titulo-convocar">
        <h2 id="titulo-convocar" class="tc-titulo-seccion mt-0">
          {{ previa() ? 'Convocar la segunda reunión' : 'Convocar asamblea' }}
        </h2>
        <tc-formulario-convocatoria
          [ocupado]="ocupado()"
          [previaId]="previa() ?? null"
          (enviar)="convocar($event)"
          (cancelar)="cerrarFormulario()"
        />
      </section>
    }

    @if (asambleas().length === 0 && !cargando()) {
      <tc-vacio icono="groups">
        @if (esAdmin()) {
          No hay asambleas. Convoca la primera con «Convocar asamblea».
        } @else {
          No hay asambleas convocadas.
        }
      </tc-vacio>
    } @else {
      <ul class="m-0 mt-4 flex max-w-3xl list-none flex-col gap-2 p-0">
        @for (a of asambleas(); track a.id) {
          <li>
            <a class="tc-asamblea" [routerLink]="['/asambleas', a.id]">
              <span class="flex flex-wrap items-baseline gap-x-3">
                <span class="flex-1 font-medium">{{ a.titulo }}</span>
                <span class="tc-pastilla" [class]="claseEstado[a.estado]">{{
                  estados[a.estado]
                }}</span>
              </span>
              <span class="tc-secundario text-sm">
                {{ tipos[a.tipo] }}
                @if (a.convocatoria === 'SEGUNDA') {
                  (segunda convocatoria)
                }
                · {{ a.fechaHora | date: "d 'de' MMMM 'de' y, h:mm a" }} ·
                {{ modalidades[a.modalidad] }}
              </span>
            </a>
          </li>
        }
      </ul>
    }
  `,
  styles: `
    .tc-asamblea {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 12px;
      background: var(--mat-sys-surface-container-lowest);
      color: inherit;
      text-decoration: none;
    }

    .tc-asamblea:hover {
      background: var(--mat-sys-surface-container-low);
    }
  `,
})
export class Asambleas {
  /** `?previa=<id>`: abre la convocatoria de la segunda reunión de esa asamblea. */
  readonly previa = input<string>();

  private readonly api = inject(AsambleasApi);
  private readonly sesion = inject(SesionService);
  private readonly aviso = inject(MatSnackBar);
  private readonly router = inject(Router);

  protected readonly tipos = NOMBRE_TIPO_ASAMBLEA;
  protected readonly estados = NOMBRE_ESTADO_ASAMBLEA;
  protected readonly claseEstado = CLASE_ESTADO_ASAMBLEA;
  protected readonly modalidades = NOMBRE_MODALIDAD;

  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly convocando = signal(false);
  protected readonly asambleas = signal<Asamblea[]>([]);
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));

  constructor() {
    void this.cargar();
    effect(() => {
      if (this.previa() && this.esAdmin()) untracked(() => this.convocando.set(true));
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      this.asambleas.set(await this.api.listar());
    } catch (error) {
      this.error.set(
        error instanceof ErrorApi && error.estado === 403
          ? 'Las asambleas son para los propietarios y sus apoderados.'
          : mensajeDeError(error),
      );
    } finally {
      this.cargando.set(false);
    }
  }

  protected cerrarFormulario(): void {
    this.convocando.set(false);
    if (this.previa()) void this.router.navigate(['/asambleas']);
  }

  protected async convocar(datos: ConvocatoriaAsamblea): Promise<void> {
    this.ocupado.set(true);
    try {
      const asamblea = await this.api.convocar(datos);
      this.aviso.open('Asamblea convocada. Se avisó a los propietarios.', 'Cerrar', {
        duration: 5000,
      });
      await this.router.navigate(['/asambleas', asamblea.id]);
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
