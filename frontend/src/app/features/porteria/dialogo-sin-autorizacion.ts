import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { PorteriaApi } from '../../core/api/porteria-api';
import type { UnidadPorteria, VisitaPorteria } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AvisoPrivacidad } from './aviso-privacidad';
import { VALIDACION } from '../../shared/validacion';

/** Visitante que llega sin autorización: se registra y se pide aprobación al residente. */
@Component({
  selector: 'tc-dialogo-sin-autorizacion',
  imports: [ReactiveFormsModule, MatButtonModule, MatDialogModule, MatFormFieldModule, MatInputModule, AvisoPrivacidad, VALIDACION],
  template: `
    <h2 mat-dialog-title>Visitante para {{ unidad.torreBloque }} {{ unidad.numero }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="enviar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <tc-aviso-privacidad class="mb-3" />
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombreVisitante" autocomplete="off" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Documento de identidad</mat-label>
          <input matInput formControlName="documentoVisitante" autocomplete="off" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <div class="flex gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Celular (opcional)</mat-label>
            <input matInput type="tel" formControlName="telefonoVisitante" autocomplete="off" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Placa (opcional)</mat-label>
            <input matInput formControlName="placaVehiculo" autocomplete="off" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions>
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Pedir aprobación</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoSinAutorizacion {
  protected readonly unidad = inject<UnidadPorteria>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoSinAutorizacion, VisitaPorteria>>(MatDialogRef);
  private readonly api = inject(PorteriaApi);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombreVisitante: ['', [Validators.required, Validators.maxLength(200)]],
    documentoVisitante: ['', [Validators.required, Validators.pattern(/^[A-Za-z0-9.\- ]{3,30}$/)]],
    telefonoVisitante: ['', Validators.pattern(/^\+?[0-9 ]{7,20}$/)],
    placaVehiculo: ['', Validators.maxLength(10)],
  });

  protected async enviar(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      const visita = await this.api.pedirAprobacion({
        unidadId: this.unidad.id,
        nombreVisitante: v.nombreVisitante.trim(),
        documentoVisitante: v.documentoVisitante.replace(/[.\-\s]/g, '').toUpperCase(),
        telefonoVisitante: v.telefonoVisitante.replace(/\s/g, '') || null,
        placaVehiculo: v.placaVehiculo.replace(/[\s-]/g, '').toUpperCase() || null,
      });
      this.ref.close(visita);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
