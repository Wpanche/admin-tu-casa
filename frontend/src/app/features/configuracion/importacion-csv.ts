import { Component, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Importacion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';

const ACCION: Record<string, string> = {
  CREAR: 'Nueva',
  ACTUALIZAR: 'Actualiza',
  SIN_CAMBIOS: 'Sin cambios',
  ERROR: 'Con errores',
};

/** Carga de unidades por CSV: vista previa fila a fila y confirmación. */
@Component({
  selector: 'tc-importacion-csv',
  imports: [MatButtonModule, MatProgressBarModule],
  template: `
    <p class="text-sm">
      Columnas: <code>torre</code>, <code>numero</code>, <code>tipo</code> (APARTAMENTO, CASA, LOCAL o PARQUEADERO) y
      <code>coeficiente</code>. Separador coma o punto y coma; se acepta coma decimal.
    </p>
    <label class="inline-flex items-center gap-2">
      <span class="sr-only">Archivo CSV</span>
      <input type="file" accept=".csv,text/csv" (change)="elegir($event)" />
    </label>
    @if (ocupado()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (analisis(); as a) {
      @for (e of a.erroresGenerales; track e) {
        <p class="tc-error" role="alert">{{ e }}</p>
      }
      @if (a.filas.length > 0) {
        <p>
          Suma actual {{ a.sumaActual }} % → con el archivo {{ a.sumaProyectada }} %.
          @if (enOperacion() && a.sumaProyectada !== '100.0000') {
            <span class="tc-error">En operación debe quedar en 100 %.</span>
          }
        </p>
        <div class="max-h-96 overflow-auto">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col">Línea</th>
                <th scope="col">Unidad</th>
                <th scope="col">Tipo</th>
                <th scope="col">Coeficiente</th>
                <th scope="col">Resultado</th>
              </tr>
            </thead>
            <tbody>
              @for (f of a.filas; track f.linea) {
                <tr>
                  <td>{{ f.linea }}</td>
                  <td>{{ f.torre }} {{ f.numero }}</td>
                  <td>{{ f.tipo }}</td>
                  <td>{{ f.coeficiente }}</td>
                  <td [class.tc-error]="f.accion === 'ERROR'">
                    {{ accion[f.accion] }}
                    @for (e of f.errores; track e) {
                      <br />{{ e }}
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <button mat-flat-button type="button" class="mt-2" [disabled]="!a.valido || ocupado()" (click)="confirmar()">
          {{ enOperacion() ? 'Enviar al consejo' : 'Aplicar importación' }}
        </button>
      }
    }
  `,
})
export class ImportacionCsv {
  readonly enOperacion = input(false);
  readonly aplicada = output<Solicitud | null>();

  private readonly api = inject(ConjuntoApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly accion = ACCION;
  protected readonly archivo = signal<File | null>(null);
  protected readonly analisis = signal<Importacion | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected async elegir(evento: Event): Promise<void> {
    const archivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
    this.archivo.set(archivo);
    this.analisis.set(null);
    if (!archivo) return;
    await this.ejecutar(async () => this.analisis.set(await this.api.vistaPreviaImportacion(archivo)));
  }

  protected async confirmar(): Promise<void> {
    const archivo = this.archivo();
    if (!archivo) return;
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Confirmar importación',
      etiqueta: 'Motivo',
      accion: 'Confirmar',
    });
    if (motivo === null) return;
    await this.ejecutar(async () => {
      const resultado = await this.api.confirmarImportacion(archivo, motivo);
      this.analisis.set(null);
      this.archivo.set(null);
      this.avisos.open('Importación procesada.', 'Cerrar', { duration: 4000 });
      this.aplicada.emit(resultado.solicitud ?? null);
    });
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
}
