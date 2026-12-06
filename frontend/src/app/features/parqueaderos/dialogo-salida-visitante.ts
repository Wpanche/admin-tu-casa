import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { QRCodeComponent } from 'angularx-qrcode';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type {
  EnlacePago,
  LlaveConjunto,
  MetodoCobroParqueadero,
  Pago,
  SalidaParqueadero,
} from '../../core/api/tipos';
import { ErrorApi } from '../../core/api/tipos';
import { EventosService } from '../../core/tiempo-real/eventos.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { duracion, NOMBRE_ESTADO_PAGO, NOMBRE_METODO_PAGO, pesos, urlComprobante } from './estado-celda';

export interface DatosSalidaVisitante {
  readonly ocupacionId: string;
  readonly celdaCodigo: string;
}

type Opcion = MetodoCobroParqueadero;
type CanalWompi = 'NEQUI' | 'QR';

const NOMBRE_OPCION: Record<Opcion, string> = {
  EFECTIVO: 'Efectivo',
  WOMPI: 'Nequi o pago en línea',
  LLAVE_BRE_B: 'Llave Bre-B',
  CARGO_A_UNIDAD: 'Cargar a la unidad',
};

const ICONO_OPCION: Record<Opcion, string> = {
  EFECTIVO: 'payments',
  WOMPI: 'qr_code_2',
  LLAVE_BRE_B: 'account_balance',
  CARGO_A_UNIDAD: 'receipt_long',
};

const CONSULTA_PAGO_MS = 5000;
const CELULAR = /^3\d{9}$/;

/**
 * Salida del vehículo de un visitante: liquida en el servidor y, si hay saldo, cobra con los
 * métodos que el conjunto permite. Termina mostrando el QR del comprobante.
 */
@Component({
  selector: 'tc-dialogo-salida-visitante',
  imports: [
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatButtonToggleModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    QRCodeComponent,
  ],
  template: `
    <h2 mat-dialog-title>Salida · celda {{ datos.celdaCodigo }}</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      @if (ocupado()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      @if (salida(); as s) {
        <p class="m-0">
          Visitante de <strong>{{ s.ocupacion.unidadEtiqueta }}</strong>
          @if (s.ocupacion.placa) {
            · <span class="font-mono">{{ s.ocupacion.placa }}</span>
          }
        </p>

        @if (s.cerrada) {
          <div class="tc-aviso flex items-center gap-2" role="status">
            <mat-icon aria-hidden="true">check_circle</mat-icon>
            <span class="text-lg">Salida registrada. El visitante puede retirar el vehículo.</span>
          </div>
          @if (s.cobro; as c) {
            <p class="m-0">
              {{ estadoCobro[c.estado] }} · {{ pesos(c.valorFinal) }}
              @if (c.motivoExoneracion) {
                <span class="block text-sm">Motivo: {{ c.motivoExoneracion }}</span>
              }
            </p>
            @for (p of s.pagos; track p.id) {
              <p class="m-0 text-sm">{{ metodosPago[p.metodo] }} · {{ pesos(p.monto) }} · {{ estadosPago[p.estado] }}</p>
            }
            @if (pagoPorConciliar()) {
              <p class="m-0 text-sm">La transferencia queda por conciliar con el extracto bancario.</p>
            }
            <div class="flex flex-col items-center gap-1">
              <qrcode
                role="img"
                aria-label="Código QR del comprobante"
                [qrdata]="comprobante()"
                [width]="200"
                [margin]="2"
                errorCorrectionLevel="M"
                elementType="canvas"
                ariaLabel="Código QR del comprobante"
              />
              <p class="m-0 text-center text-sm">El visitante puede escanear el código para ver su comprobante {{ c.consecutivo }}.</p>
              <a class="break-all text-sm underline" [href]="comprobante()" target="_blank" rel="noopener">{{ comprobante() }}</a>
            </div>
          }
        } @else if (s.cobro; as c) {
          @if (c.complementaCobroId) {
            <p class="m-0 text-sm" role="note">
              El anfitrión ya pagó el tiempo anterior desde su app. Falta la diferencia por el tiempo adicional.
            </p>
          }
          <dl class="m-0 grid grid-cols-2 gap-x-4 gap-y-1">
            <dt>{{ c.complementaCobroId ? 'Desde' : 'Entrada' }}</dt>
            <dd class="m-0 text-right">{{ c.entrada | date: 'HH:mm' }}</dd>
            <dt>{{ c.complementaCobroId ? 'Tiempo adicional' : 'Tiempo total' }}</dt>
            <dd class="m-0 text-right">{{ duracion(c.minutosTotales) }}</dd>
            <dt>Minutos gratis</dt>
            <dd class="m-0 text-right">{{ c.minutosGratis }} min</dd>
            <dt>Minutos cobrados</dt>
            <dd class="m-0 text-right">{{ c.minutosCobrados }} min</dd>
            <dt class="text-lg font-medium">Total a pagar</dt>
            <dd class="m-0 text-right text-3xl font-bold" aria-live="polite">{{ pesos(c.valorFinal) }}</dd>
          </dl>

          @if (!pago()) {
            <div class="flex flex-wrap gap-2" role="group" aria-label="Forma de pago">
              @for (m of s.metodos; track m) {
                <button
                  type="button"
                  class="!h-14"
                  [class.!border-2]="opcion() === m"
                  [class.!border-[var(--mat-sys-primary)]]="opcion() === m"
                  mat-stroked-button
                  [attr.aria-pressed]="opcion() === m"
                  [disabled]="ocupado()"
                  (click)="elegir(m)"
                >
                  <mat-icon>{{ iconos[m] }}</mat-icon> {{ opciones[m] }}
                </button>
              }
              <button mat-button type="button" class="!h-14" [disabled]="ocupado()" (click)="exonerar()">
                <mat-icon>money_off</mat-icon> Exonerar
              </button>
            </div>
          }

          @switch (opcion()) {
            @case ('EFECTIVO') {
              <div class="flex flex-col gap-2">
                <p class="m-0">Recibe {{ pesos(c.valorFinal) }} en efectivo. Quedará en tu turno de caja.</p>
                @if (turnoCerrado()) {
                  <p class="tc-alerta m-0" role="alert">
                    Tu turno de caja está cerrado. <a routerLink="/caja" mat-dialog-close class="underline">Abre el turno en Caja</a>
                    y vuelve a registrar la salida.
                  </p>
                }
                <button mat-flat-button type="button" class="!h-14 self-start" [disabled]="ocupado()" (click)="efectivo()">
                  Recibí {{ pesos(c.valorFinal) }}
                </button>
              </div>
            }
            @case ('WOMPI') {
              @if (pago(); as p) {
                <div class="flex flex-col items-center gap-2" aria-live="polite">
                  @if (enlace(); as e) {
                    <qrcode
                      role="img"
                      aria-label="Código QR para pagar en línea"
                      [qrdata]="e.url"
                      [width]="240"
                      [margin]="2"
                      errorCorrectionLevel="M"
                      elementType="canvas"
                      ariaLabel="Código QR para pagar en línea"
                    />
                    <p class="m-0 text-center">El visitante escanea el código y paga con su medio preferido.</p>
                    <p class="m-0 text-sm">El enlace vence a las {{ e.expira | date: 'HH:mm' }}.</p>
                  } @else {
                    <p class="m-0 text-center">Se envió la solicitud de pago a Nequi. El visitante debe aceptarla en su app.</p>
                  }
                  <p class="m-0">
                    Estado: <strong>{{ estadosPago[p.estado] }}</strong>
                    @if (p.estado === 'PENDIENTE') {
                      <span class="text-sm">(se verifica cada 5 segundos)</span>
                    }
                  </p>
                  <div class="flex flex-wrap gap-2">
                    <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="verificar()">Verificar ahora</button>
                    <button mat-button type="button" [disabled]="ocupado()" (click)="cancelarPago()">Usar otro método</button>
                  </div>
                </div>
              } @else {
                <div class="flex flex-col gap-2">
                  <mat-button-toggle-group [value]="canal()" (change)="canal.set($event.value)" aria-label="Canal de pago" class="self-start">
                    <mat-button-toggle value="NEQUI">Nequi</mat-button-toggle>
                    <mat-button-toggle value="QR">Código QR</mat-button-toggle>
                  </mat-button-toggle-group>
                  @if (canal() === 'NEQUI') {
                    <div class="flex flex-wrap items-center gap-2">
                      <mat-form-field subscriptSizing="dynamic" class="min-w-56 flex-1">
                        <mat-label>Celular Nequi del visitante</mat-label>
                        <input
                          matInput
                          type="tel"
                          inputmode="numeric"
                          autocomplete="off"
                          maxlength="10"
                          [ngModel]="celular()"
                          (ngModelChange)="celular.set($event)"
                        />
                        <mat-hint>10 dígitos, empieza por 3.</mat-hint>
                      </mat-form-field>
                      <button mat-flat-button type="button" class="!h-14" [disabled]="!celularValido() || ocupado()" (click)="nequi()">
                        Enviar cobro
                      </button>
                    </div>
                  } @else {
                    <button mat-flat-button type="button" class="!h-14 self-start" [disabled]="ocupado()" (click)="qr()">
                      Mostrar código QR de pago
                    </button>
                  }
                </div>
              }
            }
            @case ('LLAVE_BRE_B') {
              <div class="flex flex-col gap-2">
                @if (llave(); as l) {
                  <div class="tc-aviso">
                    <p class="m-0 text-sm">Transfiere {{ pesos(c.valorFinal) }} a la llave</p>
                    <p class="m-0 break-all font-mono text-2xl">{{ l.llave }}</p>
                    @if (l.titular) {
                      <p class="m-0 text-sm">Titular: {{ l.titular }}</p>
                    }
                    @if (l.banco) {
                      <p class="m-0 text-sm">Banco: {{ l.banco }}</p>
                    }
                  </div>
                  <div class="flex flex-wrap items-center gap-2">
                    <mat-form-field subscriptSizing="dynamic" class="min-w-56 flex-1">
                      <mat-label>Referencia de la transferencia</mat-label>
                      <input matInput autocomplete="off" maxlength="100" [ngModel]="referencia()" (ngModelChange)="referencia.set($event)" />
                      <mat-hint>El pago queda "por conciliar" hasta que la administración lo vea en el extracto.</mat-hint>
                    </mat-form-field>
                    <button mat-flat-button type="button" class="!h-14" [disabled]="!referencia().trim() || ocupado()" (click)="conLlave()">
                      Registrar transferencia
                    </button>
                  </div>
                }
              </div>
            }
            @case ('CARGO_A_UNIDAD') {
              <div class="flex flex-col gap-2">
                <p class="m-0">
                  Se sumarán {{ pesos(c.valorFinal) }} a la próxima cuenta de cobro de {{ c.unidadEtiqueta }} y se avisará a sus residentes.
                </p>
                <button mat-flat-button type="button" class="!h-14 self-start" [disabled]="ocupado()" (click)="cargar()">
                  Confirmar cargo a {{ c.unidadEtiqueta }}
                </button>
              </div>
            }
          }
        }
      } @else if (!ocupado() && error()) {
        <button mat-stroked-button type="button" class="self-start" (click)="iniciar()">Reintentar</button>
      }
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" (click)="cerrar()">{{ salida()?.cerrada ? 'Listo' : 'Cerrar' }}</button>
    </mat-dialog-actions>
  `,
})
export class DialogoSalidaVisitante implements OnInit {
  protected readonly datos = inject<DatosSalidaVisitante>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoSalidaVisitante, boolean>>(MatDialogRef);
  private readonly api = inject(ParqueaderosApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly opciones = NOMBRE_OPCION;
  protected readonly iconos = ICONO_OPCION;
  protected readonly estadosPago = NOMBRE_ESTADO_PAGO;
  protected readonly metodosPago = NOMBRE_METODO_PAGO;
  protected readonly estadoCobro = {
    PENDIENTE: 'Pendiente',
    PAGADO: 'Pagado',
    EXONERADO: 'Exonerado',
    CARGADO_A_UNIDAD: 'Cargado a la unidad',
  } as const;
  protected readonly pesos = pesos;
  protected readonly duracion = duracion;

  protected readonly salida = signal<SalidaParqueadero | null>(null);
  protected readonly opcion = signal<Opcion | null>(null);
  protected readonly canal = signal<CanalWompi>('NEQUI');
  protected readonly celular = signal('');
  protected readonly referencia = signal('');
  protected readonly llave = signal<LlaveConjunto | null>(null);
  protected readonly pago = signal<Pago | null>(null);
  protected readonly enlace = signal<EnlacePago | null>(null);
  protected readonly turnoCerrado = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private cambio = false;
  private verificando = false;

  protected readonly celularValido = computed(() => CELULAR.test(this.celular().replace(/\D/g, '')));
  protected readonly comprobante = computed(() => {
    const token = this.salida()?.cobro?.tokenComprobante;
    return token ? urlComprobante(window.location.origin, token) : '';
  });
  protected readonly pagoPorConciliar = computed(() =>
    (this.salida()?.pagos ?? []).some((p) => p.estado === 'POR_CONCILIAR'),
  );

  constructor() {
    this.ref.disableClose = true;
    const consulta = setInterval(() => {
      if (this.pago()?.estado === 'PENDIENTE') void this.verificar();
    }, CONSULTA_PAGO_MS);
    // El aviso de Wompi (o un pago del anfitrión desde su app) llega como evento.
    const suscripcion = inject(EventosService)
      .escuchar('COBRO_PARQUEADERO')
      .subscribe(() => {
        if (this.salida() && !this.salida()?.cerrada) void this.verificar();
      });
    inject(DestroyRef).onDestroy(() => {
      clearInterval(consulta);
      suscripcion.unsubscribe();
    });
  }

  ngOnInit(): void {
    void this.iniciar();
  }

  protected async iniciar(): Promise<void> {
    await this.ejecutar(async () => this.aplicar(await this.api.registrarSalida(this.datos.ocupacionId)));
  }

  protected cerrar(): void {
    this.ref.close(this.cambio);
  }

  protected async elegir(opcion: Opcion): Promise<void> {
    this.opcion.set(opcion);
    this.error.set('');
    this.turnoCerrado.set(false);
    if (opcion === 'LLAVE_BRE_B' && !this.llave()) {
      await this.ejecutar(async () => this.llave.set(await this.api.llaveDelConjunto()));
    }
  }

  private cobroId(): string | null {
    return this.salida()?.cobro?.id ?? null;
  }

  protected async efectivo(): Promise<void> {
    const cobroId = this.cobroId();
    if (!cobroId) return;
    this.turnoCerrado.set(false);
    await this.ejecutar(
      async () => this.aplicar(await this.api.pagarEnEfectivo(cobroId)),
      (error) => {
        if (error instanceof ErrorApi && error.codigo === 'TURNO_CERRADO') {
          this.turnoCerrado.set(true);
          return true;
        }
        return false;
      },
    );
  }

  protected async nequi(): Promise<void> {
    const cobroId = this.cobroId();
    if (!cobroId || !this.celularValido()) return;
    await this.ejecutar(async () => {
      this.enlace.set(null);
      this.pago.set(await this.api.cobrarNequi(cobroId, this.celular().replace(/\D/g, '')));
      await this.despuesDelPago();
    });
  }

  protected async qr(): Promise<void> {
    const cobroId = this.cobroId();
    if (!cobroId) return;
    await this.ejecutar(async () => {
      const enlace = await this.api.enlaceDePago(cobroId);
      this.enlace.set(enlace);
      this.pago.set(enlace.pago);
    });
  }

  /** «Usar otro método»: anula el pago en curso en el servidor para que no quede abierto. */
  protected async cancelarPago(): Promise<void> {
    const pago = this.pago();
    this.limpiarPago();
    if (pago?.estado !== 'PENDIENTE') return;
    await this.ejecutar(async () => {
      const anulado = await this.api.anularPago(pago.id);
      if (anulado.estado === 'APROBADO') {
        // Wompi lo aprobó justo antes: no se cobra otra vez, se cierra la salida.
        this.pago.set(anulado);
        await this.despuesDelPago();
      }
    });
  }

  private limpiarPago(): void {
    this.pago.set(null);
    this.enlace.set(null);
  }

  /** Consulta el pago en curso y el estado del cobro; si quedó saldado, termina la salida. */
  protected async verificar(): Promise<void> {
    if (this.verificando) return;
    this.verificando = true;
    try {
      const pago = this.pago();
      if (pago?.estado === 'PENDIENTE') this.pago.set(await this.api.consultarPago(pago.id));
      await this.despuesDelPago();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.verificando = false;
    }
  }

  private async despuesDelPago(): Promise<void> {
    const pago = this.pago();
    if (pago && (pago.estado === 'RECHAZADO' || pago.estado === 'ANULADO')) {
      this.error.set(`El pago fue ${this.estadosPago[pago.estado].toLowerCase()}. Intenta de nuevo u otro método.`);
      this.limpiarPago();
      return;
    }
    const salida = await this.api.verSalida(this.datos.ocupacionId);
    if (salida.cobro?.estado !== 'PENDIENTE') await this.aplicar(salida);
  }

  protected async conLlave(): Promise<void> {
    const cobroId = this.cobroId();
    const referencia = this.referencia().trim();
    if (!cobroId || !referencia) return;
    await this.ejecutar(async () => this.aplicar(await this.api.pagarConLlave(cobroId, referencia)));
  }

  protected async cargar(): Promise<void> {
    const cobroId = this.cobroId();
    if (!cobroId) return;
    await this.ejecutar(async () => this.aplicar(await this.api.cargarAUnidad(cobroId)));
  }

  protected async exonerar(): Promise<void> {
    const cobroId = this.cobroId();
    if (!cobroId) return;
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Exonerar el cobro',
      etiqueta: 'Motivo de la exoneración',
      descripcion: 'Queda registrado en la auditoría del conjunto.',
      accion: 'Exonerar',
    });
    if (!motivo) return;
    this.opcion.set(null);
    await this.ejecutar(async () => this.aplicar(await this.api.exonerar(cobroId, motivo)));
  }

  /** Muestra la salida; si el cobro ya se saldó pero la salida no se cerró, la confirma. */
  private async aplicar(salida: SalidaParqueadero): Promise<void> {
    let final = salida;
    if (!final.cerrada && final.cobro && final.cobro.estado !== 'PENDIENTE') {
      final = await this.api.confirmarSalida(this.datos.ocupacionId);
    }
    if (final.cerrada) {
      this.cambio = true;
      this.opcion.set(null);
      this.pago.set(null);
      this.enlace.set(null);
      this.error.set('');
    } else if (final.metodos.length === 1 && this.opcion() === null) {
      void this.elegir(final.metodos[0]);
    }
    this.salida.set(final);
  }

  private async ejecutar(accion: () => Promise<void>, manejar?: (error: unknown) => boolean): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
    } catch (error) {
      if (!manejar?.(error)) this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}

