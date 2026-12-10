import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  type MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { firstValueFrom } from 'rxjs';
import type { Presupuesto } from '../../core/api/tipos';
import { formatearPesos } from '../cartera/formato-cartera';

/** A dónde lleva el asistente al cerrarse con un botón de un paso. */
export type DestinoAsistente = 'EGRESOS' | 'BORRADOR' | 'CUOTAS' | 'EJECUCION';

type EstadoPaso = 'HECHO' | 'PENDIENTE' | 'OPCIONAL';

interface Paso {
  readonly titulo: string;
  readonly icono: string;
  readonly estado: EstadoPaso;
  /** Qué hay que hacer, en frases cortas. */
  readonly texto: readonly string[];
  /** Cómo va este paso con los datos del año. */
  readonly situacion?: string;
  readonly destino?: { readonly a: DestinoAsistente; readonly texto: string };
}

const NOMBRE_ESTADO: Record<EstadoPaso, string> = {
  HECHO: 'Hecho',
  PENDIENTE: 'Pendiente',
  OPCIONAL: 'Opcional',
};

const CLASE_ESTADO: Record<EstadoPaso, string> = {
  HECHO: 'tc-pastilla tc-ok',
  PENDIENTE: 'tc-pastilla tc-espera',
  OPCIONAL: 'tc-pastilla',
};

/** Los pasos del presupuesto con su estado según los datos del año. */
export function pasosPresupuesto(vista: Presupuesto): Paso[] {
  const pesos = formatearPesos;
  const borrador = vista.borrador;
  const aprobado = vista.versiones[0] ?? null;
  const gastos = borrador?.totalGastos ?? 0;
  const ingresos = borrador?.totalIngresos ?? 0;
  const cuotaAprobada = aprobado?.proyecto.cuotaMensual ?? null;
  const aplicada = cuotaAprobada !== null && vista.cuotaVigente === cuotaAprobada;
  return [
    {
      titulo: 'Para qué sirve',
      icono: 'lightbulb',
      estado: 'OPCIONAL',
      texto: [
        `El presupuesto ${vista.anio} es lo que el conjunto planea gastar en el año. Lo aprueba la asamblea de propietarios (Ley 675, art. 38).`,
        'De él sale la cuota ordinaria de administración: lo que no cubren otros ingresos se reparte en 12 cuotas mensuales y cada unidad paga según su coeficiente.',
        'Son cinco pasos: gastos, otros ingresos, revisar la cuota, registrar la aprobación de la asamblea y aplicar la cuota.',
      ],
    },
    {
      titulo: '1. Gastos del año',
      icono: 'payments',
      estado: gastos > 0 ? 'HECHO' : 'PENDIENTE',
      texto: [
        'Cada categoría de egreso (vigilancia, aseo, mantenimiento, servicios…) lleva lo que se espera gastar en el año.',
        'Se llenan en Configuración › Egresos, en la columna «Presupuesto» del año. Si el conjunto ya está en operación, el cambio lo aprueba el consejo.',
      ],
      situacion:
        gastos > 0
          ? `Hoy suman ${pesos(gastos)} en el año (${pesos(Math.round(gastos / 12))} al mes).`
          : 'Todavía ninguna categoría tiene presupuesto.',
      destino: { a: 'EGRESOS', texto: 'Ir a Configuración › Egresos' },
    },
    {
      titulo: '2. Otros ingresos',
      icono: 'savings',
      estado: ingresos > 0 ? 'HECHO' : 'OPCIONAL',
      texto: [
        'Lo que entra sin cuotas: parqueadero de visitantes, arriendo de zonas o locales, rendimientos financieros.',
        'Se anotan en la pestaña «Borrador y aprobación» con su valor del año. Reducen lo que se reparte entre las unidades. Si no hay, se deja vacío.',
      ],
      situacion: ingresos > 0 ? `Hoy suman ${pesos(ingresos)} en el año.` : undefined,
      destino: { a: 'BORRADOR', texto: 'Ir a Otros ingresos' },
    },
    {
      titulo: '3. Revisa la cuota',
      icono: 'calculate',
      estado: borrador && borrador.cuotaMensual > 0 ? 'HECHO' : 'PENDIENTE',
      texto: [
        'Cuota ordinaria mensual = (gastos − otros ingresos) ÷ 12. A cada cuenta de cobro se suma el fondo de imprevistos (mínimo 1 %).',
        'En «Cuotas por unidad» ves cuánto pagaría cada apartamento o local según su coeficiente, y cuánto cambia frente a lo que paga hoy.',
      ],
      situacion: borrador
        ? `Con el borrador: ${pesos(borrador.cuotaMensual)} al mes para todo el conjunto, más ${pesos(borrador.fondoMensual)} de fondo de imprevistos.`
        : undefined,
      destino: { a: 'CUOTAS', texto: 'Ver cuotas por unidad' },
    },
    {
      titulo: '4. Aprobación de la asamblea',
      icono: 'gavel',
      estado: aprobado && !vista.borradorDifiere ? 'HECHO' : 'PENDIENTE',
      texto: [
        'Presenta el borrador en la asamblea. Cuando lo aprueben, registra la fecha de la asamblea y sube el acta en PDF en «Borrador y aprobación».',
        'Si después la asamblea aprueba cambios (una reforma), ajusta el borrador y registra la nueva aprobación: queda como una versión nueva.',
      ],
      situacion: aprobado
        ? vista.borradorDifiere
          ? `Hay una versión aprobada (${aprobado.version}), pero el borrador cambió desde entonces.`
          : `Aprobado por la asamblea del ${aprobado.fechaAsamblea.split('-').reverse().join('/')}.`
        : 'La asamblea aún no lo ha aprobado.',
      destino: { a: 'BORRADOR', texto: 'Ir a registrar la aprobación' },
    },
    {
      titulo: '5. Aplica la cuota',
      icono: 'published_with_changes',
      estado: aplicada ? 'HECHO' : 'PENDIENTE',
      texto: [
        'Aprobar el presupuesto no cambia lo que se factura. Con el presupuesto aprobado aparece el botón «Aplicar a la cuota», arriba en esta pantalla.',
        'Ese botón envía al consejo el nuevo valor de la cuota. Cuando lo aprueban, rige desde la siguiente facturación.',
      ],
      situacion:
        cuotaAprobada === null
          ? 'Se habilita cuando registres la aprobación de la asamblea.'
          : aplicada
            ? `Ya se factura la cuota aprobada: ${pesos(cuotaAprobada)} al mes.`
            : `Se factura ${pesos(vista.cuotaVigente ?? 0)} y la cuota aprobada es ${pesos(cuotaAprobada)}.`,
    },
    {
      titulo: 'Durante el año',
      icono: 'monitoring',
      estado: 'OPCIONAL',
      texto: [
        'La pestaña «Ejecución» compara lo pagado en cada categoría con lo presupuestado a la fecha y avisa cuando una categoría se excede.',
      ],
      destino: { a: 'EJECUCION', texto: 'Ver la ejecución' },
    },
  ];
}

/**
 * Asistente para llenar el presupuesto: un paso a la vez, con lo que falta según los datos del
 * año y un botón que lleva a donde se hace cada cosa.
 */
@Component({
  selector: 'tc-asistente-presupuesto',
  imports: [MatButtonModule, MatDialogModule, MatIconModule],
  template: `
    <h2 mat-dialog-title>¿Cómo se llena el presupuesto?</h2>
    <mat-dialog-content>
      <ol class="tc-pasos" aria-label="Pasos">
        @for (p of pasos; track p.titulo; let i = $index) {
          <li>
            <button
              type="button"
              class="tc-paso-punto"
              [class.tc-paso-actual]="i === actual()"
              [class.tc-paso-hecho]="p.estado === 'HECHO'"
              [attr.aria-current]="i === actual() ? 'step' : null"
              [attr.aria-label]="p.titulo + ' · ' + nombreEstado[p.estado]"
              (click)="actual.set(i)"
            >
              @if (p.estado === 'HECHO') {
                <mat-icon aria-hidden="true">check</mat-icon>
              }
            </button>
          </li>
        }
      </ol>

      @let p = paso();
      <section class="tc-paso" aria-live="polite">
        <div class="tc-paso-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"
            ><mat-icon>{{ p.icono }}</mat-icon></span
          >
          <h3>{{ p.titulo }}</h3>
          @if (p.estado !== 'OPCIONAL' || p.situacion) {
            <span [class]="claseEstado[p.estado]">{{ nombreEstado[p.estado] }}</span>
          }
        </div>
        @for (t of p.texto; track $index) {
          <p>{{ t }}</p>
        }
        @if (p.situacion) {
          <p class="tc-nota m-0">{{ p.situacion }}</p>
        }
        @if (p.destino; as d) {
          <button mat-stroked-button type="button" class="mt-3" (click)="ir(d.a)">
            {{ d.texto }} <mat-icon iconPositionEnd>arrow_forward</mat-icon>
          </button>
        }
      </section>
    </mat-dialog-content>
    <mat-dialog-actions>
      <span class="tc-secundario me-auto">Paso {{ actual() + 1 }} de {{ pasos.length }}</span>
      <button mat-button type="button" [disabled]="actual() === 0" (click)="mover(-1)">
        Anterior
      </button>
      @if (actual() < pasos.length - 1) {
        <button mat-flat-button type="button" (click)="mover(1)">Siguiente</button>
      } @else {
        <button mat-flat-button type="button" mat-dialog-close>Entendido</button>
      }
    </mat-dialog-actions>
  `,
  styles: `
    .tc-pasos {
      display: flex;
      gap: 0.5rem;
      margin: 0 0 1rem;
      padding: 0;
      list-style: none;
    }
    .tc-paso-punto {
      display: grid;
      place-items: center;
      width: 1.75rem;
      height: 1.75rem;
      padding: 0;
      border: 2px solid var(--mat-sys-outline);
      border-radius: 50%;
      background: transparent;
      color: var(--mat-sys-on-primary);
      cursor: pointer;
      mat-icon {
        width: 1.125rem;
        height: 1.125rem;
        font-size: 1.125rem;
      }
    }
    .tc-paso-hecho {
      border-color: var(--mat-sys-primary);
      background: var(--mat-sys-primary);
    }
    .tc-paso-actual {
      outline: 3px solid color-mix(in oklab, var(--mat-sys-primary) 40%, transparent);
      outline-offset: 2px;
    }
    .tc-paso-cabecera {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem;
      margin-bottom: 0.75rem;
      h3 {
        flex: 1 1 auto;
        margin: 0;
        font: var(--mat-sys-title-large);
      }
    }
    .tc-paso p {
      margin: 0 0 0.75rem;
      max-width: 65ch;
      text-wrap: pretty;
    }
  `,
})
export class AsistentePresupuesto {
  private readonly ref = inject<MatDialogRef<AsistentePresupuesto, DestinoAsistente>>(MatDialogRef);
  protected readonly pasos = pasosPresupuesto(inject<Presupuesto>(MAT_DIALOG_DATA));
  protected readonly actual = signal(this.primerPendiente());
  protected readonly paso = computed(() => this.pasos[this.actual()]);
  protected readonly nombreEstado = NOMBRE_ESTADO;
  protected readonly claseEstado = CLASE_ESTADO;

  /** Arranca en la introducción si no hay nada hecho; si no, en el primer paso pendiente. */
  private primerPendiente(): number {
    const pendiente = this.pasos.findIndex((p) => p.estado === 'PENDIENTE');
    const algoHecho = this.pasos.some((p) => p.estado === 'HECHO');
    return algoHecho && pendiente > 0 ? pendiente : 0;
  }

  protected mover(delta: number): void {
    this.actual.update((i) => Math.min(Math.max(i + delta, 0), this.pasos.length - 1));
  }

  protected ir(destino: DestinoAsistente): void {
    this.ref.close(destino);
  }
}

export async function abrirAsistentePresupuesto(
  dialogo: MatDialog,
  vista: Presupuesto,
): Promise<DestinoAsistente | undefined> {
  const ref = dialogo.open<AsistentePresupuesto, Presupuesto, DestinoAsistente>(
    AsistentePresupuesto,
    { data: vista, width: '40rem', maxWidth: '95vw', autoFocus: 'dialog' },
  );
  return firstValueFrom(ref.afterClosed());
}
