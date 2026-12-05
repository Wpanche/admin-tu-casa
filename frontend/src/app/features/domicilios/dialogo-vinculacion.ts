import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { DomiciliosApi } from '../../core/api/domicilios-api';
import type { CodigoVinculacion } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';

export interface DatosDialogoVinculacion {
  readonly appId: string;
  readonly appNombre: string;
  readonly unidadId: string;
  readonly unidadEtiqueta: string;
}

/**
 * Vinculación con una app de domicilios: consentimiento y código de un solo uso. La app solo
 * recibe un identificador opaco; nunca la unidad, el nombre ni el teléfono del residente.
 */
@Component({
  selector: 'tc-dialogo-vinculacion',
  imports: [DatePipe, FormsModule, MatButtonModule, MatCheckboxModule, MatDialogModule],
  template: `
    <h2 mat-dialog-title>Vincular {{ datos.appNombre }}</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      @if (resultado(); as r) {
        <p class="m-0">Escribe este código en {{ datos.appNombre }}:</p>
        <p
          class="m-0 text-center font-mono text-4xl tracking-widest"
          aria-label="Código de vinculación"
        >
          {{ r.codigo }}
        </p>
        <p class="tc-secundario m-0 text-sm">
          Sirve una sola vez y vence a las {{ r.vinculacion.codigoVenceEn | date: 'HH:mm' }}. No lo
          compartas con nadie más.
        </p>
      } @else {
        <p class="m-0">
          Al vincular, {{ datos.appNombre }} podrá avisar a portería cuando un pedido tuyo vaya en
          camino a {{ datos.unidadEtiqueta }}, y tuCasa le confirmará la entrada y la salida del
          domiciliario.
        </p>
        <ul class="m-0 pl-5 text-sm">
          <li>
            La app solo recibe un identificador de entrega. No recibe tu unidad, tu nombre ni tu
            teléfono.
          </li>
          <li>
            tuCasa guarda el nombre, el documento y la placa del domiciliario, y los anonimiza
            igual que los de los visitantes.
          </li>
          <li>Puedes desvincular la app cuando quieras desde esta pantalla.</li>
        </ul>
        <mat-checkbox [(ngModel)]="acepto">
          Autorizo el tratamiento de estos datos para la entrega de mis domicilios.
        </mat-checkbox>
      }
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      @if (resultado()) {
        <button mat-flat-button type="button" mat-dialog-close cdkFocusInitial>Listo</button>
      } @else {
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="button" [disabled]="!acepto || ocupado()" (click)="vincular()">
          Generar código
        </button>
      }
    </mat-dialog-actions>
  `,
})
export class DialogoVinculacion {
  protected readonly datos = inject<DatosDialogoVinculacion>(MAT_DIALOG_DATA);
  private readonly api = inject(DomiciliosApi);
  protected readonly resultado = signal<CodigoVinculacion | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected acepto = false;

  protected async vincular(): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.resultado.set(await this.api.vincular(this.datos.unidadId, this.datos.appId));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
