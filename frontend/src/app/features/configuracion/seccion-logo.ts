import { Component, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { LogoConjuntoService } from '../../core/conjunto/logo-conjunto.service';
import { mensajeDeError } from '../../shared/errores';

/** Igual que el servidor: JPG o PNG de hasta 2 MB. */
const TIPOS = ['image/png', 'image/jpeg'];
const MAX_BYTES = 2_000_000;

/**
 * Logo del conjunto: encabeza los PDF (cuentas de cobro, recibos, paz y salvos, certificados),
 * la página pública y la barra del portal. Lo cambia la administración, sin pasar por el
 * consejo: es imagen, no un dato legal del conjunto.
 */
@Component({
  selector: 'tc-seccion-logo',
  imports: [MatButtonModule, MatIconModule],
  template: `
    <fieldset class="tc-logo">
      <legend>Logo</legend>
      <div class="tc-logo-fila">
        <div class="tc-logo-marco">
          @if (logo.url(); as url) {
            <img [src]="url" alt="Logo actual del conjunto" />
          } @else {
            <mat-icon aria-hidden="true">image</mat-icon>
            <span class="sr-only">Sin logo</span>
          }
        </div>
        <div class="flex min-w-0 flex-1 flex-col gap-2">
          <p class="tc-secundario m-0">
            Aparece en las cuentas de cobro, recibos, paz y salvos y certificados, en la página
            pública y en la barra superior del portal. JPG o PNG de hasta 2 MB; mejor con fondo
            transparente.
          </p>
          @if (!soloLectura()) {
            <div class="flex flex-wrap gap-2">
              <input
                #selector
                type="file"
                class="sr-only"
                accept="image/png,image/jpeg"
                tabindex="-1"
                aria-hidden="true"
                (change)="subir(selector)"
              />
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="selector.click()"
              >
                <mat-icon>upload</mat-icon>
                {{ logo.url() ? 'Cambiar logo' : 'Subir logo' }}
              </button>
              @if (logo.url()) {
                <button mat-button type="button" [disabled]="ocupado()" (click)="quitar()">
                  Quitar logo
                </button>
              }
            </div>
          }
          @if (error()) {
            <p class="tc-error m-0" role="alert">{{ error() }}</p>
          }
        </div>
      </div>
    </fieldset>
  `,
  styles: `
    .tc-logo {
      margin: 0;
      padding: 0;
      border: 0;
    }
    .tc-logo legend {
      margin-bottom: 0.5rem;
      padding: 0;
      font: var(--mat-sys-title-small);
    }
    .tc-logo-fila {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 1rem;
    }
    .tc-logo-marco {
      display: grid;
      /* La celda mide lo que el marco: la imagen no puede agrandarla. */
      grid-template: minmax(0, 1fr) / minmax(0, 1fr);
      place-items: center;
      box-sizing: border-box;
      flex: none;
      overflow: hidden;
      width: 8rem;
      height: 5rem;
      padding: 0.5rem;
      border: 1px dashed var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-logo-marco img {
      width: 100%;
      height: 100%;
      object-fit: contain;
    }
  `,
})
export class SeccionLogo {
  readonly soloLectura = input(false);
  protected readonly logo = inject(LogoConjuntoService);
  private readonly api = inject(ConjuntoApi);
  private readonly aviso = inject(MatSnackBar);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected async subir(selector: HTMLInputElement): Promise<void> {
    const archivo = selector.files?.[0];
    selector.value = '';
    if (!archivo) return;
    if (!TIPOS.includes(archivo.type)) {
      this.error.set('El logo debe ser una imagen JPG o PNG.');
      return;
    }
    if (archivo.size > MAX_BYTES) {
      this.error.set('El logo debe pesar máximo 2 MB.');
      return;
    }
    await this.accion(async () => {
      await this.api.cambiarLogo(archivo);
      this.aviso.open('Logo actualizado.', 'Cerrar', { duration: 4000 });
    });
  }

  protected quitar(): Promise<void> {
    return this.accion(async () => {
      await this.api.quitarLogo();
      this.aviso.open('Logo quitado.', 'Cerrar', { duration: 4000 });
    });
  }

  private async accion(paso: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await paso();
      await this.logo.recargar();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
