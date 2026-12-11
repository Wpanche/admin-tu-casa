import { DatePipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** Lo que el calendario necesita de cada cuenta de cobro de la unidad. */
export interface CuentaDelCalendario {
  readonly periodo: string;
  readonly fechaVencimiento: string;
  readonly saldoPendiente: number;
}

export interface CalendarioCuota {
  readonly diaEmision: number;
  readonly diaLimitePago: number;
  /** Próxima fecha límite (`YYYY-MM-DD`): la de la cuenta pendiente más antigua o la del mes que sigue. */
  readonly proximoPago: string;
  /** Hay saldo de una cuenta cuya fecha límite ya pasó. */
  readonly vencida: boolean;
}

const dos = (n: number): string => String(n).padStart(2, '0');

/**
 * Cuándo debe pagar el residente. Con cuentas pendientes manda la más antigua; si está al día,
 * es el día límite de este mes, o el del mes siguiente si ya pagó la cuenta del mes o ese día pasó.
 */
export function calendarioCuota(
  diaEmision: number,
  diaLimitePago: number,
  cuentas: readonly CuentaDelCalendario[],
  hoy: string,
): CalendarioCuota {
  const pendientes = cuentas
    .filter((c) => c.saldoPendiente > 0)
    .map((c) => c.fechaVencimiento)
    .sort();
  if (pendientes.length > 0) {
    const [proximoPago] = pendientes;
    return { diaEmision, diaLimitePago, proximoPago, vencida: proximoPago < hoy };
  }
  const [anio, mes, dia] = hoy.split('-').map(Number);
  const mesActual = hoy.slice(0, 7);
  const siguiente = dia > diaLimitePago || cuentas.some((c) => c.periodo === mesActual);
  const fecha = new Date(anio, mes - 1 + (siguiente ? 1 : 0), diaLimitePago);
  const proximoPago = `${fecha.getFullYear()}-${dos(fecha.getMonth() + 1)}-${dos(fecha.getDate())}`;
  return { diaEmision, diaLimitePago, proximoPago, vencida: false };
}

/** Recuadro con la fecha de pago de la administración, para las pantallas del residente. */
@Component({
  selector: 'tc-aviso-dia-pago',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, MatIconModule],
  template: `
    @let c = calendario();
    <section
      class="tc-dia-pago"
      [class.tc-dia-pago-vencida]="c.vencida"
      aria-labelledby="dia-pago-titulo"
    >
      <mat-icon aria-hidden="true">{{ c.vencida ? 'event_busy' : 'event' }}</mat-icon>
      <div class="tc-dia-pago-texto">
        <h2 id="dia-pago-titulo" class="tc-dia-pago-rotulo">Fecha de pago de la administración</h2>
        <p class="tc-dia-pago-valor">
          @if (c.vencida) {
            Vencida desde el {{ c.proximoPago | date: "d 'de' MMMM" }}
          } @else {
            Paga hasta el {{ c.proximoPago | date: "d 'de' MMMM 'de' y" }}
          }
        </p>
        <p class="tc-dia-pago-regla">
          La cuota se paga hasta el día {{ c.diaLimitePago }} de cada mes. La cuenta de cobro llega
          el día {{ c.diaEmision }}.
        </p>
      </div>
    </section>
  `,
  styles: `
    .tc-dia-pago {
      display: flex;
      gap: 0.75rem;
      align-items: flex-start;
      max-width: 48rem;
      margin-block: 1rem;
      padding: 0.75rem 1rem;
      border-radius: 0.75rem;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-dia-pago-vencida {
      background: var(--mat-sys-error-container);
      color: var(--mat-sys-on-error-container);
    }
    .tc-dia-pago-texto {
      min-width: 0;
      p,
      h2 {
        margin: 0;
      }
    }
    .tc-dia-pago-rotulo {
      font: var(--mat-sys-label-large);
    }
    .tc-dia-pago-valor {
      font: var(--mat-sys-title-large);
      font-variant-numeric: tabular-nums;
    }
    .tc-dia-pago-regla {
      font: var(--mat-sys-body-medium);
      text-wrap: pretty;
    }
  `,
})
export class AvisoDiaPago {
  readonly calendario = input.required<CalendarioCuota>();
}
