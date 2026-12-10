import { DatePipe } from '@angular/common';
import { Component, inject, input, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { CarteraApi } from '../../core/api/cartera-api';
import type { Certificado, EstadoCertificado } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_CERTIFICADO, NOMBRE_TIPO_CERTIFICADO } from './formato-cartera';
import { Vacio } from '../../shared/vacio';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

const ESTADOS = Object.keys(NOMBRE_ESTADO_CERTIFICADO) as EstadoCertificado[];

/** Solicitudes de paz y salvo y certificados de deuda: emisión, rechazo, anulación y PDF. */
@Component({
  selector: 'tc-cartera-certificados',
  imports: [DatePipe, MatButtonModule, MatFormFieldModule, MatProgressBarModule, MatSelectModule, Vacio, TABLA_FILTRABLE],
  template: `
    <div class="flex flex-col gap-3 pt-4">
      <mat-form-field class="w-64">
        <mat-label>Estado</mat-label>
        <mat-select [value]="estado()" (selectionChange)="filtrar($event.value)">
          <mat-option [value]="null">Todos</mat-option>
          @for (e of estados; track e) {
            <mat-option [value]="e">{{ nombresEstado[e] }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (certificados().length === 0 && !cargando()) {
        <tc-vacio icono="workspace_premium">No hay certificados con este filtro.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por unidad, código o solicitante" />
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
                <th scope="col" tcColumna="solicitado" [tabla]="tabla">Solicitado</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                <th scope="col" tcColumna="codigo" [tabla]="tabla">Código</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (c of tabla.filas(); track c.id) {
                <tr>
                  <td>{{ c.unidadEtiqueta }}</td>
                  <td>{{ tipos[c.tipo] }}</td>
                  <td>{{ c.solicitadoEn | date: 'dd/MM/yyyy' }} · {{ c.solicitadoPorNombre }}</td>
                  <td>
                    {{ nombresEstado[c.estado] }}
                    @if (c.vigenteHasta && c.estado === 'EMITIDO') {
                      <span class="block text-sm"
                        >hasta {{ c.vigenteHasta | date: 'dd/MM/yyyy' }}</span
                      >
                    }
                    @if (c.motivoRechazo || c.motivoAnulacion) {
                      <span class="block text-sm">{{ c.motivoRechazo ?? c.motivoAnulacion }}</span>
                    }
                  </td>
                  <td>{{ c.codigoVerificacion ?? '' }}</td>
                  <td class="whitespace-nowrap">
                    @if (c.estado === 'EMITIDO') {
                      <button mat-button type="button" (click)="pdf(c)">PDF</button>
                    }
                    @if (esAdmin() && c.estado === 'SOLICITADO') {
                      <button
                        mat-flat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="aprobar(c)"
                      >
                        Emitir
                      </button>
                      <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(c)">
                        Rechazar
                      </button>
                    }
                    @if (esAdmin() && c.estado === 'EMITIDO') {
                      <button mat-button type="button" [disabled]="ocupado()" (click)="anular(c)">
                        Anular
                      </button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>
  `,
})
export class CarteraCertificados implements OnInit {
  readonly esAdmin = input.required<boolean>();
  private readonly api = inject(CarteraApi);
  private readonly dialogo = inject(MatDialog);
  protected readonly estados = ESTADOS;
  protected readonly nombresEstado = NOMBRE_ESTADO_CERTIFICADO;
  protected readonly tipos = NOMBRE_TIPO_CERTIFICADO;
  protected readonly estado = signal<EstadoCertificado | null>('SOLICITADO');
  protected readonly certificados = signal<Certificado[]>([]);
  protected readonly tabla = new FiltroTabla<Certificado>(
    this.certificados,
    [
      { clave: 'unidad', titulo: 'Unidad', valor: (c) => c.unidadEtiqueta, filtro: 'texto' },
      { clave: 'tipo', titulo: 'Tipo', valor: (c) => this.tipos[c.tipo] },
      { clave: 'solicitado', titulo: 'Solicitado', valor: (c) => c.solicitadoEn, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (c) => this.nombresEstado[c.estado] },
      { clave: 'codigo', titulo: 'Código', valor: (c) => c.codigoVerificacion ?? '', filtro: 'texto' },
    ],
    (c) => `${c.solicitadoPorNombre} ${c.motivoRechazo ?? ''} ${c.motivoAnulacion ?? ''}`,
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.cargar();
  }

  protected filtrar(estado: EstadoCertificado | null): void {
    this.estado.set(estado);
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.certificados.set(await this.api.certificados(this.estado()));
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected pdf(c: Certificado): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.pdfCertificado(c.id)));
  }

  protected aprobar(c: Certificado): Promise<void> {
    return this.accion(async () => {
      await this.api.aprobarCertificado(c.id);
      await this.cargar();
    });
  }

  protected async rechazar(c: Certificado): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar la solicitud de ${c.unidadEtiqueta}`,
      etiqueta: 'Motivo (lo verá el residente)',
      accion: 'Rechazar',
    });
    if (!motivo) return;
    await this.accion(async () => {
      await this.api.rechazarCertificado(c.id, motivo);
      await this.cargar();
    });
  }

  protected async anular(c: Certificado): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Anular el certificado ${c.codigoVerificacion ?? ''}`,
      descripcion: 'La verificación pública mostrará el certificado como anulado.',
      etiqueta: 'Motivo',
      accion: 'Anular',
    });
    if (!motivo) return;
    await this.accion(async () => {
      await this.api.anularCertificado(c.id, motivo);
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
