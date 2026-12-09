import { DatePipe } from '@angular/common';
import { Component, effect, inject, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AnunciosApi } from '../../core/api/anuncios-api';
import type { Anuncio, MisAnuncios as Mios } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  claseEstado,
  caracteristicas,
  nombreEstado,
  NOMBRE_TIPO_ANUNCIO,
  precio,
  vencido,
} from './etiquetas-anuncios';
import { FormularioAnuncio } from './formulario-anuncio';
import { FotosAnuncio } from './fotos-anuncio';

/**
 * El propietario anuncia su unidad en arriendo o en venta. La administración revisa cada
 * anuncio antes de que salga en la página pública del conjunto, y cualquier cambio vuelve a
 * pasar por esa revisión.
 */
@Component({
  selector: 'tc-mis-anuncios',
  imports: [
    DatePipe,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    FormularioAnuncio,
    FotosAnuncio,
  ],
  template: `
    <h1 class="text-2xl">Arrendar o vender</h1>
    <p class="tc-secundario max-w-3xl">
      Anuncia tu unidad en la página pública del conjunto. La administración lo revisa antes de
      publicarlo; queda visible 90 días y puedes renovarlo. El número de la unidad no se publica:
      solo el contacto que escribas.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (datos(); as d) {
      @if (d.unidades.length === 0) {
        <p class="tc-vacio max-w-3xl">
          Solo el propietario de una unidad puede anunciarla. Si eres propietario y no ves tu
          unidad, pídele a la administración que actualice el censo.
        </p>
      } @else if (editando() === 'nuevo') {
        <section class="tc-anuncio max-w-3xl" aria-label="Nuevo anuncio">
          <h2 class="m-0 text-lg">Nuevo anuncio</h2>
          <tc-formulario-anuncio
            [unidades]="d.unidades"
            (guardado)="creado($event)"
            (cancelar)="editando.set(null)"
          />
        </section>
      } @else {
        <div class="flex flex-wrap items-center gap-3">
          <button mat-flat-button type="button" (click)="editando.set('nuevo')">
            <mat-icon aria-hidden="true">add_home</mat-icon>
            Nuevo anuncio
          </button>
        </div>
      }
      <ul class="m-0 mt-4 flex max-w-3xl list-none flex-col gap-3 p-0">
        @for (a of d.anuncios; track a.id) {
          <li class="tc-anuncio">
            <div class="flex flex-wrap items-baseline gap-x-3">
              <h2 class="m-0 min-w-0 flex-1 text-base font-medium">
                {{ tipo[a.tipo] }} · {{ a.titulo }}
              </h2>
              <span class="tc-pastilla" [class]="claseEstado(a)">
                {{ nombreEstado(a) }}
              </span>
            </div>
            <p class="tc-secundario m-0 text-sm">
              {{ a.unidadEtiqueta }} · {{ precio(a) }} · {{ caracteristicas(a) }}
            </p>
            @if (a.estado === 'APROBADO' && a.venceEn) {
              <p class="m-0 text-sm">
                {{ vencido(a) ? 'Venció el' : 'Publicado hasta el' }}
                {{ a.venceEn | date: 'dd/MM/yyyy' }}.
              </p>
            }
            @if (a.motivoRechazo) {
              <p class="m-0 text-sm">Lo que pide la administración: {{ a.motivoRechazo }}</p>
            }
            @if (a.motivoRetiro) {
              <p class="m-0 text-sm">Motivo del retiro: {{ a.motivoRetiro }}</p>
            }
            @if (editando() === a.id) {
              <tc-formulario-anuncio
                [anuncio]="a"
                (guardado)="actualizado($event, true)"
                (cancelar)="editando.set(null)"
              />
            } @else {
              <tc-fotos-anuncio
                [anuncio]="a"
                [editable]="a.estado !== 'RETIRADO'"
                (cambio)="actualizado($event)"
              />
              @if (a.estado !== 'RETIRADO') {
                <div class="flex flex-wrap items-center gap-2">
                  <button mat-stroked-button type="button" (click)="editando.set(a.id)">
                    Editar
                  </button>
                  @if (a.estado === 'APROBADO') {
                    <button
                      mat-stroked-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="renovar(a)"
                    >
                      Renovar 90 días
                    </button>
                  }
                  <span class="flex-1"></span>
                  <button mat-button type="button" [disabled]="ocupado()" (click)="retirar(a)">
                    Retirar
                  </button>
                </div>
              }
            }
          </li>
        } @empty {
          @if (d.unidades.length > 0) {
            <li class="tc-vacio">Aún no has publicado anuncios.</li>
          }
        }
      </ul>
    }
  `,
  styles: `
    .tc-anuncio {
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
      padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-md, 12px);
      background: var(--mat-sys-surface-container-lowest);
    }
  `,
})
export class MisAnuncios {
  private readonly api = inject(AnunciosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipo = NOMBRE_TIPO_ANUNCIO;
  protected readonly nombreEstado = nombreEstado;
  protected readonly claseEstado = claseEstado;
  protected readonly vencido = vencido;
  protected readonly caracteristicas = caracteristicas;
  protected readonly precio = precio;
  protected readonly datos = signal<Mios | null>(null);
  /** Id del anuncio que se edita, ``'nuevo'`` al crear uno, o ``null``. */
  protected readonly editando = signal<string | null>(null);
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
      this.datos.set(await this.api.mios());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected creado(a: Anuncio): void {
    this.datos.update((d) => d && { ...d, anuncios: [a, ...d.anuncios] });
    this.editando.set(null);
    this.avisos.open('Anuncio enviado a revisión.', 'Cerrar', { duration: 5000 });
  }

  protected actualizado(a: Anuncio, guardado = false): void {
    const antes = this.datos()?.anuncios.find((x) => x.id === a.id);
    this.datos.update(
      (d) => d && { ...d, anuncios: d.anuncios.map((x) => (x.id === a.id ? a : x)) },
    );
    this.editando.set(null);
    if (guardado || (antes && antes.estado !== a.estado && a.estado === 'PENDIENTE')) {
      this.avisos.open('Cambios enviados a revisión.', 'Cerrar', { duration: 5000 });
    }
  }

  private async ejecutar(accion: () => Promise<Anuncio>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      this.actualizado(await accion());
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected renovar(a: Anuncio): Promise<void> {
    return this.ejecutar(() => this.api.renovar(a.id), 'Anuncio renovado por 90 días.');
  }

  protected async retirar(a: Anuncio): Promise<void> {
    const ok = await confirmar(this.dialogo, {
      titulo: 'Retirar anuncio',
      mensaje: `«${a.titulo}» deja de verse en la página pública. Para volver a anunciar la unidad, crea un anuncio nuevo.`,
      accion: 'Retirar',
    });
    if (!ok) return;
    await this.ejecutar(() => this.api.retirar(a.id, null), 'Anuncio retirado.');
  }
}
