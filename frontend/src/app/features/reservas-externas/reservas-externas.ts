import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ReservasExternasApi } from '../../core/api/reservas-externas-api';
import type { PagoExterno, ReservaExterna } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { pesos } from '../../shared/formato';
import {
  CLASE_ESTADO_RESERVA_EXTERNA,
  franjaReservaExterna,
  NOMBRE_ESTADO_PAGO_EXTERNO,
  NOMBRE_ESTADO_RESERVA_EXTERNA,
} from './etiquetas-reservas-externas';

const DOCUMENTOS: Record<string, string> = {
  CC: 'C.C.',
  CE: 'C.E.',
  NIT: 'NIT',
  PASAPORTE: 'Pasaporte',
  PPT: 'PPT',
};

/** Las solicitudes por revisar y los pagos por verificar van primero. */
const ORDEN: Record<ReservaExterna['estado'], number> = {
  SOLICITADA: 0,
  PAGO_EN_REVISION: 1,
  APROBADA: 2,
  CONFIRMADA: 3,
  VENCIDA: 4,
  RECHAZADA: 4,
  CANCELADA: 4,
};

/**
 * Reservas de zonas comunes y celdas de visitantes que piden personas que no viven en el
 * conjunto desde su página pública (README, 6.31). Portería ve las confirmadas de hoy para
 * recibirlas; la administración, además, aprueba o rechaza, verifica las transferencias y
 * cancela.
 */
@Component({
  selector: 'tc-reservas-externas',
  imports: [DatePipe, MatButtonModule, MatIconModule, MatProgressBarModule],
  template: `
    <h1 class="text-2xl">Reservas de externos</h1>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    <section aria-labelledby="titulo-hoy" class="flex max-w-4xl flex-col gap-3">
      <h2 id="titulo-hoy" class="tc-titulo-seccion">Hoy en el conjunto</h2>
      <ul class="m-0 flex list-none flex-col gap-2 p-0">
        @for (r of hoy(); track r.id) {
          <li class="tc-reserva-externa">
            <p class="m-0 font-medium">{{ franja(r) }}</p>
            <p class="m-0 text-sm">
              {{ r.nombre ?? 'Datos anonimizados' }}
              @if (r.documento) {
                · {{ documento(r) }}
              }
              @if (r.telefono) {
                · {{ r.telefono }}
              }
            </p>
          </li>
        } @empty {
          @if (!cargando()) {
            <li class="tc-vacio">Hoy no llega nadie con una reserva de externo.</li>
          }
        }
      </ul>
    </section>

    @if (esAdmin()) {
      <section aria-labelledby="titulo-todas" class="mt-6 flex max-w-4xl flex-col gap-3">
        <h2 id="titulo-todas" class="tc-titulo-seccion">Solicitudes y reservas</h2>
        <p class="tc-secundario m-0">
          Al aprobar una reserva con valor, la persona recibe el plazo para pagar con Wompi o con la
          llave Bre-B; si no paga a tiempo, se libera sola.
          @if (porRevisar() > 0) {
            <strong>{{ porRevisar() }} por revisar.</strong>
          }
        </p>
        <ul class="m-0 flex list-none flex-col gap-3 p-0">
          @for (r of ordenadas(); track r.id) {
            <li class="tc-reserva-externa">
              <div class="flex flex-wrap items-baseline gap-x-3">
                <h3 class="m-0 min-w-0 flex-1 text-base font-medium">{{ franja(r) }}</h3>
                <span [class]="claseEstado[r.estado]">{{ estados[r.estado] }}</span>
              </div>
              <p class="m-0 text-sm">
                {{ r.nombre ?? 'Datos anonimizados' }}
                @if (r.documento) {
                  · {{ documento(r) }}
                }
                @if (r.correo) {
                  · {{ r.correo }}
                }
                @if (r.telefono) {
                  · {{ r.telefono }}
                }
              </p>
              <p class="tc-secundario m-0 text-sm">
                {{ r.valor ? pesos(r.valor) : 'Sin costo' }} · pedida el
                {{ r.creadaEn | date: 'dd/MM/yyyy HH:mm' }}
                @if (r.estado === 'APROBADA' && r.pagarAntes) {
                  · paga hasta el {{ r.pagarAntes | date: 'dd/MM/yyyy HH:mm' }}
                }
              </p>
              @if (r.observaciones) {
                <p class="m-0 whitespace-pre-line text-sm">{{ r.observaciones }}</p>
              }
              @if (r.motivo) {
                <p class="m-0 text-sm">Motivo: {{ r.motivo }}</p>
              }
              @for (p of r.pagos; track p.id) {
                <div class="tc-pago-externo">
                  <span class="min-w-0 flex-1 text-sm">
                    {{ p.metodo === 'WOMPI' ? 'Wompi' : 'Llave Bre-B' }} · {{ pesos(p.monto) }}
                    @if (p.referenciaTransferencia) {
                      · referencia {{ p.referenciaTransferencia }}
                    }
                    · {{ estadosPago[p.estado] }}
                    @if (p.motivoRechazo) {
                      ({{ p.motivoRechazo }})
                    }
                  </span>
                  @if (p.estado === 'EN_REVISION') {
                    <button
                      mat-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="rechazarPago(r, p)"
                    >
                      No la encuentro
                    </button>
                    <button
                      mat-flat-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="aprobarPago(r, p)"
                    >
                      Recibida
                    </button>
                  }
                </div>
              }
              @if (r.estado === 'SOLICITADA' || cancelable(r)) {
                <div class="flex flex-wrap items-center justify-end gap-2">
                  @if (r.estado === 'SOLICITADA') {
                    <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(r)">
                      Rechazar
                    </button>
                    <button
                      mat-flat-button
                      type="button"
                      [disabled]="ocupado()"
                      (click)="aprobar(r)"
                    >
                      Aprobar
                    </button>
                  } @else {
                    <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar(r)">
                      Cancelar la reserva
                    </button>
                  }
                </div>
              }
            </li>
          } @empty {
            @if (!cargando()) {
              <li class="tc-vacio">
                Aún no hay solicitudes. Marca en Configuración las zonas y celdas que se alquilan a
                externos y publica la página del conjunto.
              </li>
            }
          }
        </ul>
      </section>
    }
  `,
  styles: `
    .tc-reserva-externa {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-md, 12px);
      background: var(--mat-sys-surface-container-lowest);
      overflow-wrap: anywhere;
    }
    .tc-pago-externo {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.25rem 0.5rem;
      padding: 0.5rem 0.75rem;
      border-radius: var(--tc-radio-sm, 8px);
      background: var(--mat-sys-surface-container);
    }
  `,
})
export class ReservasExternas {
  private readonly api = inject(ReservasExternasApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly pesos = pesos;
  protected readonly franja = franjaReservaExterna;
  protected readonly estados = NOMBRE_ESTADO_RESERVA_EXTERNA;
  protected readonly claseEstado = CLASE_ESTADO_RESERVA_EXTERNA;
  protected readonly estadosPago = NOMBRE_ESTADO_PAGO_EXTERNO;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly hoy = signal<ReservaExterna[]>([]);
  protected readonly reservas = signal<ReservaExterna[]>([]);
  protected readonly ordenadas = computed(() =>
    [...this.reservas()].sort((a, b) => ORDEN[a.estado] - ORDEN[b.estado]),
  );
  protected readonly porRevisar = computed(
    () =>
      this.reservas().filter((r) => r.estado === 'SOLICITADA' || r.estado === 'PAGO_EN_REVISION')
        .length,
  );
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [hoy, reservas] = await Promise.all([
        this.api.delDia(),
        this.esAdmin() ? this.api.listar() : Promise.resolve([]),
      ]);
      this.hoy.set(hoy);
      this.reservas.set(reservas);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected documento(r: ReservaExterna): string {
    return `${r.tipoDocumento ? DOCUMENTOS[r.tipoDocumento] : ''} ${r.documento ?? ''}`.trim();
  }

  /** La administración cancela una reserva vigente que no ha terminado. */
  protected cancelable(r: ReservaExterna): boolean {
    return (
      ['APROBADA', 'PAGO_EN_REVISION', 'CONFIRMADA'].includes(r.estado) &&
      new Date(r.hasta).getTime() > Date.now()
    );
  }

  private async resolver(accion: () => Promise<ReservaExterna>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected aprobar(r: ReservaExterna): Promise<void> {
    return this.resolver(
      () => this.api.aprobar(r.id),
      r.valor
        ? 'Reserva aprobada; la persona recibió el enlace para pagar.'
        : 'Reserva confirmada; la persona recibió la confirmación.',
    );
  }

  protected async rechazar(r: ReservaExterna): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Rechazar la solicitud',
      etiqueta: 'Motivo',
      descripcion: 'La persona lo recibe por correo.',
      accion: 'Rechazar',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.rechazar(r.id, motivo.trim()),
      'Solicitud rechazada; la persona recibió el motivo.',
    );
  }

  protected async cancelar(r: ReservaExterna): Promise<void> {
    const pagada = r.pagadaEn !== null;
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Cancelar la reserva',
      etiqueta: 'Motivo',
      descripcion: pagada
        ? `La persona lo recibe por correo. Ya pagó ${pesos(r.valor)}: devuélvelos completos; la factura se anula.`
        : 'La persona lo recibe por correo y la franja queda libre.',
      accion: 'Cancelar la reserva',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.cancelar(r.id, motivo.trim()),
      'Reserva cancelada; la persona recibió el aviso.',
    );
  }

  protected aprobarPago(r: ReservaExterna, p: PagoExterno): Promise<void> {
    return this.resolver(
      () => this.api.revisarTransferencia(p.id, true, null),
      r.estado === 'PAGO_EN_REVISION'
        ? 'Pago verificado; la reserva quedó confirmada.'
        : 'Pago verificado.',
    );
  }

  protected async rechazarPago(_r: ReservaExterna, p: PagoExterno): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'No se encontró la transferencia',
      etiqueta: 'Motivo',
      descripcion: 'La persona lo recibe y, si aún hay plazo, puede reportar otra transferencia.',
      accion: 'Enviar',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.revisarTransferencia(p.id, false, motivo.trim()),
      'Se avisó a la persona que no se encontró el pago.',
    );
  }
}
