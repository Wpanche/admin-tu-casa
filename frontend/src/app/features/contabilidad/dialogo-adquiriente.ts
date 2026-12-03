import { Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';
import type {
  AdquirienteEntrada,
  FacturaElectronica,
  TipoAdquiriente,
  TipoDocumentoAdquiriente,
} from '../../core/api/tipos';
import { VALIDACION } from '../../shared/validacion';

const NOMBRE_TIPO: Record<TipoAdquiriente, string> = {
  CONSUMIDOR_FINAL: 'Consumidor final',
  PERSONA_NATURAL: 'Persona natural',
  PERSONA_JURIDICA: 'Persona jurídica (NIT)',
};

const NOMBRE_DOCUMENTO: Record<Exclude<TipoDocumentoAdquiriente, 'NIT'>, string> = {
  CC: 'Cédula de ciudadanía',
  CE: 'Cédula de extranjería',
  TI: 'Tarjeta de identidad',
  PASAPORTE: 'Pasaporte',
  PPT: 'Permiso por protección temporal',
};

const DOCUMENTO = /^[0-9A-Za-z.\- ]{3,20}$/;

/** Corrige a quién se le factura antes de reenviar una factura rechazada por la DIAN. */
@Component({
  selector: 'tc-dialogo-adquiriente',
  imports: [
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Corregir y reenviar</h2>
    <form [formGroup]="formulario" (ngSubmit)="aceptar()">
      <mat-dialog-content class="flex flex-col gap-1">
        @if (factura.detalleRechazo) {
          <p class="tc-error m-0 text-sm">{{ factura.detalleRechazo }}</p>
        }
        <mat-form-field>
          <mat-label>Adquiriente</mat-label>
          <mat-select formControlName="tipo">
            @for (t of tipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (identificado()) {
          @if (tipo() === 'PERSONA_NATURAL') {
            <mat-form-field>
              <mat-label>Tipo de documento</mat-label>
              <mat-select formControlName="tipoDocumento">
                @for (d of documentos; track d[0]) {
                  <mat-option [value]="d[0]">{{ d[1] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <mat-form-field>
            <mat-label>{{
              tipo() === 'PERSONA_JURIDICA' ? 'NIT' : 'Número de documento'
            }}</mat-label>
            <input matInput formControlName="documento" maxlength="20" spellcheck="false" />
            @if (tipo() === 'PERSONA_JURIDICA') {
              <mat-hint>Con o sin dígito de verificación (900123456-8)</mat-hint>
            }
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>{{
              tipo() === 'PERSONA_JURIDICA' ? 'Razón social' : 'Nombre completo'
            }}</mat-label>
            <input matInput formControlName="nombre" maxlength="200" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Correo para enviar la factura (opcional)</mat-label>
            <input matInput type="email" formControlName="correo" maxlength="254" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="!valido()">Reenviar</button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoAdquiriente {
  protected readonly factura = inject<FacturaElectronica>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoAdquiriente, AdquirienteEntrada>>(MatDialogRef);

  protected readonly tipos = Object.entries(NOMBRE_TIPO) as [TipoAdquiriente, string][];
  protected readonly documentos = Object.entries(NOMBRE_DOCUMENTO) as [
    TipoDocumentoAdquiriente,
    string,
  ][];
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: [(this.factura.adquirienteTipo ?? 'CONSUMIDOR_FINAL') as TipoAdquiriente],
    tipoDocumento: [
      (this.factura.adquirienteTipoDocumento === 'NIT'
        ? 'CC'
        : (this.factura.adquirienteTipoDocumento ?? 'CC')) as TipoDocumentoAdquiriente,
    ],
    documento: [this.factura.adquirienteDocumento ?? '', [Validators.pattern(DOCUMENTO)]],
    nombre: [this.factura.adquirienteNombre ?? '', [Validators.maxLength(200)]],
    correo: [this.factura.adquirienteCorreo ?? '', [Validators.email]],
  });

  protected readonly tipo = toSignal(this.formulario.controls.tipo.valueChanges, {
    initialValue: this.formulario.controls.tipo.value,
  });
  protected readonly identificado = computed(() => this.tipo() !== 'CONSUMIDOR_FINAL');
  private readonly cambios = toSignal(this.formulario.valueChanges, {
    initialValue: this.formulario.getRawValue(),
  });
  protected readonly valido = computed(() => {
    this.cambios();
    if (!this.identificado()) return true;
    const v = this.formulario.getRawValue();
    return this.formulario.valid && v.documento.trim() !== '' && v.nombre.trim() !== '';
  });

  protected aceptar(): void {
    if (!this.valido()) return;
    const v = this.formulario.getRawValue();
    if (v.tipo === 'CONSUMIDOR_FINAL') {
      this.ref.close({ tipo: v.tipo });
      return;
    }
    this.ref.close({
      tipo: v.tipo,
      tipoDocumento: v.tipo === 'PERSONA_JURIDICA' ? 'NIT' : v.tipoDocumento,
      documento: v.documento.trim(),
      nombre: v.nombre.trim(),
      correo: v.correo.trim() || null,
    });
  }
}

/** Abre el diálogo y devuelve el adquiriente corregido, o `null` si se cancela. */
export async function corregirAdquiriente(
  dialogo: MatDialog,
  factura: FacturaElectronica,
): Promise<AdquirienteEntrada | null> {
  const ref = dialogo.open<DialogoAdquiriente, FacturaElectronica, AdquirienteEntrada>(
    DialogoAdquiriente,
    { data: factura, width: '32rem' },
  );
  return (await firstValueFrom(ref.afterClosed())) ?? null;
}
