import {
  Component,
  DestroyRef,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AnunciosApi } from '../../core/api/anuncios-api';
import type { Anuncio } from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { MAX_FOTOS_ANUNCIO } from './etiquetas-anuncios';

/**
 * Fotos de un anuncio. El propietario las sube (la API quita los metadatos) y las quita; quien
 * revisa solo las ve.
 */
@Component({
  selector: 'tc-fotos-anuncio',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <ul class="tc-fotos-anuncio" [attr.aria-label]="'Fotos de ' + anuncio().titulo">
      @for (f of anuncio().fotos; track f.id) {
        <li>
          @if (vistas()[f.id]; as url) {
            <img [src]="url" [alt]="f.descripcion" width="240" height="180" />
          } @else {
            <div class="tc-foto-pendiente" aria-hidden="true"></div>
          }
          <span class="text-sm">{{ f.descripcion }}</span>
          @if (editable()) {
            <button
              mat-button
              type="button"
              [disabled]="ocupado()"
              (click)="quitar(f.id)"
              [attr.aria-label]="'Quitar foto: ' + f.descripcion"
            >
              Quitar
            </button>
          }
        </li>
      } @empty {
        <li class="tc-vacio">Sin fotos.</li>
      }
    </ul>
    @if (editable()) {
      @if (anuncio().fotos.length < maxFotos) {
        <form
          [formGroup]="formulario"
          (ngSubmit)="subir()"
          class="flex flex-wrap items-center gap-3"
        >
          <mat-form-field class="min-w-0 flex-1" subscriptSizing="dynamic">
            <mat-label>Descripción de la foto</mat-label>
            <input matInput formControlName="descripcion" maxlength="150" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <input
            #selector
            type="file"
            accept="image/jpeg,image/png"
            class="sr-only"
            (change)="elegir(selector.files)"
            aria-label="Elegir foto"
          />
          <button mat-stroked-button type="button" (click)="selector.click()">
            <mat-icon aria-hidden="true">image</mat-icon>
            {{ archivo()?.name ?? 'Elegir foto' }}
          </button>
          <button mat-flat-button type="submit" [disabled]="ocupado() || !archivo()">
            Subir foto
          </button>
        </form>
      } @else {
        <p class="tc-secundario m-0 text-sm">Llegaste al máximo de {{ maxFotos }} fotos.</p>
      }
    }
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
    }
    .tc-fotos-anuncio {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 10rem), 1fr));
      gap: 0.75rem;
      > li:not(.tc-vacio) {
        display: grid;
        align-content: start;
        gap: 0.25rem;
      }
      img,
      .tc-foto-pendiente {
        display: block;
        width: 100%;
        height: auto;
        aspect-ratio: 4 / 3;
        object-fit: cover;
        border-radius: var(--mat-sys-corner-small);
        background: var(--mat-sys-surface-container);
      }
    }
  `,
})
export class FotosAnuncio {
  readonly anuncio = input.required<Anuncio>();
  readonly editable = input(false);
  readonly cambio = output<Anuncio>();

  private readonly api = inject(AnunciosApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly maxFotos = MAX_FOTOS_ANUNCIO;
  protected readonly archivo = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  /** URL local (blob) de cada foto ya descargada, por id. */
  protected readonly vistas = signal<Record<string, string>>({});
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    descripcion: ['', [Validators.required, Validators.maxLength(150)]],
  });

  constructor() {
    effect(() => {
      const a = this.anuncio();
      const ids = a.fotos.map((f) => f.id);
      untracked(() => void this.descargar(a.id, ids));
    });
    inject(DestroyRef).onDestroy(() => {
      for (const url of Object.values(this.vistas())) URL.revokeObjectURL(url);
    });
  }

  private async descargar(anuncioId: string, ids: string[]): Promise<void> {
    const siguen: Record<string, string> = {};
    for (const [id, url] of Object.entries(this.vistas())) {
      if (ids.includes(id)) siguen[id] = url;
      else URL.revokeObjectURL(url);
    }
    this.vistas.set(siguen);
    for (const id of ids.filter((i) => !siguen[i])) {
      try {
        const url = URL.createObjectURL(await this.api.foto(anuncioId, id));
        this.vistas.update((v) => ({ ...v, [id]: url }));
      } catch {
        // Sin vista previa: se muestra el recuadro vacío.
      }
    }
  }

  protected elegir(archivos: FileList | null): void {
    this.archivo.set(archivos?.item(0) ?? null);
  }

  private async ejecutar(accion: () => Promise<Anuncio>): Promise<boolean> {
    this.ocupado.set(true);
    try {
      this.cambio.emit(await accion());
      return true;
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async subir(): Promise<void> {
    const archivo = this.archivo();
    if (this.formulario.invalid || !archivo) return;
    const descripcion = this.formulario.getRawValue().descripcion.trim();
    const id = this.anuncio().id;
    if (await this.ejecutar(() => this.api.agregarFoto(id, descripcion, archivo))) {
      this.formulario.reset();
      this.archivo.set(null);
    }
  }

  protected quitar(fotoId: string): void {
    const id = this.anuncio().id;
    void this.ejecutar(() => this.api.quitarFoto(id, fotoId));
  }
}
