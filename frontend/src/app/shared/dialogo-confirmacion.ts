import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';

export interface DatosConfirmacion {
  readonly titulo: string;
  readonly mensaje: string;
  /** Texto del botón que confirma (un verbo: «Retirar», «Eliminar»). */
  readonly accion: string;
}

/** Pide confirmar una acción que no se puede deshacer desde la pantalla. */
@Component({
  selector: 'tc-dialogo-confirmacion',
  imports: [MatDialogModule, MatButtonModule],
  template: `
    <h2 mat-dialog-title>{{ datos.titulo }}</h2>
    <mat-dialog-content>
      <p>{{ datos.mensaje }}</p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button type="button" [mat-dialog-close]="false">Cancelar</button>
      <button mat-flat-button type="button" [mat-dialog-close]="true">{{ datos.accion }}</button>
    </mat-dialog-actions>
  `,
})
export class DialogoConfirmacion {
  protected readonly datos = inject<DatosConfirmacion>(MAT_DIALOG_DATA);
}

/** Abre el diálogo y devuelve si el usuario confirmó. */
export async function confirmar(dialogo: MatDialog, datos: DatosConfirmacion): Promise<boolean> {
  const ref = dialogo.open<DialogoConfirmacion, DatosConfirmacion, boolean>(DialogoConfirmacion, {
    data: datos,
    width: '28rem',
  });
  return (await firstValueFrom(ref.afterClosed())) === true;
}
