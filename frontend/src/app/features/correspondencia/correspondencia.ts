import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Correspondencia as Registro, EstadoCorrespondencia } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  ICONO_CORRESPONDENCIA,
  NOMBRE_ESTADO_CORRESPONDENCIA,
  NOMBRE_TIPO_CORRESPONDENCIA,
} from '../../shared/etiquetas';

/**
 * Correspondencia: portería ve el inventario pendiente y registra entregas; la administración lo
 * consulta; el residente ve lo de su unidad.
 */
@Component({
  selector: 'tc-correspondencia',
  imports: [
    DatePipe,
    MatButtonModule,
    MatButtonToggleModule,
    MatIconModule,
    MatProgressBarModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Correspondencia</h1>
    @if (esGuarda()) {
      <p class="m-0 mb-3 text-sm">Para recibir un paquete, busca la unidad en la pantalla de portería.</p>
    } @else if (!esPersonal()) {
      <p class="m-0 mb-3 text-sm">
        Te avisamos cuando llega algo para tu unidad, cuando portería lo entrega (con el nombre de
        quien lo recibió) y si sigue en portería varios días.
      </p>
    }
    <div class="flex flex-wrap items-center gap-3">
      <mat-button-toggle-group [value]="estado()" (change)="estado.set($event.value)" aria-label="Estado">
        <mat-button-toggle value="EN_PORTERIA">En portería</mat-button-toggle>
        <mat-button-toggle value="ENTREGADO">Entregada</mat-button-toggle>
      </mat-button-toggle-group>
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por unidad o remitente" />
    <div class="tc-tabla-contenedor mt-3" role="region" aria-label="Correspondencia" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
          <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
          <th scope="col" tcColumna="remitente" [tabla]="tabla">Remitente</th>
          <th scope="col" tcColumna="recibida" [tabla]="tabla">Recibida</th>
          <th scope="col" tcColumna="entrega" [tabla]="tabla">{{ estado() === 'ENTREGADO' ? 'Entrega' : 'Estado' }}</th>
          <th scope="col"><span class="sr-only">Acciones</span></th>
        </tr>
      </thead>
      <tbody>
        @for (c of tabla.filas(); track c.id) {
          <tr>
            <td><mat-icon class="align-middle" aria-hidden="true">{{ iconos[c.tipo] }}</mat-icon> {{ tipos[c.tipo] }}</td>
            <td>{{ c.unidadEtiqueta }}</td>
            <td>{{ c.remitente ?? '—' }}</td>
            <td>{{ c.fechaRecepcion | date: 'dd/MM HH:mm' }} · {{ c.guardaNombre }}</td>
            <td>
              @if (c.fechaEntrega) {
                {{ c.fechaEntrega | date: 'dd/MM HH:mm' }} a {{ c.recibidoPorNombre }}
              } @else {
                {{ estados[c.estado] }} · {{ tiempoEnPorteria(c) }}
              }
            </td>
            <td class="whitespace-nowrap">
              @if (c.tieneFoto) {
                <button mat-button type="button" (click)="foto(c)">Foto</button>
              }
              @if (esGuarda() && c.estado === 'EN_PORTERIA') {
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="entregar(c)">Entregar</button>
              }
            </td>
          </tr>
        } @empty {
          @if (registros().length === 0) {
            <tr><td colspan="6">Sin correspondencia.</td></tr>
          }
        }
      </tbody>
    </table>
    </div>
  `,
})
export class Correspondencia {
  private readonly api = inject(PorteriaApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipos = NOMBRE_TIPO_CORRESPONDENCIA;
  protected readonly iconos = ICONO_CORRESPONDENCIA;
  protected readonly estados = NOMBRE_ESTADO_CORRESPONDENCIA;
  protected readonly esGuarda = computed(() => this.sesion.tieneRol('GUARD'));
  protected readonly esPersonal = computed(() => this.sesion.tieneRol('GUARD', 'ADMIN'));
  protected readonly estado = signal<EstadoCorrespondencia>('EN_PORTERIA');
  protected readonly registros = signal<Registro[]>([]);
  protected readonly tabla = new FiltroTabla<Registro>(
    this.registros,
    [
      { clave: 'tipo', titulo: 'Tipo', valor: (c) => NOMBRE_TIPO_CORRESPONDENCIA[c.tipo] },
      { clave: 'unidad', titulo: 'Unidad', valor: (c) => c.unidadEtiqueta, filtro: 'texto' },
      { clave: 'remitente', titulo: 'Remitente', valor: (c) => c.remitente, filtro: 'texto' },
      { clave: 'recibida', titulo: 'Recibida', valor: (c) => c.fechaRecepcion, filtro: 'ninguno' },
      // Entregada: fecha de entrega; en portería: desde cuándo espera.
      { clave: 'entrega', titulo: 'Entrega', valor: (c) => c.fechaEntrega ?? c.fechaRecepcion, filtro: 'ninguno' },
    ],
    (c) => `${c.guardaNombre ?? ''} ${c.recibidoPorNombre ?? ''}`,
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      const estado = this.estado();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(estado));
    });
  }

  private async cargar(estado: EstadoCorrespondencia): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.registros.set(await this.api.correspondencia(estado));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Días completos desde que llegó, para ver de un vistazo lo que lleva tiempo esperando. */
  protected tiempoEnPorteria(registro: Registro): string {
    const dias = Math.floor((Date.now() - Date.parse(registro.fechaRecepcion)) / 86_400_000);
    if (dias < 1) return 'llegó hoy';
    return dias === 1 ? 'hace 1 día' : `hace ${dias} días`;
  }

  protected async foto(registro: Registro): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.fotoCorrespondencia(registro.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async entregar(registro: Registro): Promise<void> {
    const recibidoPor = await pedirTexto(this.dialogo, {
      titulo: `Entregar a ${registro.unidadEtiqueta}`,
      etiqueta: 'Nombre de quien recibe',
      accion: 'Entregar',
      obligatorio: true,
    });
    if (recibidoPor === null) return;
    this.ocupado.set(true);
    try {
      await this.api.entregar(registro.id, recibidoPor.trim());
      this.avisos.open('Entrega registrada. Le avisamos al hogar.', 'Cerrar', { duration: 4000 });
      await this.cargar(this.estado());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
