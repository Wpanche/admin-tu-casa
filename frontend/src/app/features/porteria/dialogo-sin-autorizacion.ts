import { Component, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { PorteriaApi } from '../../core/api/porteria-api';
import { type Acceso, ErrorApi, type UnidadPorteria, type VisitaPorteria } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { AvisoPrivacidad } from './aviso-privacidad';
import { VALIDACION } from '../../shared/validacion';
import { celularValido, documentoValido, LARGO_NOMBRE, limpiarDocumento, limpiarPlaca, placaValida } from './validacion-porteria';

/**
 * Resultado: la solicitud de aprobación creada o, si nadie que viva en la unidad usa tuCasa,
 * el ingreso registrado por protocolo con la constancia de quién lo autorizó.
 */
export type ResultadoSinAutorizacion = VisitaPorteria | Acceso | undefined;

/** Visitante que llega sin autorización: se registra y se pide aprobación al residente. */
@Component({
  selector: 'tc-dialogo-sin-autorizacion',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    AvisoPrivacidad,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Visitante para {{ unidad.torreBloque }} {{ unidad.numero }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="sinResidentes() ? registrar() : enviar()">
      <mat-dialog-content class="flex flex-col gap-1">
        <tc-aviso-privacidad class="mb-3" />
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombreVisitante" maxlength="120" autocomplete="off" />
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
            <input matInput formControlName="placaVehiculo" maxlength="10" autocomplete="off" autocapitalize="characters" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        @if (sinResidentes()) {
          <div class="tc-aviso" role="status">
            <p class="m-0">
              Nadie que viva en esta unidad usa tuCasa. Aplica el protocolo del conjunto (por
              ejemplo, citófono) y deja constancia de quién autorizó el ingreso.
            </p>
          </div>
          <mat-form-field class="mt-2">
            <mat-label>¿Quién autorizó el ingreso?</mat-label>
            <input
              matInput
              formControlName="autorizo"
              autocomplete="off"
              maxlength="500"
              placeholder="Autorizó por citófono: nombre"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-checkbox formControlName="documentoVerificado">
            Verifiqué el documento de identidad físico y coincide con el registrado.
          </mat-checkbox>
        }
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions>
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        @if (sinResidentes()) {
          <button
            mat-flat-button
            type="submit"
            [disabled]="ocupado() || !formulario.controls.documentoVerificado.value || !formulario.controls.autorizo.value.trim()"
          >
            Registrar ingreso
          </button>
        } @else {
          <button mat-flat-button type="submit" [disabled]="ocupado()">Pedir aprobación</button>
        }
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoSinAutorizacion {
  protected readonly unidad = inject<UnidadPorteria>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoSinAutorizacion, ResultadoSinAutorizacion>>(MatDialogRef);
  private readonly api = inject(PorteriaApi);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  /** La unidad no tiene a quién pedirle la aprobación en la app: se registra por protocolo. */
  protected readonly sinResidentes = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombreVisitante: [
      '',
      [Validators.required, Validators.minLength(LARGO_NOMBRE.min), Validators.maxLength(LARGO_NOMBRE.max)],
    ],
    documentoVisitante: ['', [Validators.required, documentoValido]],
    telefonoVisitante: ['', celularValido],
    placaVehiculo: ['', placaValida],
    autorizo: ['', Validators.maxLength(500)],
    documentoVerificado: [false],
  });

  private documento(): string {
    return limpiarDocumento(this.formulario.getRawValue().documentoVisitante);
  }

  private placa(): string | null {
    return limpiarPlaca(this.formulario.getRawValue().placaVehiculo) || null;
  }

  protected async enviar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      try {
        return await this.api.pedirAprobacion({
          unidadId: this.unidad.id,
          nombreVisitante: v.nombreVisitante.trim(),
          documentoVisitante: this.documento(),
          telefonoVisitante: v.telefonoVisitante.replace(/[\s\-()]/g, '') || null,
          placaVehiculo: this.placa(),
        });
      } catch (error) {
        if (error instanceof ErrorApi && error.codigo === 'UNIDAD_SIN_RESIDENTES') {
          this.sinResidentes.set(true);
          this.formulario.controls.autorizo.addValidators(Validators.required);
          return undefined;
        }
        throw error;
      }
    });
  }

  protected async registrar(): Promise<void> {
    const v = this.formulario.getRawValue();
    await this.ejecutar(() =>
      this.api.registrarAccesoManual({
        unidadId: this.unidad.id,
        tipo: 'VISITANTE',
        nombrePersona: v.nombreVisitante.trim(),
        documento: this.documento(),
        placa: this.placa(),
        documentoVerificado: v.documentoVerificado,
        observaciones: v.autorizo.trim(),
      }),
    );
  }

  private async ejecutar(accion: () => Promise<VisitaPorteria | Acceso | undefined>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      const resultado = await accion();
      if (resultado) this.ref.close(resultado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
