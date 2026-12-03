import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import type { Trasteo } from '../../core/api/tipos';
import { TrasteosApi } from '../../core/api/trasteos-api';
import { mensajeDeError } from '../../shared/errores';

export interface DatosDialogoTrasteo {
  readonly trasteo: Trasteo;
  readonly accion: 'INICIO' | 'FIN';
}

/** Portería: inicio del trasteo (verifica el personal) y cierre (novedades o daños, con foto). */
@Component({
  selector: 'tc-dialogo-trasteo-porteria',
  imports: [FormsModule, MatButtonModule, MatCheckboxModule, MatDialogModule, MatFormFieldModule, MatIconModule, MatInputModule],
  template: `
    <h2 mat-dialog-title>{{ datos.accion === 'INICIO' ? 'Iniciar' : 'Terminar' }} trasteo · {{ datos.trasteo.unidadEtiqueta }}</h2>
    <mat-dialog-content class="flex flex-col gap-2">
      <p class="m-0">
        Vehículo <strong class="font-mono">{{ datos.trasteo.placaVehiculo }}</strong>
        @if (datos.trasteo.empresa) {
          · {{ datos.trasteo.empresa }}
        }
      </p>
      @if (datos.accion === 'INICIO') {
        <p class="m-0 font-medium">Personal autorizado</p>
        <ul class="m-0 pl-5">
          @for (p of datos.trasteo.personal; track $index) {
            <li>{{ p.nombre }} · <span class="font-mono">{{ p.documento }}</span></li>
          }
        </ul>
        <mat-checkbox [(ngModel)]="personalVerificado">Verifiqué los documentos del personal y la placa.</mat-checkbox>
      } @else {
        <mat-form-field>
          <mat-label>Novedades o daños (opcional)</mat-label>
          <textarea matInput rows="3" maxlength="2000" [(ngModel)]="novedades"></textarea>
        </mat-form-field>
        <label class="flex items-center gap-2">
          <mat-icon>photo_camera</mat-icon>
          <span>{{ foto()?.name ?? 'Foto de la novedad (opcional)' }}</span>
          <input type="file" accept="image/*" capture="environment" class="text-sm" (change)="elegirFoto($event)" />
        </label>
      }
      <mat-form-field>
        <mat-label>Observaciones (opcional)</mat-label>
        <input matInput maxlength="2000" [(ngModel)]="observaciones" />
      </mat-form-field>
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
      <button
        mat-flat-button
        type="button"
        [disabled]="ocupado() || (datos.accion === 'INICIO' && !personalVerificado)"
        (click)="confirmar()"
      >
        {{ datos.accion === 'INICIO' ? 'Iniciar' : 'Terminar' }}
      </button>
    </mat-dialog-actions>
  `,
})
export class DialogoTrasteoPorteria {
  protected readonly datos = inject<DatosDialogoTrasteo>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoTrasteoPorteria, Trasteo>>(MatDialogRef);
  private readonly api = inject(TrasteosApi);
  protected readonly foto = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected personalVerificado = false;
  protected observaciones = '';
  protected novedades = '';

  protected elegirFoto(evento: Event): void {
    this.foto.set((evento.target as HTMLInputElement).files?.[0] ?? null);
  }

  protected async confirmar(): Promise<void> {
    const id = this.datos.trasteo.id;
    const observaciones = this.observaciones.trim() || null;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        this.datos.accion === 'INICIO'
          ? await this.api.iniciar(id, this.personalVerificado, observaciones)
          : await this.api.terminar(id, observaciones, this.novedades.trim() || null, this.foto()),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
