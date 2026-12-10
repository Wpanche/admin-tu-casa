import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTableModule } from '@angular/material/table';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { Solicitud } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_SOLICITUD,
  NOMBRE_SECCION,
  NOMBRE_TIPO_SOLICITUD,
  valorLegible,
} from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

type Cambio = Solicitud['cambios'][number];

/** Una solicitud de cambio con el antes y el después y los votos del consejo. */
@Component({
  selector: 'tc-detalle-solicitud',
  imports: [DatePipe, MatCardModule, MatTableModule, MatButtonModule, TABLA_FILTRABLE],
  template: `
    @let s = solicitud();
    <mat-card appearance="outlined">
      <mat-card-header>
        <mat-card-title>{{ s.motivo }}</mat-card-title>
        <mat-card-subtitle>
          {{ tipos[s.tipo] }} · {{ estados[s.estado] }} · propuesta por {{ s.propuestaPorNombre }} el
          {{ s.creadaEn | date: 'dd/MM/yyyy HH:mm' }}
          @if (s.estado === 'PENDIENTE' && s.expiraEn) {
            · vence el {{ s.expiraEn | date: 'dd/MM/yyyy HH:mm' }}
          }
        </mat-card-subtitle>
      </mat-card-header>
      <mat-card-content>
        @if (s.motivoResolucion) {
          <p class="tc-aviso mb-3" role="note">{{ s.motivoResolucion }}</p>
        }
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar parámetro o valor" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Cambios de la solicitud" tabindex="0">
        <table mat-table [dataSource]="tabla.filas()" class="w-full">
          <ng-container matColumnDef="seccion">
            <th mat-header-cell *matHeaderCellDef tcColumna="seccion" [tabla]="tabla">Sección</th>
            <td mat-cell *matCellDef="let c">{{ seccion(c) }}</td>
          </ng-container>
          <ng-container matColumnDef="etiqueta">
            <th mat-header-cell *matHeaderCellDef tcColumna="etiqueta" [tabla]="tabla">Parámetro</th>
            <td mat-cell *matCellDef="let c">{{ c.etiqueta }}</td>
          </ng-container>
          <ng-container matColumnDef="anterior">
            <th mat-header-cell *matHeaderCellDef tcColumna="anterior" [tabla]="tabla">Antes</th>
            <td mat-cell *matCellDef="let c">{{ legible(c.anterior) }}</td>
          </ng-container>
          <ng-container matColumnDef="nuevo">
            <th mat-header-cell *matHeaderCellDef tcColumna="nuevo" [tabla]="tabla">Después</th>
            <td mat-cell *matCellDef="let c" class="font-medium">{{ legible(c.nuevo) }}</td>
          </ng-container>
          <tr mat-header-row *matHeaderRowDef="columnas"></tr>
          <tr mat-row *matRowDef="let fila; columns: columnas"></tr>
        </table>
        </div>

        @if (s.aprobadores.length > 0) {
          <h3 class="mt-4 text-base font-medium">Consejo</h3>
          <ul class="m-0 list-none p-0">
            @for (a of s.aprobadores; track a.usuarioId) {
              <li class="py-1">
                {{ a.nombre }}:
                @if (a.voto === 'APROBADA') {
                  aprobó
                } @else if (a.voto === 'RECHAZADA') {
                  rechazó — “{{ a.comentario }}”
                } @else {
                  pendiente
                }
                @if (a.votadoEn) {
                  <span class="text-sm opacity-70">({{ a.votadoEn | date: 'dd/MM/yyyy HH:mm' }})</span>
                }
              </li>
            }
          </ul>
        }
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-card-content>
      @if (puedeVotar() || puedeCancelar()) {
        <mat-card-actions align="end">
          @if (puedeCancelar()) {
            <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">Cancelar solicitud</button>
          }
          @if (puedeVotar()) {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="rechazar()">Rechazar</button>
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aprobar()">Aprobar</button>
          }
        </mat-card-actions>
      }
    </mat-card>
  `,
})
export class DetalleSolicitud {
  readonly solicitud = input.required<Solicitud>();
  readonly actualizada = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly columnas = ['seccion', 'etiqueta', 'anterior', 'nuevo'];
  protected readonly estados = NOMBRE_ESTADO_SOLICITUD;
  protected readonly tipos = NOMBRE_TIPO_SOLICITUD;
  protected seccion(cambio: Cambio): string {
    return NOMBRE_SECCION[cambio.seccion];
  }
  protected readonly legible = valorLegible;
  private readonly cambios = computed<Cambio[]>(() => this.solicitud().cambios);
  protected readonly tabla = new FiltroTabla<Cambio>(this.cambios, [
    { clave: 'seccion', titulo: 'Sección', valor: (c) => this.seccion(c) },
    { clave: 'etiqueta', titulo: 'Parámetro', valor: (c) => c.etiqueta, filtro: 'texto' },
    { clave: 'anterior', titulo: 'Antes', valor: (c) => this.legible(c.anterior), filtro: 'texto' },
    { clave: 'nuevo', titulo: 'Después', valor: (c) => this.legible(c.nuevo), filtro: 'texto' },
  ]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  private readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);

  protected readonly puedeVotar = computed(() => {
    const s = this.solicitud();
    return (
      s.estado === 'PENDIENTE' &&
      this.sesion.tieneRol('CONSEJO') &&
      s.aprobadores.some((a) => a.usuarioId === this.usuarioId() && a.voto === null)
    );
  });

  protected readonly puedeCancelar = computed(
    () => this.solicitud().estado === 'PENDIENTE' && this.solicitud().propuestaPorId === this.usuarioId(),
  );

  protected async aprobar(): Promise<void> {
    await this.ejecutar(() => this.api.votar(this.solicitud().id, 'APROBADA', null), 'Voto registrado.');
  }

  protected async rechazar(): Promise<void> {
    const comentario = await pedirTexto(this.dialogo, {
      titulo: 'Rechazar solicitud',
      etiqueta: 'Motivo del rechazo',
      descripcion: 'Un solo rechazo rechaza la solicitud completa.',
      accion: 'Rechazar',
    });
    if (comentario === null) return;
    await this.ejecutar(() => this.api.votar(this.solicitud().id, 'RECHAZADA', comentario), 'Solicitud rechazada.');
  }

  protected async cancelar(): Promise<void> {
    await this.ejecutar(() => this.api.cancelar(this.solicitud().id), 'Solicitud cancelada.');
  }

  private async ejecutar(accion: () => Promise<Solicitud>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const resultado = await accion();
      this.avisos.open(
        resultado.estado === 'APROBADA' ? 'Solicitud aprobada y aplicada.' : mensaje,
        'Cerrar',
        { duration: 5000 },
      );
      this.actualizada.emit(resultado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
