import { ClipboardModule } from '@angular/cdk/clipboard';
import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';
import { CarteraApi, type PagoManual } from '../../core/api/cartera-api';
import type {
  CanalCuotas,
  EstadoCuentaCartera,
  MediosPagoCuota,
  MetodoPagoCuota,
} from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { formatearPesos, leerMonto, NOMBRE_METODO } from './formato-cartera';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';
import { registrarConfirmandoDuplicado } from './pago-duplicado';

export interface DatosPagoCuota {
  readonly estado: EstadoCuentaCartera;
  readonly medios: MediosPagoCuota;
}

/** Cada forma de pago, dicha como la entiende quien paga. */
const OPCION_CANAL: Record<CanalCuotas, { icono: string; titulo: string; detalle: string }> = {
  WOMPI: {
    icono: 'credit_card',
    titulo: 'Pagar aquí en línea',
    detalle: 'Con PSE, tarjeta, Nequi o Daviplata',
  },
  LLAVE_BRE_B: {
    icono: 'account_balance',
    titulo: 'Transferir desde la app de mi banco',
    detalle: 'Te decimos paso a paso qué escribir',
  },
  COMPROBANTE: {
    icono: 'receipt_long',
    titulo: 'Ya pagué y tengo el comprobante',
    detalle: 'Envía la foto o el PDF del pago',
  },
};

/** Métodos que el residente declara al subir un comprobante (los demás llegan por otros canales). */
const METODOS_COMPROBANTE: readonly MetodoPagoCuota[] = [
  'TRANSFERENCIA',
  'CONSIGNACION',
  'PSE',
  'NEQUI',
  'DAVIPLATA',
  'OTRO',
];

/** Máximo de caracteres de la referencia del pago (el mismo del backend). */
const MAX_REFERENCIA = 60;

/** `elegir`: forma de pago; `instrucciones`: qué hacer en el banco; `avisar`: registrar el pago. */
type Paso = 'elegir' | 'instrucciones' | 'avisar';

/**
 * Pago de la cuota de administración, pensado para quien casi no usa el celular: el valor en
 * grande, una decisión por pantalla, pasos numerados con botones para copiar y un formulario que
 * ya viene lleno (valor y fecha de hoy). Canales: Wompi (redirige al checkout), transferencia a la
 * llave Bre-B o comprobante; los dos últimos quedan en revisión hasta que la administración los
 * aprueba. Devuelve `true` si registró un pago.
 */
@Component({
  selector: 'tc-dialogo-pago-cuota',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    ClipboardModule,
    DatePipe,
    ReactiveFormsModule,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Pagar la administración</h2>
    <mat-dialog-content class="tc-pago">
      <div class="tc-pago-valor">
        <span>Valor a pagar · {{ datos.estado.unidadEtiqueta }}</span>
        <strong>{{ pesos(datos.estado.saldoPendiente) }}</strong>
      </div>

      @switch (paso()) {
        @case ('elegir') {
          <p class="tc-pago-pregunta" id="pago-como">¿Cómo quieres pagar?</p>
          <div class="tc-pago-opciones" role="group" aria-labelledby="pago-como">
            @for (c of datos.medios.canales; track c) {
              <button type="button" class="tc-pago-opcion" (click)="elegir(c)">
                <mat-icon aria-hidden="true">{{ opciones[c].icono }}</mat-icon>
                <span class="tc-pago-opcion-texto">
                  <strong>{{ opciones[c].titulo }}</strong>
                  <span>{{ opciones[c].detalle }}</span>
                </span>
                <mat-icon aria-hidden="true">chevron_right</mat-icon>
              </button>
            }
          </div>
        }

        @case ('instrucciones') {
          @if (canal() === 'WOMPI') {
            <p class="tc-pago-texto">
              Te llevamos a la página segura de Wompi. Allí eliges PSE, tarjeta, Nequi o Daviplata y
              pagas. El pago se aplica solo a tu cuenta.
            </p>
          } @else {
            <ol class="tc-pago-pasos" aria-label="Pasos para transferir">
              <li>
                <p>
                  Abre la app de tu banco y busca <strong>Transferir con llave</strong> o
                  <strong>Bre-B</strong>.
                </p>
              </li>
              <li>
                <p>Escribe esta llave:</p>
                <div class="tc-pago-dato">
                  <strong>{{ datos.medios.llave }}</strong>
                  <button
                    mat-stroked-button
                    type="button"
                    [cdkCopyToClipboard]="datos.medios.llave ?? ''"
                    (cdkCopyToClipboardCopied)="copiado.set('llave')"
                    [attr.aria-label]="'Copiar la llave ' + datos.medios.llave"
                  >
                    <mat-icon>{{ copiado() === 'llave' ? 'check' : 'content_copy' }}</mat-icon>
                    {{ copiado() === 'llave' ? 'Copiada' : 'Copiar' }}
                  </button>
                </div>
                @if (datos.medios.titular) {
                  <p class="tc-pago-ayuda">
                    El banco te mostrará que es de {{ datos.medios.titular }}
                    @if (datos.medios.banco) {
                      ({{ datos.medios.banco }})
                    }
                  </p>
                }
              </li>
              <li>
                <p>Envía este valor:</p>
                <div class="tc-pago-dato">
                  <strong>{{ pesos(datos.estado.saldoPendiente) }}</strong>
                  <button
                    mat-stroked-button
                    type="button"
                    [cdkCopyToClipboard]="soloNumero(datos.estado.saldoPendiente)"
                    (cdkCopyToClipboardCopied)="copiado.set('valor')"
                    aria-label="Copiar el valor"
                  >
                    <mat-icon>{{ copiado() === 'valor' ? 'check' : 'content_copy' }}</mat-icon>
                    {{ copiado() === 'valor' ? 'Copiado' : 'Copiar' }}
                  </button>
                </div>
              </li>
              <li>
                <p>En la descripción o el mensaje escribe:</p>
                <div class="tc-pago-dato">
                  <strong>{{ datos.estado.referenciaPago }}</strong>
                  <button
                    mat-stroked-button
                    type="button"
                    [cdkCopyToClipboard]="datos.estado.referenciaPago"
                    (cdkCopyToClipboardCopied)="copiado.set('referencia')"
                    aria-label="Copiar la referencia"
                  >
                    <mat-icon>{{ copiado() === 'referencia' ? 'check' : 'content_copy' }}</mat-icon>
                    {{ copiado() === 'referencia' ? 'Copiada' : 'Copiar' }}
                  </button>
                </div>
                <p class="tc-pago-ayuda">
                  Así sabemos que el pago es de {{ datos.estado.unidadEtiqueta }}.
                </p>
              </li>
              <li>
                <p>
                  Cuando termines, vuelve aquí y toca <strong>Ya hice la transferencia</strong>.
                </p>
              </li>
            </ol>
          }
        }

        @case ('avisar') {
          @if (!editando()) {
            <p class="tc-pago-texto">
              Pagaste <strong>{{ montoTexto() }}</strong>
              {{ formulario.controls.fechaPago.value === hoy ? 'hoy,' : 'el' }}
              <strong>{{ formulario.controls.fechaPago.value | date: "d 'de' MMMM" }}</strong>.
            </p>
            <button mat-button type="button" class="self-start" (click)="editando.set(true)">
              <mat-icon>edit</mat-icon> Pagué otro valor u otro día
            </button>
          }
          <!-- El valor, el día y el método vienen llenos y se ocultan hasta que se pide cambiarlos;
               en Bre-B el número de la transacción siempre se ve: el backend lo exige. -->
          <form
            [formGroup]="formulario"
            class="grid grid-cols-1 gap-x-3 sm:grid-cols-2"
            [hidden]="!editando() && canal() !== 'LLAVE_BRE_B'"
          >
            <mat-form-field [hidden]="!editando()">
              <mat-label>Valor que pagaste</mat-label>
              <input tcPesos="texto" matInput formControlName="monto" />
              <span matTextPrefix>$&nbsp;</span>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field [hidden]="!editando()">
              <mat-label>Día en que pagaste</mat-label>
              <input
                matInput
                [matDatepicker]="selectorFecha1"
                formControlName="fechaPago"
                [max]="hoy"
              />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            @if (canal() === 'COMPROBANTE') {
              <mat-form-field [hidden]="!editando()">
                <mat-label>Cómo pagaste</mat-label>
                <mat-select formControlName="metodo">
                  @for (m of metodos; track m) {
                    <mat-option [value]="m">{{ nombreMetodo[m] }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            }
            <mat-form-field [hidden]="!editando() && canal() !== 'LLAVE_BRE_B'">
              <mat-label>
                {{
                  canal() === 'LLAVE_BRE_B'
                    ? 'Número de la transacción'
                    : 'Número de la transacción (opcional)'
                }}
              </mat-label>
              <input
                matInput
                formControlName="referencia"
                [maxlength]="maxReferencia"
                [required]="canal() === 'LLAVE_BRE_B'"
              />
              @if (canal() === 'LLAVE_BRE_B') {
                <mat-hint>Lo ves en el comprobante que te muestra tu banco</mat-hint>
              }
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </form>
          <tc-campo-archivo
            [etiqueta]="
              canal() === 'COMPROBANTE'
                ? 'Foto o PDF del comprobante'
                : 'Foto del comprobante (si la tienes)'
            "
            accept="application/pdf,image/png,image/jpeg"
            [obligatorio]="canal() === 'COMPROBANTE'"
            [(archivo)]="archivo"
          />
          <p class="tc-pago-ayuda">
            La administración revisa el pago y te envía el recibo. No tienes que hacer nada más.
          </p>
        }
      }
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions class="tc-pago-acciones">
      @if (puedeVolver()) {
        <button mat-button type="button" (click)="volver()">
          <mat-icon>arrow_back</mat-icon> Volver
        </button>
      } @else {
        <button mat-button type="button" [mat-dialog-close]="false">Cancelar</button>
      }
      @switch (paso()) {
        @case ('instrucciones') {
          @if (canal() === 'WOMPI') {
            <button
              mat-flat-button
              type="button"
              [disabled]="enviando() || datos.estado.saldoPendiente <= 0"
              (click)="irAWompi()"
            >
              Pagar {{ pesos(datos.estado.saldoPendiente) }} en línea
            </button>
          } @else {
            <button mat-flat-button type="button" (click)="paso.set('avisar')">
              Ya hice la transferencia
            </button>
          }
        }
        @case ('avisar') {
          <button
            mat-flat-button
            type="button"
            [disabled]="enviando() || !puedeEnviar()"
            (click)="enviar()"
          >
            {{ canal() === 'COMPROBANTE' ? 'Enviar comprobante' : 'Avisar que ya pagué' }}
          </button>
        }
      }
    </mat-dialog-actions>
  `,
  styles: `
    .tc-pago {
      display: flex;
      flex-direction: column;
      gap: 1rem;
      font: var(--mat-sys-body-large);
    }
    .tc-pago-valor {
      display: grid;
      padding: 0.75rem 1rem;
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
      span {
        font: var(--mat-sys-label-large);
      }
      strong {
        font: var(--mat-sys-display-small);
        font-variant-numeric: tabular-nums;
      }
    }
    .tc-pago-pregunta {
      margin: 0;
      font: var(--mat-sys-title-medium);
    }
    .tc-pago-texto,
    .tc-pago-pasos p {
      margin: 0;
      text-wrap: pretty;
    }
    .tc-pago-opciones {
      display: grid;
      gap: 0.75rem;
    }
    .tc-pago-opcion {
      display: flex;
      gap: 1rem;
      align-items: center;
      min-height: 4.5rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline);
      border-radius: var(--mat-sys-corner-medium);
      background: var(--mat-sys-surface);
      color: var(--mat-sys-on-surface);
      font: inherit;
      text-align: start;
      cursor: pointer;
      &:hover {
        background: var(--mat-sys-surface-container-high);
      }
      &:focus-visible {
        outline: 3px solid var(--mat-sys-primary);
        outline-offset: 2px;
      }
      > mat-icon:first-child {
        color: var(--mat-sys-primary);
      }
    }
    .tc-pago-opcion-texto {
      display: grid;
      flex: 1;
      strong {
        font: var(--mat-sys-title-medium);
      }
      span {
        color: var(--mat-sys-on-surface-variant);
        font: var(--mat-sys-body-medium);
      }
    }
    .tc-pago-pasos {
      display: grid;
      gap: 1rem;
      margin: 0;
      padding: 0;
      list-style: none;
      counter-reset: paso;
      li {
        position: relative;
        display: grid;
        gap: 0.375rem;
        padding-inline-start: 2.75rem;
        counter-increment: paso;
        &::before {
          content: counter(paso);
          position: absolute;
          inset-inline-start: 0;
          display: grid;
          place-items: center;
          width: 2rem;
          height: 2rem;
          border-radius: 50%;
          background: var(--mat-sys-primary);
          color: var(--mat-sys-on-primary);
          font: var(--mat-sys-title-medium);
        }
      }
    }
    .tc-pago-dato {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem 1rem;
      align-items: center;
      justify-content: space-between;
      padding: 0.5rem 0.5rem 0.5rem 1rem;
      border-radius: var(--mat-sys-corner-small);
      background: var(--mat-sys-surface-container-high);
      strong {
        font: var(--mat-sys-headline-small);
        font-variant-numeric: tabular-nums;
        overflow-wrap: anywhere;
      }
    }
    .tc-pago-ayuda {
      margin: 0;
      color: var(--mat-sys-on-surface-variant);
      font: var(--mat-sys-body-medium);
    }
    .tc-pago-acciones {
      justify-content: space-between;
      button {
        min-height: 3rem;
      }
    }
  `,
})
export class DialogoPagoCuota {
  protected readonly datos = inject<DatosPagoCuota>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoPagoCuota, boolean>>(MatDialogRef);
  private readonly api = inject(CarteraApi);
  private readonly dialogo = inject(MatDialog);
  protected readonly opciones = OPCION_CANAL;
  protected readonly metodos = METODOS_COMPROBANTE;
  protected readonly nombreMetodo = NOMBRE_METODO;
  protected readonly pesos = formatearPesos;
  protected readonly hoy = aFechaLocal(new Date());
  /** Con una sola forma de pago no se pregunta: se va directo a ella. */
  private readonly unico = this.datos.medios.canales.length === 1;
  protected readonly canal = signal<CanalCuotas | null>(
    this.unico ? this.datos.medios.canales[0] : null,
  );
  protected readonly paso = signal<Paso>(this.unico ? this.pasoInicial(this.canal()) : 'elegir');
  protected readonly copiado = signal<'llave' | 'valor' | 'referencia' | null>(null);
  protected readonly editando = signal(false);
  protected readonly enviando = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly archivo = signal<File | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    monto: [
      this.datos.estado.saldoPendiente > 0 ? String(this.datos.estado.saldoPendiente) : '',
      Validators.required,
    ],
    fechaPago: [this.hoy, Validators.required],
    metodo: ['TRANSFERENCIA' as MetodoPagoCuota, Validators.required],
    referencia: ['', Validators.maxLength(MAX_REFERENCIA)],
  });
  protected readonly maxReferencia = MAX_REFERENCIA;
  protected readonly puedeVolver = computed(() => {
    const paso = this.paso();
    if (paso === 'elegir') return false;
    return !this.unico || (paso === 'avisar' && this.canal() === 'LLAVE_BRE_B');
  });

  constructor() {
    this.ajustarReferencia(this.canal());
  }

  private pasoInicial(canal: CanalCuotas | null): Paso {
    return canal === 'COMPROBANTE' ? 'avisar' : 'instrucciones';
  }

  /** En Bre-B la referencia de la transferencia es obligatoria (así se concilia con el banco). */
  private ajustarReferencia(canal: CanalCuotas | null): void {
    const control = this.formulario.controls.referencia;
    control.setValidators(
      canal === 'LLAVE_BRE_B'
        ? [Validators.required, Validators.maxLength(MAX_REFERENCIA)]
        : Validators.maxLength(MAX_REFERENCIA),
    );
    control.updateValueAndValidity();
  }

  protected elegir(canal: CanalCuotas): void {
    this.canal.set(canal);
    this.ajustarReferencia(canal);
    this.error.set(null);
    this.paso.set(this.pasoInicial(canal));
  }

  protected volver(): void {
    this.error.set(null);
    if (this.paso() === 'avisar' && this.canal() === 'LLAVE_BRE_B') {
      this.paso.set('instrucciones');
    } else {
      this.paso.set('elegir');
      this.canal.set(null);
    }
  }

  protected soloNumero(valor: number): string {
    return String(valor);
  }

  protected montoTexto(): string {
    const monto = leerMonto(this.formulario.controls.monto.value);
    return monto === null ? this.formulario.controls.monto.value : this.pesos(monto);
  }

  protected puedeEnviar(): boolean {
    if (this.formulario.invalid) return false;
    return this.canal() !== 'COMPROBANTE' || this.archivo() !== null;
  }

  protected async irAWompi(): Promise<void> {
    this.enviando.set(true);
    this.error.set(null);
    try {
      const enlace = await this.api.pagarWompi(this.datos.estado.unidadId, null);
      window.location.assign(enlace.url);
    } catch (e) {
      this.error.set(mensajeDeError(e));
      this.enviando.set(false);
    }
  }

  protected async enviar(): Promise<void> {
    const canal = this.canal();
    if (!canal || canal === 'WOMPI' || !this.puedeEnviar()) return;
    const valores = this.formulario.getRawValue();
    const monto = leerMonto(valores.monto);
    if (monto === null) {
      this.editando.set(true);
      this.error.set('Escribe el valor que pagaste en pesos, sin decimales.');
      return;
    }
    this.enviando.set(true);
    this.error.set(null);
    try {
      const archivo = this.archivo();
      const registrado = await registrarConfirmandoDuplicado(this.dialogo, (confirmarDuplicado) => {
        const pago: PagoManual = {
          unidadId: this.datos.estado.unidadId,
          monto,
          fechaPago: valores.fechaPago,
          referencia: valores.referencia.trim() || null,
          cuentaCobroId: null,
          confirmarDuplicado,
        };
        return canal === 'COMPROBANTE' && archivo
          ? this.api.registrarComprobante(pago, valores.metodo, archivo)
          : this.api.registrarPagoLlave(pago, archivo);
      });
      if (registrado !== null) this.ref.close(true);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.enviando.set(false);
    }
  }
}

export async function pagarCuota(dialogo: MatDialog, datos: DatosPagoCuota): Promise<boolean> {
  const ref = dialogo.open<DialogoPagoCuota, DatosPagoCuota, boolean>(DialogoPagoCuota, {
    data: datos,
    width: '36rem',
    maxWidth: '96vw',
  });
  return (await firstValueFrom(ref.afterClosed())) === true;
}
