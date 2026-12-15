import { Component, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { DomiciliosApi } from '../../core/api/domicilios-api';
import type { DomicilioEsperado } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { documentoValido, limpiarDocumento, limpiarPlaca, placaValida } from './validacion-porteria';
import { descripcionDomicilio } from '../domicilios/etiquetas-domicilios';

/**
 * Entrada de un domicilio esperado. Si lo anunció la app, el guarda compara la cédula física con
 * el documento anunciado y confirma; si lo avisó el residente, escribe el nombre y el documento.
 */
@Component({
  selector: 'tc-dialogo-ingreso-domicilio',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatDialogModule,
    MatFormFieldModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>{{ descripcion }} para {{ domicilio.unidadEtiqueta }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="registrar()">
      <mat-dialog-content class="flex flex-col gap-2">
        @if (anunciado()) {
          <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt class="tc-secundario">Domiciliario</dt>
            <dd class="m-0 text-lg">{{ domicilio.domiciliarioNombre }}</dd>
            <dt class="tc-secundario">Documento</dt>
            <dd class="m-0 font-mono text-2xl">{{ domicilio.domiciliarioDocumento }}</dd>
            @if (domicilio.placa) {
              <dt class="tc-secundario">Placa</dt>
              <dd class="m-0 font-mono text-lg">{{ domicilio.placa }}</dd>
            }
          </dl>
        } @else {
          <mat-form-field>
            <mat-label>Nombre del domiciliario</mat-label>
            <input matInput formControlName="nombre" maxlength="100" autocomplete="off" cdkFocusInitial />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Documento</mat-label>
            <input matInput formControlName="documento" maxlength="30" autocomplete="off" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Placa (opcional)</mat-label>
            <input
              matInput
              formControlName="placa"
              maxlength="10"
              autocomplete="off"
              autocapitalize="characters"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
        <mat-checkbox formControlName="verificado">
          {{
            anunciado()
              ? 'La cédula física coincide con el documento anunciado'
              : 'Verifiqué la cédula física'
          }}
        </mat-checkbox>
        @if (error()) {
          <p class="tc-error m-0" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button
          mat-flat-button
          type="submit"
          [disabled]="ocupado() || !formulario.controls.verificado.value"
        >
          Registrar ingreso
        </button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoIngresoDomicilio {
  protected readonly domicilio = inject<DomicilioEsperado>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoIngresoDomicilio, DomicilioEsperado>>(MatDialogRef);
  private readonly api = inject(DomiciliosApi);
  protected readonly descripcion = descripcionDomicilio(this.domicilio);
  /** La app ya mandó el nombre y el documento: solo falta compararlos con la cédula. */
  protected readonly anunciado = computed(() => this.domicilio.origen === 'INTEGRACION');
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', this.anunciado() ? [] : [Validators.required, Validators.minLength(3)]],
    documento: ['', this.anunciado() ? [] : [Validators.required, documentoValido]],
    placa: ['', placaValida],
    verificado: [false, Validators.requiredTrue],
  });

  protected async registrar(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.registrarIngreso(
          this.domicilio.id,
          this.anunciado()
            ? { documentoVerificado: true }
            : {
                documentoVerificado: true,
                nombre: v.nombre.trim(),
                documento: limpiarDocumento(v.documento),
                placa: limpiarPlaca(v.placa) || null,
              },
        ),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
