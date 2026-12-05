import { Component, effect, inject, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ComercioApi } from '../../core/api/comercio-api';
import type { CategoriaComercio, TiendaCercana } from '../../core/api/tipos';
import { ComercioService } from '../../core/sesion/comercio.service';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { Vacio } from '../../shared/vacio';
import { TarjetaTienda } from './tarjeta-tienda';

/**
 * Tiendas cercanas al conjunto que pagan por aparecer, de la más cercana a la más lejana. Es
 * una pantalla a la que se entra por decisión propia: no hay avisos ni ventanas emergentes.
 */
@Component({
  selector: 'tc-tiendas-cerca',
  imports: [
    MatFormFieldModule,
    MatProgressBarModule,
    MatSelectModule,
    MatSlideToggleModule,
    TarjetaTienda,
    Vacio,
  ],
  template: `
    <h1 class="tc-titulo-pagina">Tiendas cerca</h1>
    <p class="tc-secundario max-w-3xl">
      Negocios verificados por tuCasa que pagan por aparecer en los conjuntos que están dentro de su
      radio. Se ordenan por cercanía; el pago no cambia el orden. Si una tienda no cumple,
      repórtala.
    </p>
    <div class="tc-filtros mb-4">
      <mat-form-field class="min-w-56">
        <mat-label>Categoría</mat-label>
        <mat-select [value]="categoria()" (valueChange)="filtrar($event)">
          <mat-option [value]="null">Todas</mat-option>
          @for (c of categorias(); track c.id) {
            <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
      <mat-slide-toggle
        [checked]="!comercio.disponibilidad().ocultaTarjeta"
        [disabled]="ocupado()"
        (change)="mostrarTarjeta($event.checked)"
        >Mostrar «Publicidad» en mi inicio</mat-slide-toggle
      >
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && !error() && tiendas().length === 0) {
      <tc-vacio icono="storefront">
        @if (categoria()) {
          No hay tiendas de esta categoría cerca del conjunto.
        } @else {
          Todavía no hay tiendas cerca del conjunto.
        }
      </tc-vacio>
    }
    <ul class="tc-grilla-tiendas">
      @for (t of tiendas(); track t.id) {
        <li>
          <tc-tarjeta-tienda
            [tienda]="t"
            (contacto)="contactar($event)"
            (reportar)="reportar($event)"
          />
        </li>
      }
    </ul>
  `,
  styles: `
    .tc-grilla-tiendas {
      display: grid;
      gap: 0.75rem;
      max-width: 64rem;
      margin: 0;
      padding: 0;
      list-style: none;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr));
    }
  `,
})
export class TiendasCerca {
  private readonly api = inject(ComercioApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  protected readonly comercio = inject(ComercioService);

  protected readonly categorias = signal<CategoriaComercio[]>([]);
  protected readonly categoria = signal<string | null>(null);
  protected readonly tiendas = signal<TiendaCercana[]>([]);
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [categorias, tiendas] = await Promise.all([
        this.api.categorias(),
        this.api.tiendas(this.categoria()),
      ]);
      this.categorias.set(categorias);
      this.tiendas.set(tiendas);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected filtrar(categoria: string | null): void {
    this.categoria.set(categoria);
    void this.cargar();
  }

  /** Suma el clic a la pauta; el enlace se abre igual aunque el conteo falle. */
  protected contactar(tienda: TiendaCercana): void {
    void this.api.registrarContacto(tienda.id).catch(() => undefined);
  }

  protected async reportar(tienda: TiendaCercana): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Reportar ${tienda.nombreComercial}`,
      etiqueta: 'Qué pasó',
      descripcion:
        'El reporte llega a tuCasa, que revisa la tienda. Con varios reportes deja de mostrarse en el conjunto mientras se revisa.',
      accion: 'Reportar',
    });
    if (motivo === null) return;
    try {
      await this.api.reportar('TIENDA', tienda.id, motivo);
      this.aviso.open('Reporte enviado. Gracias por avisar.', 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async mostrarTarjeta(mostrar: boolean): Promise<void> {
    this.ocupado.set(true);
    try {
      await this.api.ocultarTarjeta(!mostrar);
      this.comercio.recargar();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
