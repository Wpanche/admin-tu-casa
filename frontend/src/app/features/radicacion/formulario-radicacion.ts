import { Component, ElementRef, computed, inject, input, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type { DocumentoARadicar } from '../../core/api/radicacion-api';
import type { Proveedor, TipoDocumentoProveedor } from '../../core/api/tipos';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

/**
 * Formulario para radicar una factura electrónica (XML o ZIP de la DIAN) o una cuenta de cobro
 * (PDF o foto con sus datos). Lo usan la administración y el proveedor con su enlace; solo la
 * administración elige el proveedor de una cuenta de cobro.
 */
@Component({
  selector: 'tc-formulario-radicacion',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <form [formGroup]="formulario" (ngSubmit)="radicar()" class="flex flex-col gap-3">
      <mat-button-toggle-group formControlName="tipo" aria-label="Tipo de documento">
        <mat-button-toggle value="FACTURA_ELECTRONICA">Factura electrónica</mat-button-toggle>
        <mat-button-toggle value="CUENTA_COBRO">Cuenta de cobro</mat-button-toggle>
      </mat-button-toggle-group>

      @if (esFactura()) {
        <p class="tc-secundario m-0 text-sm">
          Sube el ZIP que llega en el correo de la factura (trae el XML y el PDF) o el XML. Los
          datos se leen del XML validado por la DIAN; no hay que digitarlos.
        </p>
        <tc-campo-archivo
          etiqueta="XML o ZIP de la factura"
          accept=".zip,.xml,application/zip,application/xml,text/xml"
          [obligatorio]="true"
          [archivo]="archivos().factura"
          (archivoChange)="elegir($event, 'factura')"
        />
        <tc-campo-archivo
          etiqueta="PDF de la factura"
          accept="application/pdf"
          ayuda="Solo si el ZIP no lo trae o subiste el XML suelto."
          [archivo]="archivos().documento"
          (archivoChange)="elegir($event, 'documento')"
        />
      } @else {
        <p class="tc-secundario m-0 text-sm">
          Para quien no está obligado a facturar. Sube la cuenta de cobro firmada y escribe sus
          datos tal como aparecen en ella.
        </p>
        <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          @if (proveedores().length > 0) {
            <mat-form-field class="sm:col-span-2">
              <mat-label>Proveedor</mat-label>
              <mat-select formControlName="proveedorId">
                @for (p of proveedores(); track p.id) {
                  <mat-option [value]="p.id">{{ p.nombre }} ({{ p.nit }})</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <mat-form-field>
            <mat-label>Número de la cuenta de cobro</mat-label>
            <input matInput formControlName="numero" maxlength="50" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Valor total</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input tcPesos matInput min="1" formControlName="valor" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Fecha de la cuenta</mat-label>
            <input
              matInput
              [matDatepicker]="selectorFecha1"
              formControlName="fechaEmision"
              [max]="hoy"
            />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Fecha de vencimiento (opcional)</mat-label>
            <input matInput [matDatepicker]="selectorFecha2" formControlName="fechaVencimiento" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
            <mat-datepicker #selectorFecha2 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="sm:col-span-2">
            <mat-label>Concepto</mat-label>
            <textarea matInput formControlName="concepto" rows="2" maxlength="500"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <tc-campo-archivo
          etiqueta="Cuenta de cobro firmada (PDF o foto)"
          accept="application/pdf,image/jpeg,image/png"
          [obligatorio]="true"
          [archivo]="archivos().documento"
          (archivoChange)="elegir($event, 'documento')"
        />
      }

      @if (faltaArchivo()) {
        <p class="tc-error m-0" role="alert">{{ faltaArchivo() }}</p>
      }
      <div>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Radicar</button>
      </div>
    </form>
  `,
})
export class FormularioRadicacion {
  /** Proveedores para elegir en una cuenta de cobro; vacío en la página del proveedor. */
  readonly proveedores = input<readonly Proveedor[]>([]);
  readonly ocupado = input(false);
  readonly enviar = output<DocumentoARadicar>();

  private readonly elemento = inject<ElementRef<HTMLElement>>(ElementRef);
  protected readonly hoy = aFechaLocal(new Date());
  protected readonly faltaArchivo = signal('');
  private readonly archivos = signal<{ factura: File | null; documento: File | null }>({
    factura: null,
    documento: null,
  });

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['FACTURA_ELECTRONICA' as TipoDocumentoProveedor],
    proveedorId: [''],
    numero: ['', [Validators.required, Validators.maxLength(50)]],
    valor: [null as number | null, [Validators.required, Validators.min(1)]],
    fechaEmision: [this.hoy, Validators.required],
    fechaVencimiento: [''],
    concepto: ['', [Validators.required, Validators.maxLength(500)]],
  });

  private readonly tipo = toSignal(this.formulario.controls.tipo.valueChanges, {
    initialValue: this.formulario.controls.tipo.value,
  });
  protected readonly esFactura = computed(() => this.tipo() === 'FACTURA_ELECTRONICA');

  constructor() {
    this.formulario.controls.tipo.valueChanges.subscribe((tipo) => this.ajustar(tipo));
    this.ajustar(this.formulario.controls.tipo.value);
  }

  /** Los datos digitados solo se validan en la cuenta de cobro. */
  private ajustar(tipo: TipoDocumentoProveedor): void {
    const digitados = [
      'numero',
      'valor',
      'fechaEmision',
      'fechaVencimiento',
      'concepto',
      'proveedorId',
    ] as const;
    for (const campo of digitados) {
      const control = this.formulario.controls[campo];
      if (tipo === 'CUENTA_COBRO') control.enable({ emitEvent: false });
      else control.disable({ emitEvent: false });
    }
    const proveedor = this.formulario.controls.proveedorId;
    proveedor.setValidators(
      tipo === 'CUENTA_COBRO' && this.proveedores().length > 0 ? Validators.required : null,
    );
    proveedor.updateValueAndValidity({ emitEvent: false });
    this.faltaArchivo.set('');
  }

  protected elegir(archivo: File | null, campo: 'factura' | 'documento'): void {
    this.archivos.update((actual) => ({ ...actual, [campo]: archivo }));
    this.faltaArchivo.set('');
  }

  protected radicar(): void {
    if (this.formulario.invalid) return;
    const { factura, documento } = this.archivos();
    const valores = this.formulario.getRawValue();
    if (valores.tipo === 'FACTURA_ELECTRONICA' && !factura) {
      this.faltaArchivo.set('Adjunta el XML o el ZIP de la factura.');
      return;
    }
    if (valores.tipo === 'CUENTA_COBRO' && !documento) {
      this.faltaArchivo.set('Adjunta la cuenta de cobro firmada.');
      return;
    }
    this.enviar.emit({
      tipo: valores.tipo,
      proveedorId: valores.proveedorId || undefined,
      factura,
      documento,
      numero: valores.numero,
      valor: valores.valor,
      fechaEmision: valores.fechaEmision,
      fechaVencimiento: valores.fechaVencimiento,
      concepto: valores.concepto,
    });
  }

  /** La página que lo usa lo limpia cuando la radicación se completa. */
  reiniciar(): void {
    const tipo = this.formulario.controls.tipo.value;
    this.formulario.reset({ tipo, fechaEmision: this.hoy });
    this.archivos.set({ factura: null, documento: null });
    for (const campo of this.elemento.nativeElement.querySelectorAll<HTMLInputElement>(
      'input[type=file]',
    )) {
      campo.value = '';
    }
    this.ajustar(tipo);
  }
}
