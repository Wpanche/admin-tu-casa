import {
  Component,
  computed,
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
import type { Vitrina } from '../../core/api/tipos';
import { VitrinaApi } from '../../core/api/vitrina-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { fotoDePortada } from '../../shared/foto-portada';
import { VALIDACION } from '../../shared/validacion';
import { entradaGuardada } from './entrada-vitrina';

/** Igual que el máximo de la API (``MAX_FOTOS``). */
const MAX_FOTOS = 12;

/** Fotos de la página pública: se suben sin metadatos (la API los quita) y se ordenan. */
@Component({
  selector: 'tc-fotos-vitrina',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <p class="tc-secundario mb-0 mt-1 max-w-3xl">
      Se muestran en este orden en la galería de la página. La marcada como portada va en grande en
      el encabezado; si no eliges una, va la primera.
    </p>
    @if (vitrina().puedeEditar) {
      @if (vitrina().fotos.length < maxFotos) {
        <form
          [formGroup]="formulario"
          (ngSubmit)="subir()"
          class="flex max-w-3xl flex-wrap items-center gap-3 pt-4"
        >
          <mat-form-field class="flex-1">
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
          <button mat-flat-button type="submit" [disabled]="ocupado() || !archivo()">Subir</button>
        </form>
      } @else {
        <p class="tc-aviso max-w-3xl pt-4">Llegaste al máximo de {{ maxFotos }} fotos.</p>
      }
    }
    <ul class="tc-fotos-vitrina mt-4 max-w-5xl" aria-label="Fotos publicadas">
      @for (f of vitrina().fotos; track f.id; let i = $index, ultimo = $last, primero = $first) {
        <li class="tc-tarjeta" [class.tc-es-portada]="f.id === portada()">
          <div class="relative">
            @if (vistas()[f.id]; as url) {
              <img [src]="url" [alt]="f.descripcion" width="320" height="240" />
            } @else {
              <div class="tc-foto-pendiente" aria-hidden="true"></div>
            }
            @if (f.id === portada()) {
              <span class="tc-insignia-portada">
                <mat-icon aria-hidden="true">star</mat-icon><span>Portada</span>
              </span>
            }
          </div>
          <p class="m-0">{{ f.descripcion }}</p>
          @if (f.id === portada() && !vitrina().fotoPortadaId) {
            <p class="tc-secundario m-0 text-sm">Va de portada por ser la primera.</p>
          }
          @if (vitrina().puedeEditar) {
            @if (f.id === vitrina().fotoPortadaId) {
              <button
                mat-button
                type="button"
                class="justify-self-start"
                [disabled]="ocupado()"
                (click)="elegirPortada(null)"
                [attr.aria-label]="'Quitar de portada: ' + f.descripcion"
              >
                Quitar de portada
              </button>
            } @else {
              <button
                mat-stroked-button
                type="button"
                class="justify-self-start"
                [disabled]="ocupado()"
                (click)="elegirPortada(f.id)"
                [attr.aria-label]="'Usar de portada: ' + f.descripcion"
              >
                <mat-icon aria-hidden="true">star</mat-icon> Usar de portada
              </button>
            }
            <div class="flex flex-wrap gap-1">
              <button
                mat-icon-button
                type="button"
                [disabled]="primero || ocupado()"
                (click)="mover(i, -1)"
                [attr.aria-label]="'Mover antes: ' + f.descripcion"
              >
                <mat-icon>arrow_back</mat-icon>
              </button>
              <button
                mat-icon-button
                type="button"
                [disabled]="ultimo || ocupado()"
                (click)="mover(i, 1)"
                [attr.aria-label]="'Mover después: ' + f.descripcion"
              >
                <mat-icon>arrow_forward</mat-icon>
              </button>
              <button mat-button type="button" [disabled]="ocupado()" (click)="quitar(f.id)">
                Quitar
              </button>
            </div>
          }
        </li>
      } @empty {
        <li class="tc-vacio">Aún no hay fotos.</li>
      }
    </ul>
  `,
  styles: `
    .tc-fotos-vitrina {
      list-style: none;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 14rem), 1fr));
      gap: 1rem;
      > li.tc-tarjeta {
        display: grid;
        align-content: start;
        gap: 0.5rem;
        padding: 0.75rem;
      }
      > li.tc-es-portada {
        border-color: var(--mat-sys-primary);
        box-shadow: inset 0 0 0 1px var(--mat-sys-primary);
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
    .tc-insignia-portada {
      position: absolute;
      inset-block-start: 0.5rem;
      inset-inline-start: 0.5rem;
      display: inline-flex;
      align-items: center;
      gap: 0.25rem;
      padding: 0.125rem 0.5rem 0.125rem 0.375rem;
      border-radius: 999px;
      font: var(--mat-sys-label-medium);
      background: var(--mat-sys-primary);
      color: var(--mat-sys-on-primary);
      mat-icon {
        width: 1rem;
        height: 1rem;
        font-size: 1rem;
      }
    }
  `,
})
export class FotosVitrina {
  readonly vitrina = input.required<Vitrina>();
  readonly cambio = output<Vitrina>();

  private readonly api = inject(VitrinaApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly maxFotos = MAX_FOTOS;
  /** La foto que va de portada en el encabezado (la elegida o la primera). */
  protected readonly portada = computed(() => fotoDePortada(this.vitrina()));
  protected readonly archivo = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  /** URL local (blob) de cada foto ya descargada, por id. */
  protected readonly vistas = signal<Record<string, string>>({});
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    descripcion: ['', [Validators.required, Validators.maxLength(150)]],
  });

  constructor() {
    effect(() => {
      const ids = this.vitrina().fotos.map((f) => f.id);
      untracked(() => void this.descargar(ids));
    });
    inject(DestroyRef).onDestroy(() => {
      for (const url of Object.values(this.vistas())) URL.revokeObjectURL(url);
    });
  }

  private async descargar(ids: string[]): Promise<void> {
    const actuales = this.vistas();
    const siguen: Record<string, string> = {};
    for (const [id, url] of Object.entries(actuales)) {
      if (ids.includes(id)) siguen[id] = url;
      else URL.revokeObjectURL(url);
    }
    this.vistas.set(siguen);
    for (const id of ids.filter((i) => !siguen[i])) {
      try {
        const url = URL.createObjectURL(await this.api.foto(id));
        this.vistas.update((v) => ({ ...v, [id]: url }));
      } catch {
        // Sin vista previa: se muestra el recuadro vacío.
      }
    }
  }

  protected elegir(archivos: FileList | null): void {
    this.archivo.set(archivos?.item(0) ?? null);
  }

  private async ejecutar(accion: () => Promise<Vitrina>): Promise<boolean> {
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
    if (await this.ejecutar(() => this.api.agregarFoto(descripcion, archivo))) {
      this.formulario.reset();
      this.archivo.set(null);
    }
  }

  protected mover(indice: number, paso: -1 | 1): void {
    const ids = this.vitrina().fotos.map((f) => f.id);
    [ids[indice], ids[indice + paso]] = [ids[indice + paso], ids[indice]];
    void this.ejecutar(() => this.api.ordenarFotos(ids));
  }

  /**
   * Elige la foto de portada (o vuelve a la primera con `null`). Guarda la ficha tal como está
   * guardada: lo que se esté escribiendo en la pestaña Ficha no se envía.
   */
  protected elegirPortada(id: string | null): void {
    const v = this.vitrina();
    void this.ejecutar(() => this.api.guardar(entradaGuardada(v, { fotoPortadaId: id })));
  }

  protected quitar(id: string): void {
    void this.ejecutar(() => this.api.quitarFoto(id));
  }
}
