import { Component, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Importacion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { CampoArchivo } from '../../shared/campo-archivo';
import { guardarArchivo } from '../../shared/descargas';
import { coeficienteExacto, coeficienteLegible } from '../../shared/coeficientes';

const ACCION: Record<string, string> = {
  CREAR: 'Nueva',
  ACTUALIZAR: 'Actualiza',
  SIN_CAMBIOS: 'Sin cambios',
  ERROR: 'Con errores',
};

/** Carga de unidades desde la plantilla de Excel: vista previa fila a fila y confirmación. */
@Component({
  selector: 'tc-importacion-unidades',
  imports: [CampoArchivo, MatButtonModule, MatIconModule, MatProgressBarModule],
  styleUrl: './carga-plantilla.css',
  template: `
    <ol class="tc-carga-pasos">
      <li>
        <span class="tc-carga-numero" aria-hidden="true">1</span>
        <div>
          <p class="tc-carga-titulo">Descarga la plantilla de Excel</p>
          <p class="tc-carga-detalle">Trae las unidades ya registradas y la lista de tipos.</p>
          <button
            mat-stroked-button
            type="button"
            [disabled]="descargando()"
            (click)="descargarPlantilla()"
          >
            <mat-icon aria-hidden="true">download</mat-icon>
            Descargar plantilla
          </button>
        </div>
      </li>
      <li>
        <span class="tc-carga-numero" aria-hidden="true">2</span>
        <div>
          <p class="tc-carga-titulo">Llénala en Excel</p>
          <p class="tc-carga-detalle">
            Una fila por unidad: torre, número, tipo (de la lista) y coeficiente en porcentaje.
            Las instrucciones vienen en la hoja «Instrucciones».
          </p>
        </div>
      </li>
      <li>
        <span class="tc-carga-numero" aria-hidden="true">3</span>
        <div class="min-w-0 flex-1">
          <p class="tc-carga-titulo">Súbela y revisa la vista previa</p>
          <tc-campo-archivo
            etiqueta="Plantilla de unidades"
            accept=".xlsx,.csv"
            ayuda="Nada se aplica hasta que confirmes."
            [archivo]="archivo()"
            (archivoChange)="elegir($event)"
          />
        </div>
      </li>
    </ol>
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
          Suma actual {{ exacto(a.sumaActual) }} → con el archivo
          {{ exacto(a.sumaProyectada) }}.
          @if (enOperacion() && a.sumaProyectada !== '100.0000') {
            <span class="tc-error">En operación debe quedar en 100 %.</span>
          }
        </p>
        <div class="tc-tabla-contenedor max-h-96" tabindex="0">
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
                  <td>{{ coeficiente(f.coeficiente) }}</td>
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
export class ImportacionUnidades {
  protected readonly coeficiente = coeficienteLegible;
  protected readonly exacto = coeficienteExacto;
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
  protected readonly descargando = signal(false);

  protected async descargarPlantilla(): Promise<void> {
    this.descargando.set(true);
    this.error.set('');
    try {
      guardarArchivo(await this.api.plantillaImportacion(), 'plantilla-unidades.xlsx');
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.descargando.set(false);
    }
  }

  protected async elegir(archivo: File | null): Promise<void> {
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
