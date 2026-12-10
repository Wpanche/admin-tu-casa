import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RegistrosApi } from '../../core/api/registros-api';
import type {
  DocumentoVehiculo,
  EstadoVehiculo,
  RequisitoVehiculo,
  Vehiculo,
} from '../../core/api/tipos';
import { CampoArchivo } from '../../shared/campo-archivo';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosDocumentosVehiculo {
  readonly vehiculo: Vehiculo;
  /** La administración revisa (aprueba o rechaza). */
  readonly revisa: boolean;
  /** Quien vive en la unidad (o la administración) sube y quita documentos. */
  readonly edita: boolean;
}

export const NOMBRE_ESTADO_VEHICULO: Record<EstadoVehiculo, string> = {
  PENDIENTE: 'Por revisar',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
};

/** Clase de la pastilla de cada estado. */
export const CLASE_ESTADO_VEHICULO: Record<EstadoVehiculo, string> = {
  PENDIENTE: 'tc-espera',
  APROBADO: 'tc-ok',
  RECHAZADO: 'tc-mal',
};

interface Fila {
  readonly requisito: RequisitoVehiculo;
  readonly documentos: DocumentoVehiculo[];
  readonly vigente: boolean;
}

/** Documentos de un vehículo por requisito y su revisión por la administración. */
@Component({
  selector: 'tc-dialogo-documentos-vehiculo',
  imports: [
    SELECTOR_FECHA,
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatTooltipModule,
    CampoArchivo,
  ],
  template: `
    <h2 mat-dialog-title>Documentos de {{ vehiculo().placa }}</h2>
    <mat-dialog-content>
      <p class="m-0 flex flex-wrap items-center gap-2">
        {{ tipos[vehiculo().tipo] }}
        <span class="tc-pastilla" [class]="clases[vehiculo().estado]">{{
          estados[vehiculo().estado]
        }}</span>
      </p>
      @if (vehiculo().estado === 'RECHAZADO' && vehiculo().motivoRechazo) {
        <p class="tc-error mb-0 mt-2" role="note">
          Motivo del rechazo: {{ vehiculo().motivoRechazo }}
        </p>
      }
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }

      @if (!cargando() && filas().length === 0) {
        <p class="mt-4">La administración no pide documentos para este tipo de vehículo.</p>
      }
      <ol class="tc-requisitos">
        @for (f of filas(); track f.requisito.id) {
          <li class="tc-requisito">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <h3 class="m-0 text-base">{{ f.requisito.nombre }}</h3>
              <span class="tc-pastilla" [class.tc-ok]="f.vigente" [class.tc-mal]="!f.vigente">
                {{ f.vigente ? 'Cargado' : 'Falta' }}
              </span>
            </div>
            @if (f.requisito.descripcion) {
              <p class="m-0 text-sm">{{ f.requisito.descripcion }}</p>
            }
            <ul class="tc-archivos">
              @for (d of f.documentos; track d.id) {
                <li>
                  <button mat-button type="button" (click)="descargar(d)">
                    <mat-icon aria-hidden="true">description</mat-icon>
                    {{ d.archivo.nombre }}
                  </button>
                  @if (d.venceEn) {
                    <span class="text-sm" [class.tc-error]="d.venceEn < hoy">
                      Vence el {{ d.venceEn | date: 'dd/MM/yyyy' }}
                    </span>
                  }
                  @if (datos.edita) {
                    <button
                      mat-icon-button
                      type="button"
                      (click)="quitar(d)"
                      [attr.aria-label]="'Quitar ' + d.archivo.nombre"
                      [matTooltip]="'Quitar ' + d.archivo.nombre"
                    >
                      <mat-icon>delete</mat-icon>
                    </button>
                  }
                </li>
              }
            </ul>
            @if (datos.edita) {
              <div class="tc-subir">
                <tc-campo-archivo
                  [etiqueta]="'Agregar archivo: ' + f.requisito.nombre"
                  accept=".pdf,.jpg,.jpeg,.png"
                  ayuda="PDF o foto. Puedes subir varios (por ejemplo, frente y reverso)."
                  [deshabilitado]="ocupado()"
                  (archivoChange)="subir(f.requisito, $event)"
                />
                @if (f.requisito.pideVencimiento) {
                  <mat-form-field subscriptSizing="dynamic" class="w-full sm:w-48">
                    <mat-label>Vence el</mat-label>
                    <input
                      matInput
                      [matDatepicker]="selectorFecha1"
                      [min]="hoy"
                      [(ngModel)]="vencimientos[f.requisito.id]"
                    />
                    <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
                    <mat-datepicker #selectorFecha1 />
                  </mat-form-field>
                }
              </div>
            }
          </li>
        }
      </ol>
    </mat-dialog-content>
    <mat-dialog-actions>
      @if (datos.revisa) {
        @if (vehiculo().estado !== 'RECHAZADO') {
          <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar()">
            Rechazar
          </button>
        }
        @if (vehiculo().estado !== 'APROBADO') {
          <button
            mat-flat-button
            type="button"
            [disabled]="ocupado() || !completo()"
            (click)="aprobar()"
          >
            Aprobar
          </button>
        }
      }
      <button mat-button type="button" (click)="cerrar()">Cerrar</button>
    </mat-dialog-actions>
  `,
  styles: `
    .tc-requisitos {
      display: grid;
      gap: 0.75rem;
      margin: 1rem 0 0;
      padding: 0;
      list-style: none;
    }
    .tc-requisito {
      display: grid;
      gap: 0.375rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 12px;
    }
    .tc-archivos {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-archivos li {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.25rem 0.5rem;
    }
    .tc-subir {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      gap: 0.5rem;
    }
    .tc-subir tc-campo-archivo {
      flex: 1 1 18rem;
    }
  `,
})
export class DialogoDocumentosVehiculo {
  protected readonly datos = inject<DatosDocumentosVehiculo>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoDocumentosVehiculo, Vehiculo>>(MatDialogRef);
  private readonly api = inject(RegistrosApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly estados = NOMBRE_ESTADO_VEHICULO;
  protected readonly clases = CLASE_ESTADO_VEHICULO;
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly vehiculo = signal(this.datos.vehiculo);
  private readonly requisitos = signal<RequisitoVehiculo[]>([]);
  private readonly documentos = signal<DocumentoVehiculo[]>([]);
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected vencimientos: Record<string, string> = {};

  protected readonly filas = computed<Fila[]>(() =>
    this.requisitos().map((requisito) => {
      const documentos = this.documentos().filter((d) => d.requisitoId === requisito.id);
      return {
        requisito,
        documentos,
        vigente: documentos.some((d) => !d.venceEn || d.venceEn >= this.hoy),
      };
    }),
  );
  protected readonly completo = computed(() => this.filas().every((f) => f.vigente));

  constructor() {
    // Con Esc o un clic afuera también se entrega el vehículo, que pudo cambiar de estado.
    this.ref.disableClose = true;
    this.ref.backdropClick().subscribe(() => this.cerrar());
    this.ref.keydownEvents().subscribe((evento) => {
      if (evento.key === 'Escape') this.cerrar();
    });
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      const [requisitos, documentos] = await Promise.all([
        this.api.requisitosVehiculo(this.vehiculo().tipo),
        this.api.documentosVehiculo(this.vehiculo().id),
      ]);
      this.requisitos.set(requisitos);
      this.documentos.set(documentos);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Tras un cambio, el vehículo puede volver a revisión: se relee su estado. */
  private async releerVehiculo(): Promise<void> {
    const actual = (await this.api.vehiculos(this.vehiculo().unidadId)).find(
      (v) => v.id === this.vehiculo().id,
    );
    if (actual) this.vehiculo.set(actual);
  }

  protected async subir(requisito: RequisitoVehiculo, archivo: File | null): Promise<void> {
    if (!archivo) return;
    const vence = this.vencimientos[requisito.id] || null;
    if (requisito.pideVencimiento && !vence) {
      this.error.set(`Indica primero cuándo vence: ${requisito.nombre}.`);
      return;
    }
    await this.ejecutar(async () => {
      const documento = await this.api.subirDocumentoVehiculo(
        this.vehiculo().id,
        requisito.id,
        archivo,
        vence,
      );
      this.documentos.update((docs) => [...docs, documento]);
      await this.releerVehiculo();
    });
  }

  protected async quitar(documento: DocumentoVehiculo): Promise<void> {
    await this.ejecutar(async () => {
      await this.api.quitarDocumentoVehiculo(this.vehiculo().id, documento.id);
      this.documentos.update((docs) => docs.filter((d) => d.id !== documento.id));
      await this.releerVehiculo();
    });
  }

  protected descargar(documento: DocumentoVehiculo): Promise<void> {
    return abrirDescarga(
      async () => (await this.api.descargaDocumentoVehiculo(this.vehiculo().id, documento.id)).url,
    );
  }

  protected async aprobar(): Promise<void> {
    await this.ejecutar(async () =>
      this.vehiculo.set(await this.api.aprobarVehiculo(this.vehiculo().id)),
    );
  }

  protected async rechazar(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar ${this.vehiculo().placa}`,
      etiqueta: 'Motivo (lo verá quien registró el vehículo)',
      accion: 'Rechazar',
    });
    if (motivo === null) return;
    await this.ejecutar(async () =>
      this.vehiculo.set(await this.api.rechazarVehiculo(this.vehiculo().id, motivo)),
    );
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected cerrar(): void {
    this.ref.close(this.vehiculo());
  }
}
