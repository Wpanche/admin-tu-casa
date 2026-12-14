import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { Vitrina } from '../../core/api/tipos';
import { VitrinaApi } from '../../core/api/vitrina-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';

/**
 * Imagen de portada de la página pública: va de fondo en el encabezado, con una capa oscura para
 * que el nombre del conjunto se lea encima. La vista previa la muestra igual.
 */
@Component({
  selector: 'tc-portada-vitrina',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatButtonModule, MatIconModule],
  template: `
    <section class="max-w-3xl pt-4" aria-labelledby="titulo-portada">
      <h2 id="titulo-portada" class="tc-titulo-seccion m-0">Imagen de portada</h2>
      <p class="tc-secundario mb-3 mt-1">
        Va de fondo en la parte de arriba de la página, detrás del nombre del conjunto. Usa una foto
        horizontal (por ejemplo, 1600 × 600 px), en JPG o PNG.
      </p>
      <div
        class="tc-portada-previa"
        [class.tc-con-imagen]="!!vista()"
        [style.background-image]="vista() ? 'url(' + vista() + ')' : null"
      >
        <span class="tc-portada-nombre">{{ vitrina().nombreConjunto }}</span>
        @if (!vitrina().bannerVersion) {
          <span class="tc-portada-vacia">Sin imagen de portada</span>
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
              aria-label="Elegir imagen de portada"
            />
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="selector.click()">
              <mat-icon aria-hidden="true">add_photo_alternate</mat-icon>
              {{ vitrina().bannerVersion ? 'Cambiar portada' : 'Subir portada' }}
            </button>
            @if (vitrina().bannerVersion) {
              <button mat-button type="button" [disabled]="ocupado()" (click)="quitar()">
                Quitar portada
              </button>
            }
          </div>
        } @else {
          <p class="tc-aviso mt-3">Guarda primero la ficha de la página para subir la portada.</p>
        }
      }
    </section>
  `,
  styles: `
    .tc-portada-previa {
      position: relative;
      display: grid;
      align-content: end;
      aspect-ratio: 16 / 5;
      min-height: 7rem;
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
      }
    }
    .tc-portada-nombre {
      position: relative;
      font: var(--mat-sys-headline-small);
      overflow-wrap: anywhere;
    }
    .tc-portada-vacia {
      position: absolute;
      inset-block-start: 0.75rem;
      inset-inline-end: 1rem;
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
  /** URL local (blob) de la portada actual. */
  protected readonly vista = signal<string | null>(null);

  constructor() {
    effect(() => {
      const version = this.vitrina().bannerVersion;
      untracked(() => void this.descargar(version));
    });
    inject(DestroyRef).onDestroy(() => this.soltar());
  }

  private soltar(): void {
    const url = this.vista();
    if (url) URL.revokeObjectURL(url);
    this.vista.set(null);
  }

  private async descargar(version: string | null): Promise<void> {
    this.soltar();
    if (!version) return;
    try {
      this.vista.set(URL.createObjectURL(await this.api.banner()));
    } catch {
      // Sin vista previa: se ve el recuadro de color.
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
