import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConsejoApi } from '../../core/api/consejo-api';
import type { CambioConsejo } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { pedirTexto } from '../../shared/dialogo-texto';
import { PersonasCambio } from '../consejo/personas-cambio';
import { ResultadoEleccion } from '../consejo/resultado-eleccion';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';

/**
 * Cambios de consejo por revisar. tuCasa valida el primer consejo de cada conjunto contra el
 * acta; los demás los aprueba el consejo vigente, y tuCasa solo los resuelve si no responde.
 */
@Component({
  selector: 'tc-cambios-consejo',
  imports: [
    DatePipe,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    PersonasCambio,
    ResultadoEleccion,
  ],
  template: `
    <header class="tc-encabezado">
      <div class="tc-encabezado-texto">
        <h1 class="tc-titulo-pagina">Cambios de consejo</h1>
        <p class="tc-lema">
          Valida contra el acta el primer consejo de cada conjunto. Los cambios siguientes los
          aprueba el consejo vigente; resuélvelos aquí solo si el consejo no responde.
        </p>
      </div>
    </header>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @for (c of cambios(); track c.id) {
      <section class="tc-panel tc-tarjeta" [attr.aria-labelledby]="'cambio-' + c.id">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>groups</mat-icon></span>
          <h2 [id]="'cambio-' + c.id">{{ c.conjuntoNombre }}</h2>
          <span [class]="c.revisa === 'PLATAFORMA' ? 'tc-pastilla tc-espera' : 'tc-pastilla'">
            {{ c.revisa === 'PLATAFORMA' ? 'Primer consejo' : 'Lo vota el consejo' }}
          </span>
        </div>
        <dl class="tc-datos">
          <div>
            <dt>Asamblea</dt>
            <dd>{{ c.fechaAsamblea | date: 'dd/MM/yyyy' }}</dd>
          </div>
          <div>
            <dt>Periodo hasta</dt>
            <dd>{{ c.periodoHasta | date: 'dd/MM/yyyy' }}</dd>
          </div>
          <div>
            <dt>Registrado</dt>
            <dd>{{ c.propuestoEn | date: 'dd/MM/yyyy HH:mm' }}</dd>
          </div>
          @if (c.revisa === 'CONSEJO') {
            <div>
              <dt>Votos</dt>
              <dd>
                {{ c.votos.length }} de {{ c.consejerosVigentes }} · se necesitan
                {{ c.votosNecesarios }} a favor
              </dd>
            </div>
          }
        </dl>
        <tc-personas-cambio
          [entrantes]="c.entrantes"
          [salientes]="c.salientes"
          [id]="'p-' + c.id"
        />
        @if (c.eleccion) {
          <tc-resultado-eleccion class="mt-3 block" [eleccion]="c.eleccion" />
        }
        <div class="tc-acciones mt-4">
          <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="verActa(c)">
            <mat-icon>description</mat-icon> Ver acta
          </button>
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aprobar(c)">
            Aprobar
          </button>
          <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(c)">
            Rechazar
          </button>
        </div>
      </section>
    } @empty {
      @if (!cargando() && !error()) {
        <p>No hay cambios de consejo por revisar.</p>
      }
    }
  `,
  styles: `
    .tc-tarjeta {
      max-width: 60rem;
    }
    .tc-datos {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 2rem;
      margin: 0 0 1rem;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font-variant-numeric: tabular-nums;
      }
    }
  `,
})
export class CambiosConsejo implements OnInit {
  private readonly api = inject(ConsejoApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly cambios = signal<CambioConsejo[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);

  ngOnInit(): void {
    void this.cargar();
  }

  protected async verActa(cambio: CambioConsejo): Promise<void> {
    await this.ejecutar(() =>
      abrirDescarga(async () => (await this.api.actaPlataforma(cambio.id)).url),
    );
  }

  protected async aprobar(cambio: CambioConsejo): Promise<void> {
    const confirmado = await confirmar(this.dialogo, {
      titulo: `Aprobar el consejo de ${cambio.conjuntoNombre}`,
      mensaje:
        'Confirma que el acta respalda a quienes entran y salen. El cambio se aplica de una vez y se avisa a la administración y al consejo.',
      accion: 'Aprobar',
    });
    if (!confirmado) return;
    await this.ejecutar(async () => {
      await this.api.resolverPlataforma(cambio.id, true, null);
      this.avisos.open('Cambio aprobado y aplicado.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    });
  }

  protected async rechazar(cambio: CambioConsejo): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar el cambio de ${cambio.conjuntoNombre}`,
      etiqueta: 'Motivo',
      descripcion: 'La administración lo verá para corregir el cambio y registrarlo de nuevo.',
      accion: 'Rechazar',
      obligatorio: true,
    });
    if (motivo === null) return;
    await this.ejecutar(async () => {
      await this.api.resolverPlataforma(cambio.id, false, motivo);
      this.avisos.open('Cambio rechazado.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      this.cambios.set(await this.api.pendientesPlataforma());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
