import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type {
  CambioPropuesto,
  Configuracion,
  Documento,
  ElementoCatalogo,
  FormatoContable,
  Solicitud,
} from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_FORMATO_CONTABLE } from '../transparencia/etiquetas-transparencia';
import { CuentaFactus } from './cuenta-factus';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';
import { VALIDACION } from '../../shared/validacion';

const CODIGO = /^[A-Za-z0-9-]{1,10}$/;
const CUENTA = /^[0-9]{4,10}$/;
/** Ids de rango de numeración en Factus (entero positivo de PostgreSQL). */
const RANGO_MAXIMO = 2_147_483_647;

/** Contabilidad: software del contador, cuentas del PUC y facturación electrónica. */
@Component({
  selector: 'tc-seccion-contabilidad',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    CuentaFactus,
    SeccionEscalares,
    VALIDACION,
  ],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        La exportación mensual sale en el formato del software del contador. La facturación
        electrónica se emite ante la DIAN con Factus, a nombre del NIT del conjunto: exige el
        concepto tributario del contador (súbelo en Documentos), el IVA y la cuenta de Factus.
        Registra primero la cuenta y luego activa la facturación.
      </p>
      <tc-seccion-escalares
        seccion="CONTABILIDAD"
        prefijo="contabilidad."
        [campos]="campos()"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
      <tc-cuenta-factus
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
      <h3 class="mt-4 text-base">Cuentas del PUC</h3>
      <p class="m-0 text-sm">
        Cada concepto de cobro, categoría de egreso y cuenta base necesita su cuenta para exportar.
        Los canales de recaudo son opcionales: sin cuenta propia usan la de bancos.
      </p>
      @if (!veCatalogo()) {
        <div class="tc-nota">
          <mat-icon aria-hidden="true">lock</mat-icon>
          <p class="m-0">
            Las cuentas del PUC las consultan la administración, el revisor fiscal y el auditor.
            Cuando la administración las cambie, verás las cuentas nuevas en la solicitud que llega
            al consejo.
          </p>
        </div>
      }
      @if (errorCatalogo()) {
        <p class="tc-error" role="alert">{{ errorCatalogo() }}</p>
      }
      <form [formGroup]="formulario" (ngSubmit)="proponer()" class="flex flex-col gap-1">
        <div formArrayName="mapeos" class="flex flex-col gap-1">
          @for (grupo of mapeos.controls; track grupo; let i = $index) {
            <div
              [formGroupName]="i"
              class="grid grid-cols-1 items-center gap-x-3 sm:grid-cols-[2fr_1fr_1fr]"
            >
              <div>
                <div>
                  {{ catalogo()[i].nombre }}
                  @if (catalogo()[i].obligatorio && !grupo.controls.cuenta.value) {
                    <span class="tc-error text-sm">(falta)</span>
                  }
                </div>
                <div class="text-sm opacity-75">{{ catalogo()[i].origenDescripcion }}</div>
              </div>
              <mat-form-field>
                <mat-label>Cuenta</mat-label>
                <input matInput formControlName="cuenta" inputmode="numeric" maxlength="10" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Centro de costo</mat-label>
                <input matInput formControlName="centroCosto" maxlength="20" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
          }
        </div>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        @if (!soloLectura()) {
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              {{ enOperacion() ? 'Enviar cuentas al consejo' : 'Guardar cuentas' }}
            </button>
          </div>
        }
      </form>
    </div>
  `,
})
export class SeccionContabilidad {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly transparencia = inject(TransparenciaApi);
  private readonly registros = inject(RegistrosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);
  private readonly sesion = inject(SesionService);
  /** El catálogo contable solo lo leen la administración, el revisor fiscal y el auditor. */
  protected readonly veCatalogo = computed(() =>
    this.sesion.tieneRol('ADMIN', 'REVISOR_FISCAL', 'AUDITOR'),
  );

  protected readonly catalogo = signal<ElementoCatalogo[]>([]);
  private readonly documentos = signal<Documento[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly errorCatalogo = signal('');
  protected readonly formulario = this.fb.group({
    mapeos: this.fb.array<ReturnType<SeccionContabilidad['grupo']>>([]),
  });

  protected get mapeos(): FormArray<ReturnType<SeccionContabilidad['grupo']>> {
    return this.formulario.controls.mapeos;
  }

  protected readonly campos = computed<readonly CampoEscalar[]>(() => [
    {
      campo: 'formato_exportacion',
      tipo: 'opcion',
      opciones: Object.entries(NOMBRE_FORMATO_CONTABLE) as [FormatoContable, string][],
    },
    { campo: 'comprobante_causacion', tipo: 'texto', patron: CODIGO },
    { campo: 'comprobante_recaudo', tipo: 'texto', patron: CODIGO },
    { campo: 'comprobante_egreso', tipo: 'texto', patron: CODIGO },
    { campo: 'empresa_software', tipo: 'texto', patron: CODIGO },
    {
      campo: 'concepto_tributario',
      tipo: 'opcion',
      anulable: true,
      opciones: this.documentos().map((d) => [d.id, d.titulo] as const),
    },
    { campo: 'porcentaje_iva', tipo: 'porcentaje' },
    { campo: 'facturacion_electronica', tipo: 'booleano' },
    { campo: 'gravar_parqueadero', tipo: 'booleano' },
    { campo: 'gravar_zonas_comunes', tipo: 'booleano' },
    { campo: 'factus_rango_factura', tipo: 'entero', min: 1, max: RANGO_MAXIMO, anulable: true },
    {
      campo: 'factus_rango_nota_credito',
      tipo: 'entero',
      min: 1,
      max: RANGO_MAXIMO,
      anulable: true,
    },
  ]);
  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly pendientes = computed(
    () =>
      new Set(
        (this.configuracion().secciones.find((s) => s.seccion === 'CONTABILIDAD')?.parametros ?? [])
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );

  constructor() {
    effect(() => {
      this.configuracion();
      void this.cargar();
    });
  }

  private grupo(e: ElementoCatalogo) {
    return this.fb.group({
      cuenta: [e.cuenta ?? '', [Validators.pattern(CUENTA)]],
      centroCosto: [e.centroCosto ?? '', [Validators.maxLength(20)]],
    });
  }

  private async cargar(): Promise<void> {
    this.errorCatalogo.set('');
    void this.registros
      .documentos()
      .then((documentos) => this.documentos.set(documentos))
      .catch(() => this.documentos.set([]));
    if (!this.veCatalogo()) return;
    try {
      const catalogo = await this.transparencia.catalogoContable();
      this.catalogo.set(catalogo);
      this.mapeos.clear();
      for (const e of catalogo) {
        const grupo = this.grupo(e);
        const bloqueado =
          this.soloLectura() ||
          this.pendientes().has(e.parametro) ||
          this.configuracion().solicitudOperacion !== null;
        if (bloqueado) grupo.disable();
        this.mapeos.push(grupo);
      }
    } catch (error) {
      this.errorCatalogo.set(mensajeDeError(error));
    }
  }

  private cambios(): CambioPropuesto[] {
    const cambios: CambioPropuesto[] = [];
    this.mapeos.controls.forEach((grupo, i) => {
      if (grupo.disabled) return;
      const e = this.catalogo()[i];
      const cuenta = grupo.controls.cuenta.value.trim();
      const centro = grupo.controls.centroCosto.value.trim();
      if (cuenta === (e.cuenta ?? '') && centro === (e.centroCosto ?? '')) return;
      cambios.push({
        parametro: e.parametro,
        valor: cuenta === '' ? null : { cuenta, centroCosto: centro === '' ? null : centro },
      });
    });
    return cambios;
  }

  protected async proponer(): Promise<void> {
    const cambios = this.cambios();
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, cambios));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
