import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

const PARAMETRO = 'contabilidad.factus_cuenta';

type ModoFactus = 'PRUEBAS' | 'PRODUCCION';

const NOMBRE_MODO: Record<ModoFactus, string> = {
  PRUEBAS: 'Pruebas (habilitación DIAN)',
  PRODUCCION: 'Producción',
};

/** Lo que el backend muestra de la cuenta: el ambiente y una pista, nunca los secretos. */
interface CuentaRegistrada {
  readonly modo: ModoFactus;
  readonly pista: string | null;
}

function esCuenta(valor: unknown): valor is CuentaRegistrada {
  return typeof valor === 'object' && valor !== null && 'modo' in valor;
}

/**
 * Cuenta del conjunto en Factus (proveedor tecnológico de facturación electrónica). Las
 * credenciales son de solo escritura: se guardan en Secrets Manager y se prueban contra
 * Factus antes de aprobarse.
 */
@Component({
  selector: 'tc-cuenta-factus',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <fieldset class="mt-4 flex flex-col gap-1 rounded-lg border border-solid p-3">
      <legend class="px-1 font-medium">Cuenta de Factus</legend>
      <p class="m-0 text-sm">
        @if (registrada(); as c) {
          Cuenta registrada en {{ nombreModo[c.modo] }}
          @if (c.pista) {
            (<code>{{ c.pista }}</code
            >)
          }
          .
        } @else {
          No hay cuenta registrada. Factus crea una cuenta por NIT: solicita las credenciales de API
          del conjunto y la resolución de numeración de la DIAN.
        }
        @if (pendiente()) {
          <strong>Hay un cambio pendiente de aprobación.</strong>
        }
      </p>
      @if (!bloqueado()) {
        <form [formGroup]="formulario" (ngSubmit)="guardar()" class="mt-2 flex flex-col gap-1">
          <mat-form-field>
            <mat-label>Ambiente</mat-label>
            <mat-select formControlName="modo">
              @for (m of modos; track m[0]) {
                <mat-option [value]="m[0]">{{ m[1] }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Client ID</mat-label>
            <input matInput formControlName="clientId" autocomplete="off" spellcheck="false" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Client secret</mat-label>
            <input
              matInput
              type="password"
              formControlName="clientSecret"
              autocomplete="new-password"
              spellcheck="false"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Usuario (correo de la cuenta)</mat-label>
            <input matInput formControlName="usuario" autocomplete="off" spellcheck="false" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Contraseña</mat-label>
            <input
              matInput
              type="password"
              formControlName="contrasena"
              autocomplete="new-password"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <p class="m-0 text-sm">
            Las credenciales nunca se muestran. Al guardarlas se comprueban con Factus junto con los
            rangos de numeración configurados.
          </p>
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          <div class="flex flex-wrap gap-2">
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              {{ registrada() ? 'Reemplazar cuenta' : 'Registrar cuenta' }}
            </button>
            @if (registrada()) {
              <button mat-button type="button" [disabled]="ocupado()" (click)="quitar()">
                Quitar cuenta
              </button>
            }
          </div>
        </form>
      }
    </fieldset>
  `,
})
export class CuentaFactus {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly nombreModo = NOMBRE_MODO;
  protected readonly modos = Object.entries(NOMBRE_MODO) as [ModoFactus, string][];
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    modo: ['PRUEBAS' as ModoFactus, Validators.required],
    clientId: ['', [Validators.required, Validators.maxLength(200)]],
    clientSecret: ['', [Validators.required, Validators.maxLength(500)]],
    usuario: ['', [Validators.required, Validators.email]],
    contrasena: ['', [Validators.required, Validators.maxLength(200)]],
  });

  private readonly parametro = computed(() =>
    this.configuracion()
      .secciones.find((s) => s.seccion === 'CONTABILIDAD')
      ?.parametros.find((p) => p.parametro === PARAMETRO),
  );
  protected readonly registrada = computed(() => {
    const valor = this.parametro()?.valor;
    return esCuenta(valor) ? valor : null;
  });
  protected readonly pendiente = computed(() => this.parametro()?.pendiente === true);
  protected readonly bloqueado = computed(
    () =>
      this.soloLectura() || this.pendiente() || this.configuracion().solicitudOperacion !== null,
  );
  private readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');

  constructor() {
    effect(() => {
      const actual = this.registrada();
      if (actual) this.formulario.controls.modo.setValue(actual.modo);
    });
  }

  protected async guardar(): Promise<void> {
    const v = this.formulario.getRawValue();
    await this.proponer({
      modo: v.modo,
      clientId: v.clientId.trim(),
      clientSecret: v.clientSecret.trim(),
      usuario: v.usuario.trim(),
      contrasena: v.contrasena,
    });
  }

  protected async quitar(): Promise<void> {
    await this.proponer(null);
  }

  private async proponer(valor: Record<string, string> | null): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      const solicitud = await this.api.proponer(motivo, [{ parametro: PARAMETRO, valor }]);
      this.formulario.reset({ modo: this.formulario.controls.modo.value });
      this.propuesta.emit(solicitud);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
