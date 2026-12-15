import { ClipboardModule } from '@angular/cdk/clipboard';
import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { MatTooltipModule } from '@angular/material/tooltip';
import type {
  EstadoFactura,
  Exportacion,
  FacturaElectronica,
  FormatoContable,
} from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { formatearPesos, periodoDe } from '../cartera/formato-cartera';
import {
  NOMBRE_ESTADO_FACTURA,
  NOMBRE_ESTADO_NOTA_CREDITO,
  NOMBRE_FORMATO_CONTABLE,
} from '../transparencia/etiquetas-transparencia';
import { corregirAdquiriente } from './dialogo-adquiriente';
import { VALIDACION } from '../../shared/validacion';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { porcentajeTexto } from '../../shared/formato';

const NOMBRE_ORIGEN_FACTURA: Record<FacturaElectronica['origen'], string> = {
  COBRO_PARQUEADERO: 'Parqueadero de visitantes',
  RESERVA_ZONA: 'Alquiler de zona común',
  RESERVA_EXTERNA: 'Reserva de externo',
  OTRO_INGRESO_GRAVADO: 'Otro ingreso gravado',
};

/** Mes anterior al actual: el último periodo cerrado que se puede exportar. */
function mesAnterior(): string {
  const hoy = new Date();
  return periodoDe(new Date(hoy.getFullYear(), hoy.getMonth() - 1, 1));
}

/**
 * Contabilidad: exportación mensual al software del contador, historial de exportaciones con
 * su huella, e ingresos gravados registrados para facturación electrónica.
 */
@Component({
  selector: 'tc-contabilidad',
  imports: [
    TABLA_FILTRABLE,
    ClipboardModule,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    MatTabsModule,
    MatTooltipModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Contabilidad</h1>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <mat-tab-group mat-stretch-tabs="false">
      <mat-tab label="Exportaciones">
        <div class="flex max-w-5xl flex-col gap-4 pt-4">
          @if (esAdmin()) {
            <form
              [formGroup]="formulario"
              (ngSubmit)="exportar()"
              class="flex flex-wrap items-center gap-3"
            >
              <mat-form-field subscriptSizing="dynamic">
                <mat-label>Mes cerrado</mat-label>
                <input matInput type="month" formControlName="periodo" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field subscriptSizing="dynamic">
                <mat-label>Formato</mat-label>
                <mat-select formControlName="formato">
                  <mat-option value="">El configurado</mat-option>
                  @for (f of formatos; track f[0]) {
                    <mat-option [value]="f[0]">{{ f[1] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-flat-button type="submit" [disabled]="ocupado()">Exportar</button>
            </form>
            <p class="m-0 text-sm">
              Las cuentas del PUC y los códigos de comprobante se configuran en Configuración →
              Contabilidad. Si falta alguno, la exportación indica cuál.
            </p>
          }
          <tc-barra-tabla
            [tabla]="tablaExportaciones"
            etiqueta="Buscar por periodo, formato o huella"
          />
          <div class="tc-tabla-contenedor" role="region" aria-label="Contabilidad" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="periodo" [tabla]="tablaExportaciones">Periodo</th>
                  <th scope="col" tcColumna="formato" [tabla]="tablaExportaciones">Formato</th>
                  <th
                    scope="col"
                    class="text-right"
                    tcColumna="registros"
                    [tabla]="tablaExportaciones"
                  >
                    Registros
                  </th>
                  <th scope="col" tcColumna="generada" [tabla]="tablaExportaciones">Generada</th>
                  <th scope="col" tcColumna="huella" [tabla]="tablaExportaciones">
                    Huella SHA-256
                  </th>
                  <th scope="col"></th>
                </tr>
              </thead>
              <tbody>
                @for (x of tablaExportaciones.filas(); track x.id) {
                  <tr>
                    <td>{{ x.periodo }}</td>
                    <td>{{ nombreFormato[x.formato] }}</td>
                    <td class="text-right">{{ x.registros }}</td>
                    <td>
                      {{ x.generadaEn | date: 'dd/MM/yyyy HH:mm' }}<br /><span class="text-sm">{{
                        x.generadaPorNombre
                      }}</span>
                    </td>
                    <td class="font-mono text-xs break-all">{{ x.hashSha256 }}</td>
                    <td>
                      @if (puedeDescargar()) {
                        <button mat-button type="button" (click)="descargar(x.id)">
                          Descargar
                        </button>
                      }
                    </td>
                  </tr>
                } @empty {
                  @if (exportaciones().length === 0) {
                    <tr>
                      <td colspan="6">Sin exportaciones.</td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>
        </div>
      </mat-tab>
      <mat-tab label="Facturación electrónica">
        <div class="flex max-w-5xl flex-col gap-3 pt-4">
          <p class="m-0 text-sm">
            Los ingresos gravados (parqueadero de visitantes y alquiler de zonas comunes, según la
            configuración) se facturan ante la DIAN con Factus, a nombre del NIT del conjunto. Si la
            DIAN rechaza una factura, corrige el adquiriente y reenvíala; para anular una factura
            aceptada se emite una nota crédito.
          </p>
          <mat-form-field subscriptSizing="dynamic" class="w-64">
            <mat-label>Estado</mat-label>
            <mat-select
              [value]="estadoFactura()"
              (selectionChange)="estadoFactura.set($event.value)"
            >
              <mat-option [value]="null">Todos</mat-option>
              @for (e of estadosFactura; track e[0]) {
                <mat-option [value]="e[0]">{{ e[1] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <tc-barra-tabla
            [tabla]="tablaFacturas"
            etiqueta="Buscar por concepto, adquiriente o número"
          />
          <div
            class="tc-tabla-contenedor"
            role="region"
            aria-label="Facturas electrónicas"
            tabindex="0"
          >
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="fecha" [tabla]="tablaFacturas">Fecha</th>
                  <th scope="col" tcColumna="concepto" [tabla]="tablaFacturas">Concepto</th>
                  <th scope="col" tcColumna="adquiriente" [tabla]="tablaFacturas">Adquiriente</th>
                  <th
                    scope="col"
                    class="text-right tc-num"
                    tcColumna="total"
                    [tabla]="tablaFacturas"
                  >
                    Total
                  </th>
                  <th scope="col" tcColumna="factura" [tabla]="tablaFacturas">Factura</th>
                  @if (esAdmin()) {
                    <th scope="col"></th>
                  }
                </tr>
              </thead>
              <tbody>
                @for (f of tablaFacturas.filas(); track f.id) {
                  <tr>
                    <td>{{ f.creadaEn | date: 'dd/MM/yyyy' }}</td>
                    <td>
                      {{ f.descripcion }}<br /><span class="text-sm">{{
                        nombreOrigen[f.origen]
                      }}</span>
                    </td>
                    <td>
                      {{ f.adquirienteNombre ?? 'Consumidor final' }}
                      @if (f.adquirienteDocumento) {
                        <br /><span class="text-sm"
                          >{{ f.adquirienteTipoDocumento }} {{ f.adquirienteDocumento }}</span
                        >
                      }
                    </td>
                    <td class="tc-num">
                      {{ pesos(f.total) }}<br /><span class="text-sm"
                        >IVA {{ pesos(f.iva) }} ({{ pct(f.porcentajeIva) }})</span
                      >
                    </td>
                    <td>
                      <strong>{{ nombreEstadoFactura[f.estado] }}</strong>
                      @if (f.modo === 'PRUEBAS') {
                        <span class="text-sm"> · pruebas</span>
                      }
                      @if (f.numero) {
                        <br />
                        @if (f.urlPublica) {
                          <a [href]="f.urlPublica" target="_blank" rel="noopener">{{ f.numero }}</a>
                        } @else {
                          {{ f.numero }}
                        }
                      }
                      @if (f.cufe) {
                        <br /><span class="tc-secundario font-mono" [matTooltip]="f.cufe"
                          >CUFE {{ f.cufe.slice(0, 12) }}…</span
                        ><button
                          mat-icon-button
                          type="button"
                          class="align-middle"
                          aria-label="Copiar CUFE"
                          matTooltip="Copiar CUFE"
                          [cdkCopyToClipboard]="f.cufe"
                          (cdkCopyToClipboardCopied)="copiado($event)"
                        >
                          <mat-icon>content_copy</mat-icon>
                        </button>
                      }
                      @if (f.detalleRechazo) {
                        <br /><span class="tc-error text-sm">{{ f.detalleRechazo }}</span>
                      } @else if (f.ultimoError && f.estado !== 'ACEPTADA') {
                        <br /><span class="text-sm"
                          >{{ f.ultimoError }} (intento {{ f.intentos }})</span
                        >
                      }
                      @if (f.notaCredito; as n) {
                        <br /><span class="text-sm"
                          >{{ nombreEstadoNota[n.estado] }}
                          @if (n.numero) {
                            @if (n.urlPublica) {
                              <a [href]="n.urlPublica" target="_blank" rel="noopener">{{
                                n.numero
                              }}</a>
                            } @else {
                              {{ n.numero }}
                            }
                          }
                          — {{ n.motivo }}</span
                        >
                        @if (n.detalleRechazo) {
                          <br /><span class="tc-error text-sm">{{ n.detalleRechazo }}</span>
                        }
                      }
                    </td>
                    @if (esAdmin()) {
                      <td class="whitespace-nowrap">
                        @if (f.estado === 'RECHAZADA') {
                          <button
                            mat-button
                            type="button"
                            [disabled]="ocupado()"
                            (click)="reenviar(f)"
                          >
                            Corregir y reenviar
                          </button>
                        }
                        @if (f.notaCredito?.estado === 'RECHAZADA') {
                          <button
                            mat-button
                            type="button"
                            [disabled]="ocupado()"
                            (click)="reenviarNota(f)"
                          >
                            Reenviar nota
                          </button>
                        }
                        @if (anulable(f)) {
                          <button
                            mat-button
                            type="button"
                            [disabled]="ocupado()"
                            (click)="anular(f)"
                          >
                            Anular
                          </button>
                        }
                      </td>
                    }
                  </tr>
                } @empty {
                  @if (facturas().length === 0) {
                    <tr>
                      <td [attr.colspan]="esAdmin() ? 6 : 5">Sin ingresos gravados registrados.</td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>
        </div>
      </mat-tab>
    </mat-tab-group>
  `,
})
export class Contabilidad {
  protected readonly pct = porcentajeTexto;
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly nombreFormato = NOMBRE_FORMATO_CONTABLE;
  protected readonly formatos = Object.entries(NOMBRE_FORMATO_CONTABLE) as [
    FormatoContable,
    string,
  ][];
  protected readonly nombreEstadoFactura = NOMBRE_ESTADO_FACTURA;
  protected readonly estadosFactura = Object.entries(NOMBRE_ESTADO_FACTURA) as [
    EstadoFactura,
    string,
  ][];
  protected readonly nombreOrigen = NOMBRE_ORIGEN_FACTURA;
  protected readonly nombreEstadoNota = NOMBRE_ESTADO_NOTA_CREDITO;
  protected readonly pesos = formatearPesos;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  /** El auditor consulta las exportaciones, pero el archivo solo lo bajan ADMIN y revisor. */
  protected readonly puedeDescargar = computed(() =>
    this.sesion.tieneRol('ADMIN', 'REVISOR_FISCAL'),
  );
  protected readonly exportaciones = signal<Exportacion[]>([]);
  protected readonly facturas = signal<FacturaElectronica[]>([]);
  protected readonly estadoFactura = signal<EstadoFactura | null>(null);
  protected readonly tablaExportaciones = new FiltroTabla<Exportacion>(
    this.exportaciones,
    [
      { clave: 'periodo', titulo: 'Periodo', valor: (x) => x.periodo },
      { clave: 'formato', titulo: 'Formato', valor: (x) => NOMBRE_FORMATO_CONTABLE[x.formato] },
      { clave: 'registros', titulo: 'Registros', valor: (x) => x.registros, filtro: 'ninguno' },
      { clave: 'generada', titulo: 'Generada', valor: (x) => x.generadaEn, filtro: 'ninguno' },
      { clave: 'huella', titulo: 'Huella SHA-256', valor: (x) => x.hashSha256, filtro: 'texto' },
    ],
    (x) => x.generadaPorNombre ?? '',
  );
  protected readonly tablaFacturas = new FiltroTabla<FacturaElectronica>(
    this.facturas,
    [
      { clave: 'fecha', titulo: 'Fecha', valor: (f) => f.creadaEn, filtro: 'ninguno' },
      { clave: 'concepto', titulo: 'Concepto', valor: (f) => f.descripcion, filtro: 'texto' },
      {
        clave: 'adquiriente',
        titulo: 'Adquiriente',
        valor: (f) => f.adquirienteNombre ?? 'Consumidor final',
        filtro: 'texto',
      },
      { clave: 'total', titulo: 'Total', valor: (f) => f.total, filtro: 'ninguno' },
      { clave: 'factura', titulo: 'Factura', valor: (f) => NOMBRE_ESTADO_FACTURA[f.estado] },
    ],
    (f) =>
      [
        NOMBRE_ORIGEN_FACTURA[f.origen],
        f.adquirienteDocumento,
        f.numero,
        f.cufe,
        f.notaCredito?.numero,
      ]
        .filter(Boolean)
        .join(' '),
  );
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    periodo: [mesAnterior(), [Validators.required, Validators.pattern(/^\d{4}-\d{2}$/)]],
    formato: ['' as FormatoContable | ''],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargarExportaciones());
    });
    effect(() => {
      const estado = this.estadoFactura();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargarFacturas(estado));
    });
  }

  private async cargarExportaciones(): Promise<void> {
    try {
      this.exportaciones.set(await this.api.exportaciones());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async cargarFacturas(estado: EstadoFactura | null): Promise<void> {
    try {
      this.facturas.set(await this.api.facturas(estado));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async exportar(): Promise<void> {
    const { periodo, formato } = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      await abrirDescarga(async () => (await this.api.exportar(periodo, formato || null)).url);
      this.avisos.open(`Exportación de ${periodo} generada.`, 'Cerrar', { duration: 5000 });
      await this.cargarExportaciones();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async descargar(id: string): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.archivoExportacion(id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  /** Se puede anular mientras la DIAN no la esté validando y no tenga ya una nota crédito. */
  protected anulable(f: FacturaElectronica): boolean {
    return f.estado !== 'ENVIADA' && f.estado !== 'ANULADA' && f.notaCredito === null;
  }

  private async accion(hacer: () => Promise<FacturaElectronica>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      await hacer();
      this.avisos.open(mensaje, 'Cerrar', { duration: 6000 });
      await this.cargarFacturas(this.estadoFactura());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async reenviar(f: FacturaElectronica): Promise<void> {
    const adquiriente = await corregirAdquiriente(this.dialogo, f);
    if (adquiriente === null) return;
    await this.accion(
      () => this.api.reenviarFactura(f.id, adquiriente),
      'La factura quedó en cola para enviarse de nuevo a la DIAN.',
    );
  }

  protected async reenviarNota(f: FacturaElectronica): Promise<void> {
    await this.accion(
      () => this.api.reenviarNotaCredito(f.id),
      'La nota crédito quedó en cola para enviarse de nuevo.',
    );
  }

  protected async anular(f: FacturaElectronica): Promise<void> {
    const aceptada = f.estado === 'ACEPTADA';
    const motivo = await pedirTexto(this.dialogo, {
      titulo: aceptada ? 'Anular con nota crédito' : 'Anular factura',
      etiqueta: 'Motivo de la anulación',
      descripcion: aceptada
        ? `Se emitirá una nota crédito ante la DIAN por ${this.pesos(f.total)} que anula la factura ${f.numero ?? ''}.`
        : 'La factura no se ha emitido ante la DIAN: se anula sin enviarla.',
      accion: 'Anular',
    });
    if (motivo === null) return;
    await this.accion(
      () => this.api.anularFactura(f.id, motivo),
      aceptada ? 'La nota crédito quedó en cola para la DIAN.' : 'Factura anulada.',
    );
  }

  protected copiado(ok: boolean): void {
    this.avisos.open(ok ? 'CUFE copiado.' : 'No se pudo copiar el CUFE.', 'Cerrar', {
      duration: 3000,
    });
  }
}
