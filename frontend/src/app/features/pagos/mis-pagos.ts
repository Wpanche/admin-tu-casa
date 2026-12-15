import { DatePipe, NgTemplateOutlet } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import { CarteraApi } from '../../core/api/cartera-api';
import { ComunidadApi } from '../../core/api/comunidad-api';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import {
  type Cobro,
  ErrorApi,
  type EstadoCuentaCartera,
  type MediosPagoCuota,
  type PagoCuota,
  type Reserva,
} from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_RESERVA } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { AvisoDiaPago, calendarioCuota } from '../cartera/calendario-cuota';
import { pesos } from '../../shared/formato';
import { pagarCuota } from '../cartera/dialogo-pago-cuota';
import { NOMBRE_ESTADO_PAGO } from '../cartera/formato-cartera';
import { confirmarPago } from '../parqueaderos/residente-dialogo-pago';
import { NOMBRE_ESTADO_COBRO } from '../parqueaderos/residente-formato';
import { pagarReserva } from '../reservas/dialogo-pago-reserva';
import { unidadesHabitadas, unidadesPropias } from '../visitas/unidades-propias';

type Tipo = 'ADMINISTRACION' | 'ALQUILER' | 'PARQUEADERO';

/** Lo que se puede hacer desde la fila. */
type Accion =
  | { readonly tipo: 'PAGAR_CUOTA'; readonly estado: EstadoCuentaCartera }
  | { readonly tipo: 'PAGAR_RESERVA'; readonly reserva: Reserva }
  | { readonly tipo: 'PAGAR_PARQUEADERO'; readonly cobro: Cobro }
  | { readonly tipo: 'VER_COMPROBANTE_RESERVA'; readonly reserva: Reserva }
  | { readonly tipo: 'VER_RECIBO'; readonly pago: PagoCuota }
  | { readonly tipo: 'VER_COMPROBANTE_PARQUEADERO'; readonly cobro: Cobro };

interface Movimiento {
  readonly clave: string;
  readonly tipo: Tipo;
  readonly concepto: string;
  readonly detalle: string;
  /** Fecha para ordenar y mostrar (`YYYY-MM-DD` o fecha y hora ISO). */
  readonly fecha: string;
  readonly rotuloFecha: string;
  readonly valor: number;
  readonly estado: string;
  readonly clase: string;
  /** Aviso para la persona (motivo de un rechazo, qué falta para poder pagar). */
  readonly nota?: string | null;
  /** La nota es un problema por resolver (pago devuelto o rechazado), no solo un aviso. */
  readonly notaProblema?: boolean;
  /** Si suma a lo pagado en el resumen. */
  readonly pagado?: boolean;
  readonly accion?: Accion;
}

interface CarteraUnidad {
  readonly estado: EstadoCuentaCartera;
  readonly pagos: PagoCuota[];
}

const NOMBRE_TIPO: Record<Tipo, string> = {
  ADMINISTRACION: 'Administración',
  ALQUILER: 'Zonas comunes',
  PARQUEADERO: 'Parqueadero de visitantes',
};

const ICONO_TIPO: Record<Tipo, string> = {
  ADMINISTRACION: 'account_balance_wallet',
  ALQUILER: 'event_available',
  PARQUEADERO: 'local_parking',
};

const TEXTO_ACCION: Record<Accion['tipo'], string> = {
  PAGAR_CUOTA: 'Pagar',
  PAGAR_RESERVA: 'Pagar',
  PAGAR_PARQUEADERO: 'Pagar',
  VER_COMPROBANTE_RESERVA: 'Comprobante',
  VER_RECIBO: 'Recibo',
  VER_COMPROBANTE_PARQUEADERO: 'Comprobante',
};

/**
 * Residentes y propietarios: en un solo lugar lo que deben (administración, alquiler de zonas
 * comunes y parqueadero de sus visitantes), lo que está esperando verificación y lo que ya
 * pagaron en el último año, con el botón para pagar cada cosa.
 */
@Component({
  selector: 'tc-mis-pagos',
  imports: [
    AvisoDiaPago,
    DatePipe,
    MatButtonModule,
    MatButtonToggleModule,
    MatIconModule,
    MatProgressBarModule,
    NgTemplateOutlet,
    RouterLink,
  ],
  template: `
    <header class="tc-encabezado">
      <div class="tc-encabezado-texto">
        <h1 class="tc-titulo-pagina">Mis pagos</h1>
        <p class="tc-lema">
          Lo que tienes pendiente y lo que ya pagaste: administración, zonas comunes y parqueadero
          de tus visitantes.
        </p>
      </div>
    </header>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (cargado()) {
      <dl class="tc-kpis" aria-label="Resumen de mis pagos">
        <div class="tc-kpi">
          <dt>Por pagar</dt>
          <dd class="tc-valor">{{ pesos(totalPorPagar()) }}</dd>
        </div>
        <div class="tc-kpi">
          <dt>En verificación</dt>
          <dd>{{ enVerificacion().length }}</dd>
        </div>
        <div class="tc-kpi">
          <dt>Pagado en el último año</dt>
          <dd class="tc-valor">{{ pesos(totalPagado()) }}</dd>
        </div>
      </dl>

      @if (calendario(); as c) {
        <tc-aviso-dia-pago [calendario]="c" />
      }

      <section aria-labelledby="por-pagar" class="tc-panel">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>payments</mat-icon></span>
          <h2 id="por-pagar">Por pagar</h2>
        </div>
        @if (porPagar().length === 0) {
          <p class="tc-nota">Estás al día: no tienes pagos pendientes.</p>
        } @else {
          <ul class="tc-movimientos">
            @for (m of porPagar(); track m.clave) {
              <ng-container
                [ngTemplateOutlet]="fila"
                [ngTemplateOutletContext]="{ $implicit: m }"
              />
            }
          </ul>
        }
      </section>

      @if (enVerificacion().length > 0) {
        <section aria-labelledby="en-verificacion" class="tc-panel">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"
              ><mat-icon>hourglass_top</mat-icon></span
            >
            <h2 id="en-verificacion">En verificación</h2>
          </div>
          <p class="tc-secundario">
            Ya enviaste el pago; la administración lo revisa y te avisa cuando quede confirmado.
          </p>
          <ul class="tc-movimientos">
            @for (m of enVerificacion(); track m.clave) {
              <ng-container
                [ngTemplateOutlet]="fila"
                [ngTemplateOutletContext]="{ $implicit: m }"
              />
            }
          </ul>
        </section>
      }

      <section aria-labelledby="historial" class="tc-panel">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>history</mat-icon></span>
          <h2 id="historial">Historial del último año</h2>
        </div>
        <mat-button-toggle-group
          aria-label="Filtrar el historial"
          [value]="filtro()"
          (change)="filtro.set($event.value)"
          hideSingleSelectionIndicator
        >
          <mat-button-toggle value="TODOS">Todos</mat-button-toggle>
          @for (t of tipos; track t) {
            <mat-button-toggle [value]="t">{{ nombreTipo[t] }}</mat-button-toggle>
          }
        </mat-button-toggle-group>
        @if (historialFiltrado().length === 0) {
          <p class="tc-nota">No hay pagos registrados en este periodo.</p>
        } @else {
          <ul class="tc-movimientos">
            @for (m of historialFiltrado(); track m.clave) {
              <ng-container
                [ngTemplateOutlet]="fila"
                [ngTemplateOutletContext]="{ $implicit: m }"
              />
            }
          </ul>
        }
      </section>

      <p class="tc-secundario">
        ¿Necesitas las cuentas de cobro o un paz y salvo? Están en
        <a routerLink="/cartera">Mi estado de cuenta</a>.
      </p>
    }

    <ng-template #fila let-m>
      <li class="tc-movimiento">
        <span class="tc-movimiento-icono" aria-hidden="true">
          <mat-icon>{{ icono(m) }}</mat-icon>
        </span>
        <div class="tc-movimiento-texto">
          <p class="tc-movimiento-concepto">{{ m.concepto }}</p>
          <p class="tc-secundario">
            {{ m.detalle }} · {{ m.rotuloFecha }}
            {{ m.fecha | date: (m.fecha.length > 10 ? 'd MMM y, h:mm a' : 'd MMM y') }}
          </p>
          @if (m.nota) {
            <p class="tc-movimiento-nota" [class.tc-movimiento-problema]="m.notaProblema">
              {{ m.nota }}
            </p>
          }
        </div>
        <div class="tc-movimiento-cierre">
          <span class="tc-valor tc-movimiento-valor">{{ pesos(m.valor) }}</span>
          <span [class]="m.clase">{{ m.estado }}</span>
          @if (m.accion; as a) {
            @if (esPago(a)) {
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="ejecutar(a)">
                <mat-icon>payments</mat-icon> {{ texto(a) }}
              </button>
            } @else {
              <button mat-button type="button" [disabled]="ocupado()" (click)="ejecutar(a)">
                <mat-icon>receipt_long</mat-icon> {{ texto(a) }}
              </button>
            }
          }
        </div>
      </li>
    </ng-template>
  `,
  styles: `
    .tc-movimientos {
      display: grid;
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-movimiento {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 1rem;
      align-items: center;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
    }
    .tc-movimiento-icono {
      display: grid;
      place-items: center;
      width: 2.5rem;
      height: 2.5rem;
      border-radius: 50%;
      background: var(--mat-sys-surface-container-high);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-movimiento-texto {
      flex: 1 1 16rem;
      min-width: 0;
      p {
        margin: 0;
      }
    }
    .tc-movimiento-concepto {
      font: var(--mat-sys-title-small);
      overflow-wrap: break-word;
    }
    .tc-movimiento-nota {
      margin-top: 0.25rem !important;
      color: var(--mat-sys-on-surface-variant);
      font: var(--mat-sys-body-medium);
    }
    .tc-movimiento-problema {
      color: var(--mat-sys-error);
    }
    .tc-movimiento-cierre {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem 0.75rem;
      align-items: center;
      justify-content: flex-end;
      margin-left: auto;
    }
    .tc-movimiento-valor {
      font: var(--mat-sys-title-medium);
      font-weight: 700;
    }
    .tc-valor {
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }
    mat-button-toggle-group {
      flex-wrap: wrap;
      margin-bottom: 1rem;
    }
  `,
})
export class MisPagos {
  private readonly cartera = inject(CarteraApi);
  private readonly comunidad = inject(ComunidadApi);
  private readonly parqueaderos = inject(ParqueaderosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly router = inject(Router);
  private readonly unidades = unidadesPropias();
  private readonly habitadas = unidadesHabitadas();

  protected readonly pesos = pesos;
  protected readonly tipos: readonly Tipo[] = ['ADMINISTRACION', 'ALQUILER', 'PARQUEADERO'];
  protected readonly nombreTipo = NOMBRE_TIPO;

  protected readonly cargando = signal(false);
  protected readonly cargado = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly filtro = signal<Tipo | 'TODOS'>('TODOS');

  private readonly carteras = signal<CarteraUnidad[]>([]);
  private readonly medios = signal<MediosPagoCuota | null>(null);
  private readonly alquileres = signal<Reserva[]>([]);
  private readonly cobros = signal<Cobro[]>([]);
  private readonly hoy = aFechaLocal(new Date());

  private readonly movimientos = computed<{
    porPagar: Movimiento[];
    enVerificacion: Movimiento[];
    historial: Movimiento[];
  }>(() => {
    const porPagar: Movimiento[] = [];
    const enVerificacion: Movimiento[] = [];
    const historial: Movimiento[] = [];
    const medios = this.medios();
    for (const { estado, pagos } of this.carteras()) {
      this.cuota(estado, pagos, medios, porPagar);
      for (const p of pagos) this.pagoCuota(p, enVerificacion, historial);
    }
    for (const r of this.alquileres()) this.alquiler(r, porPagar, enVerificacion, historial);
    for (const c of this.cobros()) this.parqueadero(c, porPagar, historial);
    const recientes = (a: Movimiento, b: Movimiento) => b.fecha.localeCompare(a.fecha);
    const proximos = (a: Movimiento, b: Movimiento) => a.fecha.localeCompare(b.fecha);
    return {
      porPagar: porPagar.sort(proximos),
      enVerificacion: enVerificacion.sort(recientes),
      historial: historial.sort(recientes),
    };
  });

  /** Fecha de pago de la administración; el calendario es el mismo para todo el conjunto. */
  protected readonly calendario = computed(() => {
    const carteras = this.carteras();
    if (carteras.length === 0) return null;
    const { diaEmision, diaLimitePago } = carteras[0].estado;
    const cuentas = carteras.flatMap((c) => c.estado.cuentas);
    return calendarioCuota(diaEmision, diaLimitePago, cuentas, this.hoy);
  });
  protected readonly porPagar = computed(() => this.movimientos().porPagar);
  protected readonly enVerificacion = computed(() => this.movimientos().enVerificacion);
  protected readonly historialFiltrado = computed(() => {
    const filtro = this.filtro();
    const historial = this.movimientos().historial;
    return filtro === 'TODOS' ? historial : historial.filter((m) => m.tipo === filtro);
  });
  /** Solo lo que ya se puede pagar: una reserva por aprobar todavía no se cobra. */
  protected readonly totalPorPagar = computed(() =>
    this.porPagar()
      .filter((m) => m.accion !== undefined)
      .reduce((total, m) => total + m.valor, 0),
  );
  protected readonly totalPagado = computed(() =>
    this.movimientos()
      .historial.filter((m) => m.pagado)
      .reduce((total, m) => total + m.valor, 0),
  );

  constructor() {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const [carteras, medios, alquileres, cobros] = await Promise.all([
        Promise.all(this.unidades().map((u) => this.carteraDe(u.id))),
        this.cartera.mediosPago().catch(() => null),
        this.comunidad.alquileres(),
        this.habitadas().length > 0
          ? this.parqueaderos.cobrosDeMisVisitantes()
          : Promise.resolve<Cobro[]>([]),
      ]);
      this.carteras.set(carteras.filter((c): c is CarteraUnidad => c !== null));
      this.medios.set(medios);
      this.alquileres.set(alquileres);
      this.cobros.set(cobros);
      this.cargado.set(true);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Cartera de la unidad, o `null` si la persona no ve sus finanzas (familiar sin permiso). */
  private async carteraDe(unidadId: string): Promise<CarteraUnidad | null> {
    try {
      const [estado, pagos] = await Promise.all([
        this.cartera.estadoCuenta(unidadId),
        this.cartera.pagos({ unidadId }),
      ]);
      return { estado, pagos };
    } catch (e) {
      if (e instanceof ErrorApi && (e.estado === 404 || e.estado === 403)) return null;
      throw e;
    }
  }

  private cuota(
    estado: EstadoCuentaCartera,
    pagos: PagoCuota[],
    medios: MediosPagoCuota | null,
    porPagar: Movimiento[],
  ): void {
    if (estado.saldoPendiente <= 0) return;
    const pendientes = estado.cuentas.filter((c) => c.saldoPendiente > 0);
    const vence = pendientes.map((c) => c.fechaVencimiento).sort()[0] ?? this.hoy;
    const enRevision = pagos.some(
      (p) => p.estado === 'EN_REVISION' || p.estado === 'PENDIENTE_PASARELA',
    );
    const cuentas =
      pendientes.length === 1 ? '1 cuenta de cobro' : `${pendientes.length} cuentas de cobro`;
    porPagar.push({
      clave: `cuota-${estado.unidadId}`,
      tipo: 'ADMINISTRACION',
      concepto: `Administración · ${estado.unidadEtiqueta}`,
      detalle: cuentas,
      fecha: vence,
      rotuloFecha: 'vence',
      valor: estado.saldoPendiente,
      estado: estado.saldoVencido > 0 ? 'Vencida' : 'Por pagar',
      clase: estado.saldoVencido > 0 ? 'tc-pastilla tc-mal' : 'tc-pastilla tc-espera',
      nota: enRevision
        ? 'Tienes un pago en revisión: espera la respuesta antes de pagar otra vez.'
        : null,
      accion: medios ? { tipo: 'PAGAR_CUOTA', estado } : undefined,
    });
  }

  private pagoCuota(p: PagoCuota, enVerificacion: Movimiento[], historial: Movimiento[]): void {
    const base = {
      clave: `pago-${p.id}`,
      tipo: 'ADMINISTRACION' as const,
      concepto: `Pago de administración · ${p.unidadEtiqueta}`,
      detalle: p.referencia ? `Referencia ${p.referencia}` : 'Pago de la cuota',
      fecha: p.fechaPago,
      rotuloFecha: 'pagado el',
      valor: p.monto,
      estado: NOMBRE_ESTADO_PAGO[p.estado],
    };
    if (p.estado === 'EN_REVISION' || p.estado === 'PENDIENTE_PASARELA') {
      enVerificacion.push({ ...base, clase: 'tc-pastilla tc-info' });
    } else if (p.estado === 'APROBADO') {
      historial.push({
        ...base,
        clase: 'tc-pastilla tc-ok',
        pagado: true,
        accion: p.recibo ? { tipo: 'VER_RECIBO', pago: p } : undefined,
      });
    } else if (p.estado === 'ANULADO' && p.anuladoEn) {
      // Anulado después de aprobarse: el recibo sigue disponible, marcado como anulado.
      historial.push({
        ...base,
        clase: 'tc-pastilla',
        nota: p.motivoAnulacion ? `Anulado: ${p.motivoAnulacion}` : null,
        notaProblema: true,
        accion: p.recibo ? { tipo: 'VER_RECIBO', pago: p } : undefined,
      });
    } else if (p.estado === 'RECHAZADO') {
      historial.push({
        ...base,
        clase: 'tc-pastilla tc-mal',
        nota: p.observacionAdmin,
        notaProblema: true,
      });
    }
  }

  private alquiler(
    r: Reserva,
    porPagar: Movimiento[],
    enVerificacion: Movimiento[],
    historial: Movimiento[],
  ): void {
    const base = {
      clave: `reserva-${r.id}`,
      tipo: 'ALQUILER' as const,
      concepto: `Alquiler · ${r.zonaNombre}`,
      detalle: `${r.unidadEtiqueta} · ${r.horaInicio.slice(0, 5)}–${r.horaFin.slice(0, 5)}`,
      fecha: r.fecha,
      rotuloFecha: 'uso el',
      valor: r.valor,
    };
    const vigente = r.fecha >= this.hoy;
    if (r.estado === 'PENDIENTE_PAGO' && vigente) {
      porPagar.push({
        ...base,
        estado: NOMBRE_ESTADO_RESERVA.PENDIENTE_PAGO,
        clase: 'tc-pastilla tc-espera',
        nota: null,
        detalle: `${base.detalle} · la administración la aprueba antes del pago`,
      });
    } else if (r.estado === 'APROBADA' && r.pagoReportadoEn) {
      enVerificacion.push({
        ...base,
        estado: 'Pago por verificar',
        clase: 'tc-pastilla tc-info',
        accion: { tipo: 'VER_COMPROBANTE_RESERVA', reserva: r },
      });
    } else if (r.estado === 'APROBADA' && vigente) {
      const habita = this.habitadas().some((u) => u.id === r.unidadId);
      porPagar.push({
        ...base,
        estado: NOMBRE_ESTADO_RESERVA.APROBADA,
        clase: 'tc-pastilla tc-espera',
        nota: r.pagoDevueltoMotivo ? `Pago no verificado: ${r.pagoDevueltoMotivo}` : null,
        notaProblema: true,
        accion: habita ? { tipo: 'PAGAR_RESERVA', reserva: r } : undefined,
      });
    } else if (r.pagadaEn) {
      historial.push({
        ...base,
        fecha: r.pagadaEn,
        rotuloFecha: 'pagado el',
        detalle: `${base.detalle} · uso el ${r.fecha.split('-').reverse().join('/')}`,
        estado: r.estado === 'CONFIRMADA' ? 'Pagada' : NOMBRE_ESTADO_RESERVA[r.estado],
        clase: r.estado === 'CONFIRMADA' ? 'tc-pastilla tc-ok' : 'tc-pastilla',
        // Una reserva cancelada después de pagada tiene su devolución: no suma a lo pagado.
        pagado: r.estado === 'CONFIRMADA',
      });
    }
  }

  private parqueadero(c: Cobro, porPagar: Movimiento[], historial: Movimiento[]): void {
    const base = {
      clave: `cobro-${c.id}`,
      tipo: 'PARQUEADERO' as const,
      concepto: `Parqueadero · visitante ${c.placa ?? ''}`.trim(),
      detalle: `${c.unidadEtiqueta} · celda ${c.parqueaderoCodigo}`,
      fecha: c.salida,
      rotuloFecha: 'salida',
      valor: c.valorFinal,
      estado: NOMBRE_ESTADO_COBRO[c.estado],
    };
    if (c.estado === 'PENDIENTE') {
      porPagar.push({
        ...base,
        clase: 'tc-pastilla tc-espera',
        accion: { tipo: 'PAGAR_PARQUEADERO', cobro: c },
      });
      return;
    }
    historial.push({
      ...base,
      estado: c.estado === 'CARGADO_A_UNIDAD' ? 'Cargado a la administración' : base.estado,
      clase: c.estado === 'PAGADO' ? 'tc-pastilla tc-ok' : 'tc-pastilla',
      pagado: c.estado === 'PAGADO',
      accion: { tipo: 'VER_COMPROBANTE_PARQUEADERO', cobro: c },
    });
  }

  protected icono(m: Movimiento): string {
    return ICONO_TIPO[m.tipo];
  }

  protected texto(a: Accion): string {
    return TEXTO_ACCION[a.tipo];
  }

  protected esPago(a: Accion): boolean {
    return a.tipo.startsWith('PAGAR_');
  }

  protected async ejecutar(a: Accion): Promise<void> {
    this.ocupado.set(true);
    this.error.set(null);
    try {
      switch (a.tipo) {
        case 'PAGAR_CUOTA': {
          const medios = this.medios();
          if (medios && (await pagarCuota(this.dialogo, { estado: a.estado, medios }))) {
            this.avisar('Pago registrado. La administración lo revisa y te envía el recibo.');
            await this.cargar();
          }
          break;
        }
        case 'PAGAR_RESERVA':
          if (await pagarReserva(this.dialogo, this.comunidad, a.reserva)) {
            this.avisar(
              'Comprobante enviado. Te avisaremos cuando la administración lo verifique.',
            );
            await this.cargar();
          }
          break;
        case 'PAGAR_PARQUEADERO':
          if (await confirmarPago(this.dialogo, a.cobro)) {
            const enlace = await this.parqueaderos.enlaceDePago(a.cobro.id);
            window.location.assign(enlace.url);
          }
          break;
        case 'VER_COMPROBANTE_RESERVA':
          await abrirDescarga(
            async () => (await this.comunidad.comprobantePagoReserva(a.reserva.id)).url,
          );
          break;
        case 'VER_RECIBO':
          await abrirDescarga(() => this.cartera.recibo(a.pago.id));
          break;
        case 'VER_COMPROBANTE_PARQUEADERO':
          await this.router.navigate(['/comprobante', a.cobro.tokenComprobante]);
          break;
      }
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  private avisar(texto: string): void {
    this.avisos.open(texto, 'Cerrar', { duration: 6000 });
  }
}
