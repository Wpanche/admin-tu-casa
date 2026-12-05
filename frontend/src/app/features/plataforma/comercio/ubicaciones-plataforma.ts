import { Component, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaComercioApi } from '../../../core/api/comercio-api';
import type { UbicacionConjunto } from '../../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../../shared/errores';
import { Vacio } from '../../../shared/vacio';

const COORDENADA = /^-?\d{1,3}(\.\d{1,6})?$/;

/** Una coordenada válida dentro de ±límite, con hasta seis decimales. */
export function coordenadaValida(valor: string, limite: number): boolean {
  const texto = valor.trim();
  return COORDENADA.test(texto) && Math.abs(Number(texto)) <= limite;
}

/**
 * Ubicación de cada conjunto. Sin ella el conjunto no ve tiendas cercanas: la distancia a cada
 * tienda se mide desde este punto.
 */
@Component({
  selector: 'tc-ubicaciones-plataforma',
  imports: [MatButtonModule, MatFormFieldModule, MatInputModule, Vacio],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      <p class="tc-secundario m-0 max-w-3xl">
        Escribe la latitud y longitud de la portería principal. Los conjuntos sin ubicación no ven
        tiendas cercanas.
      </p>
      @if (ubicaciones().length === 0) {
        <tc-vacio icono="location_city">No hay conjuntos.</tc-vacio>
      } @else {
        <ul class="m-0 flex max-w-4xl list-none flex-col gap-2 p-0">
          @for (u of ubicaciones(); track u.conjuntoId) {
            <li class="tc-tarjeta flex flex-wrap items-center gap-x-3">
              <span class="min-w-48 flex-1">
                <span class="block font-medium">{{ u.conjuntoNombre }}</span>
                <span class="tc-secundario">{{ u.ciudad }}</span>
              </span>
              <mat-form-field subscriptSizing="dynamic" class="w-36">
                <mat-label>Latitud</mat-label>
                <input matInput inputmode="decimal" #lat [value]="u.latitud ?? ''" />
              </mat-form-field>
              <mat-form-field subscriptSizing="dynamic" class="w-36">
                <mat-label>Longitud</mat-label>
                <input matInput inputmode="decimal" #lon [value]="u.longitud ?? ''" />
              </mat-form-field>
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="guardar(u, lat.value, lon.value)"
              >
                Guardar
              </button>
            </li>
          }
        </ul>
      }
    </div>
  `,
})
export class UbicacionesPlataforma {
  readonly ubicaciones = input.required<UbicacionConjunto[]>();
  readonly cambio = output<void>();

  private readonly api = inject(PlataformaComercioApi);
  private readonly aviso = inject(MatSnackBar);

  protected readonly ocupado = signal(false);

  protected async guardar(u: UbicacionConjunto, latitud: string, longitud: string): Promise<void> {
    if (!coordenadaValida(latitud, 90) || !coordenadaValida(longitud, 180)) {
      this.aviso.open(
        'Revisa la ubicación: latitud entre -90 y 90, longitud entre -180 y 180, con punto decimal.',
        'Cerrar',
        AVISO_ERROR,
      );
      return;
    }
    this.ocupado.set(true);
    try {
      await this.api.ubicar(u.conjuntoId, { latitud: latitud.trim(), longitud: longitud.trim() });
      this.aviso.open(`Ubicación de ${u.conjuntoNombre} guardada.`, 'Cerrar', { duration: 5000 });
      this.cambio.emit();
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
