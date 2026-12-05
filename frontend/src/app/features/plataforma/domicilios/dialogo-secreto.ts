import { ClipboardModule } from '@angular/cdk/clipboard';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import type { AppConSecreto } from '../../../core/api/tipos';

/** El secreto de firma se muestra una sola vez: tuCasa solo guarda su referencia. */
@Component({
  selector: 'tc-dialogo-secreto',
  imports: [ClipboardModule, MatButtonModule, MatDialogModule],
  template: `
    <h2 mat-dialog-title>Secreto de {{ datos.app.nombre }}</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      <p class="m-0">
        Entrégalo a la app por un canal seguro. Es la única vez que se muestra: si se pierde, genera
        uno nuevo.
      </p>
      <p class="tc-tarjeta m-0 font-mono text-sm break-all" aria-label="Secreto de firma">
        {{ datos.secreto }}
      </p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button
        mat-button
        type="button"
        [cdkCopyToClipboard]="datos.secreto"
        (cdkCopyToClipboardCopied)="copiado.set($event)"
      >
        {{ copiado() ? 'Copiado' : 'Copiar' }}
      </button>
      <button mat-flat-button type="button" mat-dialog-close cdkFocusInitial>Listo</button>
    </mat-dialog-actions>
  `,
})
export class DialogoSecreto {
  protected readonly datos = inject<AppConSecreto>(MAT_DIALOG_DATA);
  protected readonly copiado = signal(false);
}
