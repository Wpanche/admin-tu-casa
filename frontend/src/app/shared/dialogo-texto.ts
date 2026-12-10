import { Component, inject } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialog, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { VALIDACION } from './validacion';

export interface DatosDialogoTexto {
  readonly titulo: string;
  readonly etiqueta: string;
  readonly descripcion?: string;
  readonly accion: string;
  readonly obligatorio?: boolean;
  /** Texto con el que arranca el campo (la persona lo puede cambiar). */
  readonly inicial?: string;
}

/** Pide un texto corto al usuario (motivo de un cambio, comentario de un voto). */
@Component({
  selector: 'tc-dialogo-texto',
  imports: [ReactiveFormsModule, MatDialogModule, MatButtonModule, MatFormFieldModule, MatInputModule, VALIDACION],
  template: `
    <h2 mat-dialog-title>{{ datos.titulo }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-2">
        @if (datos.descripcion) {
          <p>{{ datos.descripcion }}</p>
        }
        <mat-form-field class="w-full">
          <mat-label>{{ datos.etiqueta }}</mat-label>
          <textarea matInput formControlName="texto" rows="3" maxlength="1000"></textarea>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit">{{ datos.accion }}</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoTexto {
  protected readonly datos = inject<DatosDialogoTexto>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoTexto, string>>(MatDialogRef);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    texto: [
      this.datos.inicial ?? '',
      this.datos.obligatorio === false ? [Validators.maxLength(1000)] : [Validators.required, Validators.maxLength(1000)],
    ],
  });

  protected aceptar(): void {
    if (this.formulario.invalid) return;
    this.ref.close(this.formulario.getRawValue().texto.trim());
  }
}

/** Abre el diálogo y devuelve el texto, o `null` si el usuario cancela. */
export async function pedirTexto(dialogo: MatDialog, datos: DatosDialogoTexto): Promise<string | null> {
  const ref = dialogo.open<DialogoTexto, DatosDialogoTexto, string>(DialogoTexto, { data: datos, width: '32rem' });
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
