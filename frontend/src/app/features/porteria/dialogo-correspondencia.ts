import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { Correspondencia, TipoCorrespondencia, UnidadPorteria } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_CORRESPONDENCIA } from '../../shared/etiquetas';

export interface DatosDialogoCorrespondencia {
  readonly unidad: UnidadPorteria;
  readonly tipo: TipoCorrespondencia;
}

/** Recepción de correspondencia: el tipo ya viene elegido; remitente y foto son opcionales. */
@Component({
  selector: 'tc-dialogo-correspondencia',
  imports: [FormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatIconModule, MatInputModule],
  template: `
    <h2 mat-dialog-title>{{ tipos[datos.tipo] }} para {{ datos.unidad.torreBloque }} {{ datos.unidad.numero }}</h2>
    <mat-dialog-content class="flex flex-col gap-2">
      <mat-form-field>
        <mat-label>Remitente o empresa (opcional)</mat-label>
        <input matInput [(ngModel)]="remitente" maxlength="200" autocomplete="off" />
      </mat-form-field>
      <label class="flex items-center gap-2">
        <mat-icon>photo_camera</mat-icon>
        <span>{{ foto()?.name ?? 'Foto (opcional)' }}</span>
        <input type="file" accept="image/*" capture="environment" class="text-sm" (change)="elegirFoto($event)" />
      </label>
      <p class="m-0 text-sm">Se avisará a los residentes de la unidad.</p>
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
      <button mat-flat-button type="button" [disabled]="ocupado()" (click)="registrar()" cdkFocusInitial>Registrar</button>
    </mat-dialog-actions>
  `,
})
export class DialogoCorrespondencia {
  protected readonly datos = inject<DatosDialogoCorrespondencia>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoCorrespondencia, Correspondencia>>(MatDialogRef);
  private readonly api = inject(PorteriaApi);
  protected readonly tipos = NOMBRE_TIPO_CORRESPONDENCIA;
  protected readonly foto = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected remitente = '';

  protected elegirFoto(evento: Event): void {
    this.foto.set((evento.target as HTMLInputElement).files?.[0] ?? null);
  }

  protected async registrar(): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.registrarCorrespondencia(
          this.datos.unidad.id,
          this.datos.tipo,
          this.remitente.trim() || null,
          this.foto(),
        ),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
