import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { Celda, CeldaMapa, Ocupacion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';

/** Mueve el vehículo de un visitante a otra celda libre (p. ej., llega el residente dueño). */
@Component({
  selector: 'tc-dialogo-reasignar-visitante',
  imports: [MatButtonModule, MatDialogModule, MatProgressBarModule, MatSlideToggleModule],
  template: `
    <h2 mat-dialog-title>Reubicar vehículo de la celda {{ datos.celda.codigo }}</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      <p class="m-0">
        Visitante de {{ ocupacion.unidadEtiqueta }}
        @if (ocupacion.placa) {
          · <span class="font-mono">{{ ocupacion.placa }}</span>
        }
      </p>
      @if (datos.aviso?.estado === 'ACTIVO') {
        <p class="tc-alerta m-0" role="status">
          El residente de {{ datos.aviso?.unidadEtiqueta }} avisó que viene llegando. Pide al visitante mover el vehículo.
        </p>
      }
      <mat-slide-toggle [checked]="movilidadReducida()" (change)="cambiarMovilidad($event.checked)">
        Movilidad reducida
      </mat-slide-toggle>
      @if (cargando()) {
        <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
      }
      <ul class="m-0 grid list-none grid-cols-2 gap-2 p-0 sm:grid-cols-3" aria-label="Celdas libres">
        @for (c of sugerencias(); track c.id; let primera = $first) {
          <li>
            <button
              mat-stroked-button
              type="button"
              class="!h-auto w-full !py-3"
              [class.!border-2]="primera"
              [class.!border-[var(--mat-sys-primary)]]="primera"
              [disabled]="ocupado()"
              [attr.aria-label]="'Mover a la celda ' + c.codigo + ', zona ' + c.zona"
              (click)="reasignar(c)"
            >
              <span class="flex flex-col items-center">
                <span class="text-2xl font-bold">{{ c.codigo }}</span>
                <span class="text-xs">{{ c.zona }}</span>
              </span>
            </button>
          </li>
        } @empty {
          @if (!cargando()) {
            <li class="col-span-full">No hay otra celda libre para este vehículo.</li>
          }
        }
      </ul>
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
    </mat-dialog-actions>
  `,
})
export class DialogoReasignarVisitante implements OnInit {
  protected readonly datos = inject<CeldaMapa>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoReasignarVisitante, Ocupacion>>(MatDialogRef);
  private readonly api = inject(ParqueaderosApi);
  protected readonly ocupacion = this.datos.ocupacion as Ocupacion;
  protected readonly movilidadReducida = signal(false);
  protected readonly sugerencias = signal<Celda[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private consulta = 0;

  ngOnInit(): void {
    void this.cargar();
  }

  protected cambiarMovilidad(valor: boolean): void {
    this.movilidadReducida.set(valor);
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    const consulta = ++this.consulta;
    this.cargando.set(true);
    try {
      const celdas = await this.api.sugerencias(this.ocupacion.tipoVehiculo, this.movilidadReducida());
      if (consulta === this.consulta) this.sugerencias.set(celdas.filter((c) => c.id !== this.datos.celda.id));
    } catch (error) {
      if (consulta === this.consulta) this.error.set(mensajeDeError(error));
    } finally {
      if (consulta === this.consulta) this.cargando.set(false);
    }
  }

  protected async reasignar(celda: Celda): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(await this.api.reasignar(this.ocupacion.id, celda.id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
      void this.cargar();
    } finally {
      this.ocupado.set(false);
    }
  }
}
