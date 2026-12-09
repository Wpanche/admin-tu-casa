import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AnunciosApi } from '../../core/api/anuncios-api';
import type { Anuncio } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  CLASE_ESTADO_ANUNCIO,
  caracteristicas,
  NOMBRE_ESTADO_ANUNCIO,
  NOMBRE_TIPO_ANUNCIO,
  precio,
} from './etiquetas-anuncios';
import { FotosAnuncio } from './fotos-anuncio';

/**
 * Anuncios de arriendo y venta que publican los propietarios. La administración los aprueba
 * antes de que salgan en la página pública, los rechaza con un motivo o retira los publicados.
 */
@Component({
  selector: 'tc-revision-anuncios',
  imports: [DatePipe, MatButtonModule, MatProgressBarModule, FotosAnuncio],
  template: `
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <p class="tc-secundario max-w-3xl pt-4">
      Los propietarios anuncian sus unidades desde «Arrendar o vender». Revisa que el texto y las
      fotos no muestren datos de otros residentes antes de aprobar.
      @if (pendientes() > 0) {
        <strong>{{ pendientes() }} por revisar.</strong>
      }
    </p>
    <ul class="m-0 flex max-w-4xl list-none flex-col gap-3 p-0">
      @for (a of anuncios(); track a.id) {
        <li class="tc-anuncio">
          <div class="flex flex-wrap items-baseline gap-x-3">
            <h2 class="m-0 min-w-0 flex-1 text-base font-medium">
              {{ tipo[a.tipo] }} · {{ a.titulo }}
            </h2>
            <span class="tc-pastilla" [class]="claseEstado[a.estado]">
              {{ estados[a.estado] }}
            </span>
          </div>
          <p class="tc-secundario m-0 text-sm">
            {{ a.unidadEtiqueta }} · {{ a.publicadoPorNombre }} · actualizado el
            {{ a.actualizadoEn | date: 'dd/MM/yyyy HH:mm' }}
          </p>
          <p class="m-0 text-sm">{{ precio(a) }} · {{ caracteristicas(a) }}</p>
          <p class="m-0 whitespace-pre-line">{{ a.descripcion }}</p>
          <p class="m-0 text-sm">
            Contacto: {{ a.contactoNombre }}
            @if (a.telefono) {
              · {{ a.telefono }}
            }
            @if (a.correo) {
              · {{ a.correo }}
            }
          </p>
          @if (a.estado === 'APROBADO' && a.venceEn) {
            <p class="m-0 text-sm">Publicado hasta el {{ a.venceEn | date: 'dd/MM/yyyy' }}.</p>
          }
          @if (a.motivoRechazo) {
            <p class="m-0 text-sm">Motivo del rechazo: {{ a.motivoRechazo }}</p>
          }
          @if (a.motivoRetiro) {
            <p class="m-0 text-sm">Motivo del retiro: {{ a.motivoRetiro }}</p>
          }
          <tc-fotos-anuncio [anuncio]="a" />
          @if (esAdmin() && (a.estado === 'PENDIENTE' || a.estado === 'APROBADO')) {
            <div class="flex flex-wrap items-center gap-2">
              <span class="flex-1"></span>
              @if (a.estado === 'PENDIENTE') {
                <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(a)">
                  Rechazar
                </button>
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aprobar(a)">
                  Aprobar
                </button>
              } @else {
                <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(a)">
                  Retirar de la página
                </button>
              }
            </div>
          }
        </li>
      } @empty {
        @if (!cargando()) {
          <li class="tc-vacio">Ningún propietario ha anunciado su unidad.</li>
        }
      }
    </ul>
  `,
  styles: `
    .tc-anuncio {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-md, 12px);
      background: var(--mat-sys-surface-container-lowest);
    }
  `,
})
export class RevisionAnuncios {
  readonly esAdmin = input.required<boolean>();

  private readonly api = inject(AnunciosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipo = NOMBRE_TIPO_ANUNCIO;
  protected readonly estados = NOMBRE_ESTADO_ANUNCIO;
  protected readonly claseEstado = CLASE_ESTADO_ANUNCIO;
  protected readonly caracteristicas = caracteristicas;
  protected readonly precio = precio;
  protected readonly anuncios = signal<Anuncio[]>([]);
  protected readonly pendientes = computed(
    () => this.anuncios().filter((a) => a.estado === 'PENDIENTE').length,
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.anuncios.set(await this.api.listar());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  private async resolver(accion: () => Promise<Anuncio>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      const resuelto = await accion();
      this.anuncios.update((todos) => todos.map((a) => (a.id === resuelto.id ? resuelto : a)));
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected aprobar(a: Anuncio): Promise<void> {
    return this.resolver(
      () => this.api.aprobar(a.id),
      'Anuncio publicado por 90 días; se le avisó al propietario.',
    );
  }

  protected async rechazar(a: Anuncio): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar «${a.titulo}»`,
      etiqueta: 'Qué debe corregir',
      descripcion: 'El propietario lo recibe y puede corregir el anuncio.',
      accion: 'Rechazar',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.rechazar(a.id, motivo.trim()),
      'Anuncio rechazado; el propietario recibió el motivo.',
    );
  }

  protected async retirar(a: Anuncio): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Retirar «${a.titulo}»`,
      etiqueta: 'Motivo',
      descripcion: 'Deja de verse en la página pública. El propietario recibe el motivo.',
      accion: 'Retirar',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.retirar(a.id, motivo.trim()),
      'Anuncio retirado; el propietario recibió el motivo.',
    );
  }
}
