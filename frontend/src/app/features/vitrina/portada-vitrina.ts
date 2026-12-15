import {
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
  type WritableSignal,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { Vitrina } from '../../core/api/tipos';
import { VitrinaApi } from '../../core/api/vitrina-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { fotoDePortada } from '../../shared/foto-portada';

/**
 * Encabezado de la página pública. Tiene dos imágenes que se confunden con facilidad, así que se
 * explican juntas y la vista previa las muestra como las verá el público:
 * - la imagen de fondo (`bannerVersion`), que va detrás del nombre con un velo oscuro;
 * - la foto de portada (`fotoPortadaId`), una foto de la galería en grande junto al nombre, que
 *   abre la galería. Se elige en la lista de fotos; sin elegir, va la primera.
 */
@Component({
  selector: 'tc-portada-vitrina',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatButtonModule, MatIconModule],
  template: `
    <section class="max-w-3xl pt-4" aria-labelledby="titulo-portada">
      <h2 id="titulo-portada" class="tc-titulo-seccion m-0">Encabezado de la página</h2>
      <p class="tc-secundario mb-1 mt-1">El encabezado lleva dos imágenes:</p>
      <ul class="tc-secundario mb-3 mt-0 list-disc ps-5">
        <li>
          <strong>Imagen de fondo:</strong> ocupa todo el ancho, detrás del nombre del conjunto, y
          se oscurece para que el texto se lea. Sin ella se ve un fondo del color de la página.
        </li>
        <li>
          <strong>Foto de portada:</strong> una foto de la galería, en grande junto al nombre; al
          tocarla se abre la galería. Elígela abajo, en Fotos; si no eliges, va la primera.
        </li>
      </ul>
      <div
        class="tc-portada-previa"
        [class.tc-con-imagen]="!!vista()"
        [style.background-image]="vista() ? 'url(' + vista() + ')' : null"
        role="img"
        [attr.aria-label]="descripcionPrevia()"
      >
        <span class="tc-portada-texto">
          <span class="tc-portada-nombre">{{ vitrina().nombreConjunto }}</span>
          @if (vitrina().lema; as lema) {
            <span class="tc-portada-lema">{{ lema }}</span>
          }
        </span>
        @if (fotoPortadaId()) {
          <span class="tc-portada-foto">
            @if (vistaFoto(); as url) {
              <img [src]="url" alt="" />
            }
            <span class="tc-portada-etiqueta">Foto de portada</span>
          </span>
        }
        @if (!vitrina().bannerVersion) {
          <span class="tc-portada-vacia">Sin imagen de fondo</span>
        }
      </div>
      @if (vitrina().puedeEditar) {
        @if (vitrina().guardada) {
          <div class="mt-3 flex flex-wrap gap-2">
            <input
              #selector
              type="file"
              accept="image/jpeg,image/png"
              class="sr-only"
              (change)="subir(selector.files); selector.value = ''"
              aria-label="Elegir imagen de fondo"
            />
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="selector.click()">
              <mat-icon aria-hidden="true">add_photo_alternate</mat-icon>
              {{ vitrina().bannerVersion ? 'Cambiar imagen de fondo' : 'Subir imagen de fondo' }}
            </button>
            @if (vitrina().bannerVersion) {
              <button mat-button type="button" [disabled]="ocupado()" (click)="quitar()">
                Quitar imagen de fondo
              </button>
            }
          </div>
          <p class="tc-secundario mb-0 mt-2 text-sm">
            Usa una foto horizontal (por ejemplo, 1600 × 600 px), en JPG o PNG.
          </p>
        } @else {
          <p class="tc-aviso mt-3">
            Guarda primero la ficha de la página para subir la imagen de fondo.
          </p>
        }
      }
    </section>
  `,
  styles: `
    .tc-portada-previa {
      position: relative;
      display: flex;
      align-items: end;
      justify-content: space-between;
      gap: 1rem;
      aspect-ratio: 16 / 5;
      min-height: 8rem;
      padding: 1rem 1.25rem;
      overflow: hidden;
      border-radius: var(--mat-sys-corner-medium);
      background-color: var(--mat-sys-surface-container);
      background-size: cover;
      background-position: center;
      &.tc-con-imagen {
        color: #fff;
        &::before {
          content: '';
          position: absolute;
          inset: 0;
          background: linear-gradient(to top, #000a, #0003 60%, #0000);
        }
        .tc-portada-lema {
          color: #f2f2f2;
        }
      }
    }
    .tc-portada-texto {
      position: relative;
      display: grid;
      gap: 0.125rem;
      min-width: 0;
    }
    .tc-portada-nombre {
      font: var(--mat-sys-headline-small);
      overflow-wrap: anywhere;
    }
    .tc-portada-lema {
      font: var(--mat-sys-body-medium);
      color: var(--mat-sys-on-surface-variant);
      overflow-wrap: anywhere;
    }
    .tc-portada-foto {
      position: relative;
      flex: none;
      align-self: center;
      width: clamp(5.5rem, 28%, 11rem);
      aspect-ratio: 4 / 3;
      overflow: hidden;
      border: 2px solid #fff;
      border-radius: var(--mat-sys-corner-small);
      background: var(--mat-sys-surface-container-high);
      box-shadow: 0 6px 16px #0004;
      img {
        display: block;
        width: 100%;
        height: 100%;
        object-fit: cover;
      }
    }
    .tc-portada-etiqueta {
      position: absolute;
      inset-inline: 0;
      inset-block-end: 0;
      padding: 0.125rem 0.375rem;
      font: var(--mat-sys-label-small);
      color: #fff;
      background: #000b;
      text-align: center;
    }
    .tc-portada-vacia {
      position: absolute;
      inset-block-start: 0.75rem;
      inset-inline-start: 1.25rem;
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
  `,
})
export class PortadaVitrina {
  readonly vitrina = input.required<Vitrina>();
  readonly cambio = output<Vitrina>();

  private readonly api = inject(VitrinaApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly ocupado = signal(false);
  /** URL local (blob) de la imagen de fondo actual. */
  protected readonly vista = signal<string | null>(null);
  /** Foto de la galería que va de portada (la elegida o la primera). */
  protected readonly fotoPortadaId = computed(() => fotoDePortada(this.vitrina()));
  /** URL local (blob) de la foto de portada. */
  protected readonly vistaFoto = signal<string | null>(null);
  protected readonly descripcionPrevia = computed(() => {
    const v = this.vitrina();
    const fondo = v.bannerVersion ? 'con imagen de fondo' : 'sin imagen de fondo';
    const foto = this.fotoPortadaId()
      ? `y la foto de portada «${v.fotos.find((f) => f.id === this.fotoPortadaId())?.descripcion ?? ''}»`
      : 'y sin foto de portada';
    return `Vista previa del encabezado, ${fondo} ${foto}`;
  });

  constructor() {
    effect(() => {
      const version = this.vitrina().bannerVersion;
      untracked(() => void this.descargar(version));
    });
    effect(() => {
      const foto = this.fotoPortadaId();
      untracked(() => void this.descargarFoto(foto));
    });
    inject(DestroyRef).onDestroy(() => {
      this.soltar(this.vista);
      this.soltar(this.vistaFoto);
    });
  }

  private soltar(senal: WritableSignal<string | null>): void {
    const url = senal();
    if (url) URL.revokeObjectURL(url);
    senal.set(null);
  }

  private async descargar(version: string | null): Promise<void> {
    this.soltar(this.vista);
    if (!version) return;
    try {
      this.vista.set(URL.createObjectURL(await this.api.banner()));
    } catch {
      // Sin vista previa: se ve el recuadro de color.
    }
  }

  private async descargarFoto(id: string | null): Promise<void> {
    this.soltar(this.vistaFoto);
    if (!id) return;
    try {
      const imagen = await this.api.foto(id);
      // Si mientras tanto eligieron otra, gana la más reciente.
      if (this.fotoPortadaId() === id) this.vistaFoto.set(URL.createObjectURL(imagen));
    } catch {
      // Sin vista previa: se ve el recuadro vacío.
    }
  }

  private async ejecutar(accion: () => Promise<Vitrina>): Promise<void> {
    this.ocupado.set(true);
    try {
      this.cambio.emit(await accion());
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected subir(archivos: FileList | null): void {
    const imagen = archivos?.item(0);
    if (imagen) void this.ejecutar(() => this.api.ponerBanner(imagen));
  }

  protected quitar(): void {
    void this.ejecutar(() => this.api.quitarBanner());
  }
}
