import { Component, effect, inject, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { ComercioApi } from '../../core/api/comercio-api';
import type { TiendaCercana } from '../../core/api/tipos';
import { ComercioService } from '../../core/sesion/comercio.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { TarjetaTienda } from './tarjeta-tienda';

/**
 * Tarjeta «Publicidad» del inicio del residente: hasta tres tiendas cercanas en un orden que
 * cambia cada día. Va al final del inicio, se oculta con un clic y, si no hay tiendas o la
 * consulta falla, no ocupa espacio.
 */
@Component({
  selector: 'tc-tarjeta-publicidad',
  imports: [MatButtonModule, RouterLink, TarjetaTienda],
  template: `
    @if (tiendas().length > 0) {
      <section class="tc-publicidad" aria-labelledby="titulo-publicidad">
        <header class="flex flex-wrap items-center gap-x-3">
          <h2 id="titulo-publicidad" class="tc-titulo-seccion m-0 flex-1">Publicidad</h2>
          <a mat-button routerLink="/comercio/tiendas">Ver tiendas cerca</a>
          <button mat-button type="button" [disabled]="ocupado()" (click)="ocultar()">
            Ocultar
          </button>
        </header>
        <p class="tc-secundario mt-0">Tiendas cercanas que pagan por aparecer aquí.</p>
        <ul class="tc-grilla-publicidad">
          @for (t of tiendas(); track t.id) {
            <li>
              <tc-tarjeta-tienda [tienda]="t" [compacta]="true" (contacto)="contactar($event)" />
            </li>
          }
        </ul>
      </section>
    }
  `,
  styles: `
    .tc-publicidad {
      max-width: 64rem;
      padding: 0.75rem 1rem 1rem;
      border: 1px dashed var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
    }

    .tc-grilla-publicidad {
      display: grid;
      gap: 0.75rem;
      margin: 0;
      padding: 0;
      list-style: none;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
    }
  `,
})
export class TarjetaPublicidad {
  private readonly api = inject(ComercioApi);
  private readonly comercio = inject(ComercioService);
  private readonly aviso = inject(MatSnackBar);

  protected readonly tiendas = signal<TiendaCercana[]>([]);
  protected readonly ocupado = signal(false);

  constructor() {
    effect(() => {
      const { tiendas, ocultaTarjeta } = this.comercio.disponibilidad();
      untracked(() => {
        if (tiendas && !ocultaTarjeta) void this.cargar();
        else this.tiendas.set([]);
      });
    });
  }

  private async cargar(): Promise<void> {
    try {
      this.tiendas.set(await this.api.tarjeta());
    } catch {
      this.tiendas.set([]);
    }
  }

  protected contactar(tienda: TiendaCercana): void {
    void this.api.registrarContacto(tienda.id).catch(() => undefined);
  }

  protected async ocultar(): Promise<void> {
    this.ocupado.set(true);
    try {
      await this.api.ocultarTarjeta(true);
      this.tiendas.set([]);
      this.comercio.recargar();
      this.aviso.open('Listo. Puedes volver a mostrarla desde «Tiendas cerca».', 'Cerrar', {
        duration: 5000,
      });
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
