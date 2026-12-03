import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { DocumentoGenerado } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_DOCUMENTO, NOMBRE_ESTADO_CORREO } from './formato-cartera';

/** Documentos PDF generados (cuentas, recibos, certificados, informes) con la evidencia de entrega del correo. */
@Component({
  selector: 'tc-cartera-documentos',
  imports: [DatePipe, MatButtonModule, MatProgressBarModule],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @for (d of documentos(); track d.id) {
        <article class="max-w-4xl rounded-lg border border-solid p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="m-0 text-base">
              {{ nombres[d.tipo] }} · versión {{ d.version }} ·
              {{ d.generadoEn | date: 'dd/MM/yyyy HH:mm' }}
            </h2>
            <div class="flex gap-1">
              <button mat-button type="button" [disabled]="ocupado()" (click)="descargar(d)">
                Descargar
              </button>
              @if (esAdmin()) {
                <button mat-button type="button" [disabled]="ocupado()" (click)="reenviar(d)">
                  Reenviar
                </button>
              }
            </div>
          </div>
          <p class="m-0 break-all text-xs">SHA-256 {{ d.hashSha256 }}</p>
          @if (d.envios.length > 0) {
            <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Documentos generados" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col">Destinatario</th>
                  <th scope="col">Estado</th>
                  <th scope="col">Enviado</th>
                  <th scope="col">Entregado</th>
                </tr>
              </thead>
              <tbody>
                @for (e of d.envios; track e.destinatario + e.creadoEn) {
                  <tr>
                    <td>{{ e.destinatario }}</td>
                    <td>
                      {{ estadosCorreo[e.estado] }}
                      @if (e.detalle) {
                        <span class="block text-sm">{{ e.detalle }}</span>
                      }
                    </td>
                    <td>{{ e.enviadoEn ? (e.enviadoEn | date: 'dd/MM HH:mm') : '' }}</td>
                    <td>{{ e.entregadoEn ? (e.entregadoEn | date: 'dd/MM HH:mm') : '' }}</td>
                  </tr>
                }
              </tbody>
            </table>
            </div>
          } @else {
            <p class="mb-0 mt-2 text-sm">Sin envíos por correo.</p>
          }
        </article>
      } @empty {
        @if (!cargando()) {
          <p>Aún no se han generado documentos.</p>
        }
      }
    </div>
  `,
})
export class CarteraDocumentos implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly aviso = inject(MatSnackBar);
  protected readonly nombres = NOMBRE_DOCUMENTO;
  protected readonly estadosCorreo = NOMBRE_ESTADO_CORREO;
  protected readonly documentos = signal<DocumentoGenerado[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.documentos.set(await this.api.documentos());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected descargar(d: DocumentoGenerado): Promise<void> {
    return this.accion(async () => abrirDescarga(await this.api.descargarDocumento(d.id)));
  }

  protected reenviar(d: DocumentoGenerado): Promise<void> {
    return this.accion(async () => {
      await this.api.reenviarDocumento(d.id);
      this.aviso.open('Reenvío programado.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    });
  }

  private async accion(trabajo: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      await trabajo();
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
