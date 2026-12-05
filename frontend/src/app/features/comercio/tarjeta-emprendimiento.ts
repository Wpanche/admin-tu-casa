import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { ComercioApi } from '../../core/api/comercio-api';
import type { Emprendimiento } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import {
  CLASE_ESTADO_EMPRENDIMIENTO,
  enlacesDeContacto,
  NOMBRE_ESTADO_EMPRENDIMIENTO,
  NOMBRE_ORIGEN,
} from './etiquetas-comercio';

/**
 * Un emprendimiento: qué ofrece y cómo contactar a quien lo atiende. La unidad solo aparece si
 * el emprendedor la autorizó. Las acciones (aprobar, reportar…) las proyecta la pantalla.
 */
@Component({
  selector: 'tc-tarjeta-emprendimiento',
  imports: [DatePipe, MatButtonModule, MatIconModule],
  template: `
    <article class="tc-emprendimiento" [attr.aria-labelledby]="'emp-' + emprendimiento().id">
      <header class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h3 [id]="'emp-' + emprendimiento().id" class="tc-titulo-seccion m-0 flex-1">
          {{ emprendimiento().nombre }}
        </h3>
        @if (conEstado()) {
          <span class="tc-pastilla" [class]="claseEstado[emprendimiento().estado]">{{
            estados[emprendimiento().estado]
          }}</span>
        }
      </header>
      <p class="tc-secundario m-0">
        {{ emprendimiento().categoriaNombre }} · {{ origenes[emprendimiento().origen] }} ·
        {{ emprendimiento().responsableNombre }}
        @if (emprendimiento().unidadEtiqueta) {
          · {{ emprendimiento().unidadEtiqueta }}
        }
      </p>
      <p class="m-0">{{ emprendimiento().descripcion }}</p>
      @if (emprendimiento().horario) {
        <p class="tc-secundario m-0">Horario: {{ emprendimiento().horario }}</p>
      }
      @if (emprendimiento().motivo && emprendimiento().estado !== 'PUBLICADO') {
        <p class="tc-aviso m-0 text-sm">{{ emprendimiento().motivo }}</p>
      }
      @if (emprendimiento().publicadoPorNombre) {
        <p class="tc-secundario m-0">
          Publicado por {{ emprendimiento().publicadoPorNombre }} el
          {{ emprendimiento().creadoEn | date: "d 'de' MMMM" }}
        </p>
      }
      @if (fotos().length > 0) {
        <ul class="tc-fotos">
          @for (f of fotos(); track f) {
            <li><img [src]="f" [alt]="'Foto de ' + emprendimiento().nombre" loading="lazy" /></li>
          }
        </ul>
      }
      @if (errorFotos()) {
        <p class="tc-error m-0 text-sm" role="alert">{{ errorFotos() }}</p>
      }
      <div class="flex flex-wrap items-center gap-2">
        @for (enlace of enlaces(); track enlace.tipo) {
          <a mat-stroked-button [href]="enlace.url" target="_blank" rel="noopener noreferrer">
            <mat-icon aria-hidden="true">{{ enlace.icono }}</mat-icon> {{ enlace.texto }}
          </a>
        }
        @if (emprendimiento().fotoIds.length > 0 && fotos().length === 0) {
          <button mat-button type="button" [disabled]="cargandoFotos()" (click)="verFotos()">
            <mat-icon aria-hidden="true">photo_library</mat-icon> Ver fotos ({{
              emprendimiento().fotoIds.length
            }})
          </button>
        }
        <span class="ms-auto flex flex-wrap gap-2"><ng-content /></span>
      </div>
    </article>
  `,
  styles: `
    .tc-emprendimiento {
      display: flex;
      flex-direction: column;
      gap: 0.375rem;
      height: 100%;
      box-sizing: border-box;
      padding: 0.875rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-surface-container-lowest);
    }

    .tc-fotos {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(6rem, 1fr));
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;

      img {
        display: block;
        width: 100%;
        aspect-ratio: 1;
        object-fit: cover;
        border-radius: var(--tc-radio-s);
      }
    }
  `,
})
export class TarjetaEmprendimiento {
  readonly emprendimiento = input.required<Emprendimiento>();
  /** Muestra la pastilla del estado (en «Mis publicaciones» y en la revisión). */
  readonly conEstado = input(false);

  private readonly api = inject(ComercioApi);

  protected readonly estados = NOMBRE_ESTADO_EMPRENDIMIENTO;
  protected readonly claseEstado = CLASE_ESTADO_EMPRENDIMIENTO;
  protected readonly origenes = NOMBRE_ORIGEN;
  protected readonly enlaces = computed(() => enlacesDeContacto(this.emprendimiento().contacto));
  protected readonly fotos = signal<string[]>([]);
  protected readonly cargandoFotos = signal(false);
  protected readonly errorFotos = signal('');

  /** Las fotos se piden solo si se quieren ver: cada una es un enlace temporal firmado. */
  protected async verFotos(): Promise<void> {
    this.cargandoFotos.set(true);
    this.errorFotos.set('');
    try {
      const enlaces = await Promise.all(
        this.emprendimiento().fotoIds.map((f) => this.api.foto(this.emprendimiento().id, f)),
      );
      this.fotos.set(enlaces.map((d) => d.url));
    } catch (error) {
      this.errorFotos.set(mensajeDeError(error));
    } finally {
      this.cargandoFotos.set(false);
    }
  }
}
