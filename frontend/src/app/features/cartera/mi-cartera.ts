import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import { ErrorApi } from '../../core/api/tipos';
import type {
  Certificado,
  EstadoCuentaCartera,
  MediosPagoCuota,
  PagoCuota,
  TipoCertificado,
} from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { mensajeDeError } from '../../shared/errores';
import { unidadesConFinanzas } from '../visitas/unidades-propias';
import { AvisoDiaPago, calendarioCuota } from './calendario-cuota';
import { pagarCuota } from './dialogo-pago-cuota';
import { aFechaLocal } from '../../shared/fechas';
import {
  formatearPesos,
  NOMBRE_CANAL,
  NOMBRE_ESTADO_CERTIFICADO,
  NOMBRE_ESTADO_CUENTA,
  NOMBRE_ESTADO_PAGO,
  NOMBRE_TIPO_CERTIFICADO,
} from './formato-cartera';
import { MatTooltipModule } from '@angular/material/tooltip';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';

type CuentaDeUnidad = EstadoCuentaCartera['cuentas'][number];

/**
 * Residente: estado de cuenta de su unidad, cuentas de cobro en PDF, pago de la administración,
 * pagos registrados con su recibo y solicitud de paz y salvo o certificado de deuda.
 */
@Component({
  selector: 'tc-mi-cartera',
  imports: [
    AvisoDiaPago,
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTooltipModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Mi estado de cuenta</h1>
    @if (unidades().length > 1) {
      <mat-form-field class="w-64">
        <mat-label>Unidad</mat-label>
        <mat-select [value]="unidadId()" (selectionChange)="unidadId.set($event.value)">
          @for (u of unidades(); track u.id) {
            <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
          }
        </mat-select>
      </mat-form-field>
    }
    @if (unidades().length === 0) {
      <p class="tc-aviso max-w-xl">Tu cuenta no está asociada a una unidad como residente.</p>
    }
    @if (sinAcceso()) {
      <p class="tc-aviso max-w-xl">
        No tienes acceso al estado de cuenta de esta unidad. Si lo necesitas, pídele al propietario
        o a la administración que te habilite «Ve finanzas».
      </p>
    }
    @if (cargando()) {
      <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (estado(); as e) {
      <section class="grid max-w-4xl grid-cols-1 gap-3 sm:grid-cols-3" aria-label="Resumen">
        <div class="rounded-lg border border-solid p-3">
          <p class="m-0 text-sm">Saldo pendiente</p>
          <p class="m-0 text-2xl font-medium">{{ pesos(e.saldoPendiente) }}</p>
        </div>
        <div class="rounded-lg border border-solid p-3">
          <p class="m-0 text-sm">Vencido</p>
          <p class="m-0 text-2xl font-medium" [class.tc-error]="e.saldoVencido > 0">
            {{ pesos(e.saldoVencido) }}
          </p>
        </div>
        <div class="rounded-lg border border-solid p-3">
          <p class="m-0 text-sm">Saldo a favor</p>
          <p class="m-0 text-2xl font-medium">{{ pesos(e.saldoAFavor) }}</p>
        </div>
      </section>
      @if (calendario(); as c) {
        <tc-aviso-dia-pago [calendario]="c" />
      }
      <p class="max-w-3xl">
        Referencia de pago de tu unidad: <strong>{{ e.referenciaPago }}</strong>. Úsala en las
        transferencias y en el recaudo del banco para que el pago se aplique solo.
      </p>
      <div class="flex flex-wrap gap-2">
        @if (medios(); as m) {
          @if (m.canales.length > 0) {
            <button
              mat-flat-button
              type="button"
              [disabled]="e.saldoPendiente <= 0"
              (click)="pagar(e, m)"
            >
              <mat-icon>payments</mat-icon>
              Pagar
            </button>
          } @else {
            <p class="m-0">
              El conjunto todavía no habilitó pagos en línea. Paga en la administración.
            </p>
          }
        }
        <button
          mat-stroked-button
          type="button"
          [disabled]="ocupado() || enTramite('PAZ_Y_SALVO') || e.saldoPendiente > 0"
          [attr.aria-describedby]="e.saldoPendiente > 0 ? 'paz-y-salvo-con-saldo' : null"
          (click)="solicitar('PAZ_Y_SALVO')"
        >
          {{ enTramite('PAZ_Y_SALVO') ? 'Paz y salvo solicitado' : 'Solicitar paz y salvo' }}
        </button>
        <button
          mat-stroked-button
          type="button"
          [disabled]="ocupado() || enTramite('CERTIFICADO_DEUDA')"
          (click)="solicitar('CERTIFICADO_DEUDA')"
        >
          {{
            enTramite('CERTIFICADO_DEUDA')
              ? 'Certificado de deuda solicitado'
              : 'Solicitar certificado de deuda'
          }}
        </button>
      </div>
      @if (e.saldoPendiente > 0 && !enTramite('PAZ_Y_SALVO')) {
        <p id="paz-y-salvo-con-saldo" class="m-0 max-w-3xl text-sm">
          El paz y salvo se pide sin saldo pendiente. Tienes un saldo de
          {{ pesos(e.saldoPendiente) }}: págalo o pide un certificado de deuda.
        </p>
      }

      <section aria-labelledby="cuentas-titulo">
        <h2 id="cuentas-titulo" class="mb-1 mt-4 text-lg">Cuentas de cobro</h2>
        @if (e.cuentas.length === 0) {
          <p>Aún no hay cuentas de cobro para tu unidad.</p>
        } @else {
          <tc-barra-tabla [tabla]="tablaCuentas" etiqueta="Buscar por periodo o número" />
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="periodo" [tabla]="tablaCuentas">Periodo</th>
                  <th scope="col" tcColumna="numero" [tabla]="tablaCuentas">Número</th>
                  <th scope="col" tcColumna="vence" [tabla]="tablaCuentas">Vence</th>
                  <th scope="col" class="tc-num" tcColumna="capital" [tabla]="tablaCuentas">
                    Capital
                  </th>
                  <th scope="col" class="tc-num" tcColumna="intereses" [tabla]="tablaCuentas">
                    Intereses
                  </th>
                  <th scope="col" class="tc-num" tcColumna="saldo" [tabla]="tablaCuentas">Saldo</th>
                  <th scope="col" tcColumna="estado" [tabla]="tablaCuentas">Estado</th>
                  <th scope="col"><span class="sr-only">PDF</span></th>
                </tr>
              </thead>
              <tbody>
                @for (c of tablaCuentas.filas(); track c.id) {
                  <tr>
                    <td>{{ c.periodo }}</td>
                    <td>{{ c.numero }}</td>
                    <td>{{ c.fechaVencimiento | date: 'dd/MM/yyyy' }}</td>
                    <td class="tc-num" [class.line-through]="c.estado === 'ANULADA'">
                      {{ pesos(c.valorCapital) }}
                    </td>
                    <td class="tc-num">{{ pesos(c.valorInteresMora) }}</td>
                    <td class="tc-num">{{ pesos(c.saldoPendiente) }}</td>
                    <td>
                      <span
                        class="tc-pastilla"
                        [class.tc-ok]="c.estado === 'PAGADA'"
                        [class.tc-mal]="c.estado === 'VENCIDA'"
                      >
                        {{ estadosCuenta[c.estado] }}
                      </span>
                      @if (c.motivoAnulacion) {
                        <span class="block text-sm">Motivo: {{ c.motivoAnulacion }}</span>
                      }
                    </td>
                    <td>
                      <button
                        mat-icon-button
                        type="button"
                        [attr.aria-label]="'PDF de la cuenta ' + c.numero"
                        [matTooltip]="'PDF de la cuenta ' + c.numero"
                        (click)="pdfCuenta(c.id)"
                      >
                        <mat-icon>picture_as_pdf</mat-icon>
                      </button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <section aria-labelledby="pagos-titulo">
        <h2 id="pagos-titulo" class="mb-1 mt-4 text-lg">Mis pagos</h2>
        @if (pagos().length === 0) {
          <p>No has registrado pagos.</p>
        } @else {
          <tc-barra-tabla [tabla]="tablaPagos" etiqueta="Buscar por canal, estado o recibo" />
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="fecha" [tabla]="tablaPagos">Fecha</th>
                  <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaPagos">Valor</th>
                  <th scope="col" tcColumna="canal" [tabla]="tablaPagos">Canal</th>
                  <th scope="col" tcColumna="estado" [tabla]="tablaPagos">Estado</th>
                  <th scope="col" tcColumna="recibo" [tabla]="tablaPagos">Recibo</th>
                </tr>
              </thead>
              <tbody>
                @for (p of tablaPagos.filas(); track p.id) {
                  <tr>
                    <td>{{ p.fechaPago | date: 'dd/MM/yyyy' }}</td>
                    <td class="tc-num">{{ pesos(p.monto) }}</td>
                    <td>{{ canales[p.canal] }}</td>
                    <td>
                      <span
                        class="tc-pastilla"
                        [class.tc-ok]="p.estado === 'APROBADO'"
                        [class.tc-mal]="p.estado === 'RECHAZADO'"
                      >
                        {{ estadosPago[p.estado] }}
                      </span>
                      @if (p.motivoAnulacion) {
                        <span class="block text-sm">Motivo: {{ p.motivoAnulacion }}</span>
                      } @else if (p.observacionAdmin) {
                        <span class="block text-sm">{{ p.observacionAdmin }}</span>
                      }
                    </td>
                    <td>
                      @if (p.recibo) {
                        <button mat-button type="button" (click)="recibo(p.id)">
                          {{ p.recibo }}
                        </button>
                      }
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </section>

      <section aria-labelledby="certificados-titulo">
        <h2 id="certificados-titulo" class="mb-1 mt-4 text-lg">Certificados</h2>
        @if (certificados().length === 0) {
          <p>No has solicitado certificados.</p>
        } @else {
          <ul class="m-0 flex list-none flex-col gap-2 p-0">
            @for (c of certificados(); track c.id) {
              <li class="flex flex-wrap items-center gap-2">
                <span
                  >{{ tiposCertificado[c.tipo] }} · {{ c.solicitadoEn | date: 'dd/MM/yyyy' }}</span
                >
                <span
                  class="tc-pastilla"
                  [class.tc-ok]="c.estado === 'EMITIDO'"
                  [class.tc-mal]="c.estado === 'RECHAZADO' || c.estado === 'ANULADO'"
                >
                  {{ estadosCertificado[c.estado] }}
                </span>
                @if (c.estado === 'EMITIDO') {
                  <span class="text-sm"
                    >Vigente hasta {{ c.vigenteHasta | date: 'dd/MM/yyyy' }}</span
                  >
                  <button mat-button type="button" (click)="pdfCertificado(c.id)">Descargar</button>
                }
                @if (c.motivoRechazo || c.motivoAnulacion) {
                  <span class="text-sm">{{ c.motivoRechazo ?? c.motivoAnulacion }}</span>
                }
              </li>
            }
          </ul>
        }
      </section>
    }
  `,
})
export class MiCartera {
  private readonly api = inject(CarteraApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  /** Solo las unidades cuyas finanzas ve (el familiar sin permiso del titular, no). */
  protected readonly unidades = unidadesConFinanzas();
  protected readonly unidadId = signal<string | null>(null);
  protected readonly estado = signal<EstadoCuentaCartera | null>(null);
  protected readonly calendario = computed(() => {
    const e = this.estado();
    if (!e) return null;
    return calendarioCuota(e.diaEmision, e.diaLimitePago, e.cuentas, aFechaLocal(new Date()));
  });
  protected readonly medios = signal<MediosPagoCuota | null>(null);
  protected readonly pagos = signal<PagoCuota[]>([]);
  protected readonly certificados = signal<Certificado[]>([]);
  private readonly cuentas = computed<CuentaDeUnidad[]>(() => this.estado()?.cuentas ?? []);
  protected readonly tablaCuentas = new FiltroTabla<CuentaDeUnidad>(this.cuentas, [
    { clave: 'periodo', titulo: 'Periodo', valor: (c) => c.periodo },
    { clave: 'numero', titulo: 'Número', valor: (c) => c.numero, filtro: 'texto' },
    { clave: 'vence', titulo: 'Vence', valor: (c) => c.fechaVencimiento, filtro: 'ninguno' },
    { clave: 'capital', titulo: 'Capital', valor: (c) => c.valorCapital, filtro: 'ninguno' },
    {
      clave: 'intereses',
      titulo: 'Intereses',
      valor: (c) => c.valorInteresMora,
      filtro: 'ninguno',
    },
    { clave: 'saldo', titulo: 'Saldo', valor: (c) => c.saldoPendiente, filtro: 'ninguno' },
    { clave: 'estado', titulo: 'Estado', valor: (c) => NOMBRE_ESTADO_CUENTA[c.estado] },
  ]);
  protected readonly tablaPagos = new FiltroTabla<PagoCuota>(
    this.pagos,
    [
      { clave: 'fecha', titulo: 'Fecha', valor: (p) => p.fechaPago, filtro: 'ninguno' },
      { clave: 'valor', titulo: 'Valor', valor: (p) => p.monto, filtro: 'ninguno' },
      { clave: 'canal', titulo: 'Canal', valor: (p) => NOMBRE_CANAL[p.canal] },
      { clave: 'estado', titulo: 'Estado', valor: (p) => NOMBRE_ESTADO_PAGO[p.estado] },
      { clave: 'recibo', titulo: 'Recibo', valor: (p) => p.recibo ?? '', filtro: 'texto' },
    ],
    (p) => p.observacionAdmin ?? '',
  );
  protected readonly cargando = signal(false);
  /** La persona no ve las finanzas de la unidad elegida (familiar sin permiso del titular). */
  protected readonly sinAcceso = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly pesos = formatearPesos;
  protected readonly estadosCuenta = NOMBRE_ESTADO_CUENTA;
  protected readonly estadosPago = NOMBRE_ESTADO_PAGO;
  protected readonly canales = NOMBRE_CANAL;
  protected readonly tiposCertificado = NOMBRE_TIPO_CERTIFICADO;
  protected readonly estadosCertificado = NOMBRE_ESTADO_CERTIFICADO;

  constructor() {
    effect(() => {
      const unidades = this.unidades();
      if (!this.unidadId() && unidades.length > 0) this.unidadId.set(unidades[0].id);
    });
    effect(() => {
      const unidad = this.unidadId();
      if (unidad) void this.cargar(unidad);
    });
  }

  private async cargar(unidadId: string): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const [estado, medios, pagos, certificados] = await Promise.all([
        this.api.estadoCuenta(unidadId),
        this.api.mediosPago(),
        this.api.pagos({ unidadId }),
        this.api.certificados(null),
      ]);
      this.estado.set(estado);
      this.medios.set(medios);
      this.pagos.set(pagos);
      this.certificados.set(certificados.filter((c) => c.unidadId === unidadId));
      this.sinAcceso.set(false);
    } catch (e) {
      this.estado.set(null);
      this.pagos.set([]);
      this.certificados.set([]);
      // El familiar a quien el titular no le habilitó las finanzas recibe 404 (o 403): no es
      // una falla, es que esa cartera no es para él.
      if (e instanceof ErrorApi && (e.estado === 404 || e.estado === 403)) this.sinAcceso.set(true);
      else this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async pagar(estado: EstadoCuentaCartera, medios: MediosPagoCuota): Promise<void> {
    if (await pagarCuota(this.dialogo, { estado, medios })) {
      this.aviso.open(
        'Pago registrado. La administración lo revisa y te envía el recibo.',
        'Cerrar',
        { duration: 6000 },
      );
      await this.cargar(estado.unidadId);
    }
  }

  /** Ya hay una solicitud de este tipo esperando a la administración. */
  protected enTramite(tipo: TipoCertificado): boolean {
    return this.certificados().some((c) => c.tipo === tipo && c.estado === 'SOLICITADO');
  }

  protected async solicitar(tipo: TipoCertificado): Promise<void> {
    const unidad = this.unidadId();
    if (!unidad) return;
    await this.accion(async () => {
      await this.api.solicitarCertificado(unidad, tipo);
      this.aviso.open('Solicitud enviada a la administración.', 'Cerrar', { duration: 5000 });
      await this.cargar(unidad);
    });
  }

  protected pdfCuenta(id: string): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.pdfCuenta(id)));
  }

  protected recibo(id: string): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.recibo(id)));
  }

  protected pdfCertificado(id: string): Promise<void> {
    return this.accion(() => abrirDescarga(() => this.api.pdfCertificado(id)));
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
