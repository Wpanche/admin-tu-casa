import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { GestionApi } from '../../core/api/gestion-api';
import type { Contrato, Poliza, Proveedor, TipoPoliza } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_POLIZA } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../parqueaderos/estado-celda';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

/** Días entre hoy y una fecha `YYYY-MM-DD` (negativo si ya pasó). */
export function diasHasta(fecha: string, hoy: string): number {
  return Math.round((Date.parse(`${fecha}T00:00:00`) - Date.parse(`${hoy}T00:00:00`)) / 86_400_000);
}

/** Contratos con proveedores: documento, vigencia, renovación y alerta de vencimiento. */
@Component({
  selector: 'tc-contratos',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    @if (esAdmin()) {
      <form
        [formGroup]="formulario"
        (ngSubmit)="crear()"
        class="flex max-w-4xl flex-col gap-1 pt-4"
      >
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Proveedor</mat-label>
            <mat-select formControlName="proveedorId">
              @for (p of activos(); track p.id) {
                <mat-option [value]="p.id">{{ p.nombre }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-[2]">
            <mat-label>Objeto del contrato</mat-label>
            <input matInput formControlName="objeto" maxlength="500" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Inicio</mat-label>
            <input matInput [matDatepicker]="selectorFecha1" formControlName="inicio" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Fin</mat-label>
            <input matInput [matDatepicker]="selectorFecha2" formControlName="fin" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
            <mat-datepicker #selectorFecha2 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Valor mensual (opcional)</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input tcPesos matInput formControlName="valorMensual" min="0" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="w-40">
            <mat-label>Cotizaciones recibidas</mat-label>
            <input matInput type="number" formControlName="cotizaciones" min="0" max="20" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="w-40">
            <mat-label>Alertar días antes</mat-label>
            <input matInput type="number" formControlName="diasAlerta" min="1" max="365" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <mat-checkbox formControlName="renovacionAutomatica">Renovación automática</mat-checkbox>
          <tc-campo-archivo
            class="basis-full"
            etiqueta="Contrato firmado"
            accept="application/pdf"
            [obligatorio]="true"
            [(archivo)]="documento"
          />
          <span class="flex-1"></span>
          <button mat-flat-button type="submit" [disabled]="!documento() || ocupado()">
            Registrar contrato
          </button>
        </div>
      </form>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por proveedor u objeto" />
    <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Contratos" tabindex="0">
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col" tcColumna="proveedor" [tabla]="tabla">Proveedor</th>
            <th scope="col" tcColumna="objeto" [tabla]="tabla">Objeto</th>
            <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
            <th scope="col" tcColumna="valor" [tabla]="tabla">Valor mensual</th>
            <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
            <th scope="col"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (c of tabla.filas(); track c.id) {
            <tr>
              <td>{{ c.proveedorNombre }}</td>
              <td>{{ c.objeto }}</td>
              <td>{{ c.inicio | date: 'dd/MM/yyyy' }} – {{ c.fin | date: 'dd/MM/yyyy' }}</td>
              <td>{{ c.valorMensual === null ? '—' : pesos(c.valorMensual) }}</td>
              <td>
                @if (c.terminadoEn) {
                  Terminado
                } @else if (dias(c.fin) < 0 && c.renovacionAutomatica) {
                  <!-- Se renueva solo: pasada la fecha de fin sigue vigente hasta que se termine. -->
                  Renovado automáticamente
                } @else if (dias(c.fin) < 0) {
                  <span class="tc-error">Vencido</span>
                } @else if (dias(c.fin) <= c.diasAlerta) {
                  <span class="tc-error">Vence en {{ dias(c.fin) }} días</span>
                } @else {
                  Vigente
                }
                @if (c.renovacionAutomatica && !c.terminadoEn && dias(c.fin) >= 0) {
                  <br /><span class="text-sm">Renovación automática</span>
                }
              </td>
              <td class="whitespace-nowrap">
                <button mat-button type="button" (click)="descargar(c)">Documento</button>
                @if (esAdmin() && !c.terminadoEn) {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="terminar(c)">
                    Terminar
                  </button>
                }
              </td>
            </tr>
          } @empty {
            @if (contratos().length === 0) {
              <tr>
                <td colspan="6">Sin contratos registrados.</td>
              </tr>
            }
          }
        </tbody>
      </table>
    </div>
  `,
})
export class Contratos {
  readonly contratos = input.required<Contrato[]>();
  readonly proveedores = input.required<Proveedor[]>();
  readonly cambio = output<void>();

  private readonly api = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly pesos = pesos;
  private readonly hoy = aFechaLocal(new Date());
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly activos = computed(() => this.proveedores().filter((p) => p.activo));
  protected readonly tabla = new FiltroTabla<Contrato>(this.contratos, [
    { clave: 'proveedor', titulo: 'Proveedor', valor: (c) => c.proveedorNombre },
    { clave: 'objeto', titulo: 'Objeto', valor: (c) => c.objeto, filtro: 'texto' },
    // Vigencia: se ordena por la fecha de fin.
    { clave: 'vigencia', titulo: 'Vigencia', valor: (c) => c.fin, filtro: 'ninguno' },
    { clave: 'valor', titulo: 'Valor mensual', valor: (c) => c.valorMensual, filtro: 'ninguno' },
    { clave: 'estado', titulo: 'Estado', valor: (c) => this.estadoContrato(c) },
  ]);
  protected readonly documento = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    proveedorId: ['', Validators.required],
    objeto: ['', [Validators.required, Validators.maxLength(500)]],
    inicio: ['', Validators.required],
    fin: ['', Validators.required],
    valorMensual: [null as number | null, Validators.min(0)],
    cotizaciones: [null as number | null, [Validators.min(0), Validators.max(20)]],
    diasAlerta: [30, [Validators.required, Validators.min(1), Validators.max(365)]],
    renovacionAutomatica: [false],
  });

  protected dias(fecha: string): number {
    return diasHasta(fecha, this.hoy);
  }

  /** El mismo texto de la columna Estado, para buscar y filtrar. */
  private estadoContrato(c: Contrato): string {
    const dias = this.dias(c.fin);
    if (c.terminadoEn) return 'Terminado';
    if (dias < 0) return c.renovacionAutomatica ? 'Renovado automáticamente' : 'Vencido';
    return dias <= c.diasAlerta ? `Vence en ${dias} días` : 'Vigente';
  }

  protected async crear(): Promise<void> {
    const documento = this.documento();
    if (!documento) return;
    const v = this.formulario.getRawValue();
    await this.ejecutar(async () => {
      await this.api.crearContrato(
        {
          ...v,
          objeto: v.objeto.trim(),
          diasAlerta: Number(v.diasAlerta),
          valorMensual:
            v.valorMensual === null || String(v.valorMensual) === ''
              ? null
              : Number(v.valorMensual),
          cotizaciones:
            v.cotizaciones === null || String(v.cotizaciones) === ''
              ? null
              : Number(v.cotizaciones),
        },
        documento,
      );
      this.formulario.reset();
      this.documento.set(null);
    });
  }

  protected async terminar(c: Contrato): Promise<void> {
    await this.ejecutar(() => this.api.terminarContrato(c.id));
  }

  protected async descargar(c: Contrato): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.documentoContrato(c.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async ejecutar(accion: () => Promise<unknown>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      this.cambio.emit();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}

/**
 * Pólizas del conjunto (Ley 675 art. 15). La renovación es explícita: la nueva póliza indica a
 * cuál reemplaza (del mismo tipo; puede conservar el número) y la anterior deja de alertar.
 */
@Component({
  selector: 'tc-polizas',
  imports: [
    SELECTOR_FECHA,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    TABLA_FILTRABLE,
  ],
  template: `
    @if (esAdmin()) {
      <form
        [formGroup]="formulario"
        (ngSubmit)="crear()"
        class="flex max-w-4xl flex-col gap-1 pt-4"
      >
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Tipo</mat-label>
            <mat-select formControlName="tipo">
              @for (t of listaTipos; track t) {
                <mat-option [value]="t">{{ tipos[t] }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Aseguradora</mat-label>
            <input matInput formControlName="aseguradora" maxlength="150" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Número de póliza</mat-label>
            <input matInput formControlName="numero" maxlength="80" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Valor asegurado</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input tcPesos matInput formControlName="valorAsegurado" min="1" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Inicio</mat-label>
            <input matInput [matDatepicker]="selectorFecha3" formControlName="inicio" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha3" />
            <mat-datepicker #selectorFecha3 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Vence</mat-label>
            <input matInput [matDatepicker]="selectorFecha4" formControlName="vence" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha4" />
            <mat-datepicker #selectorFecha4 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Renueva a</mat-label>
            <mat-select formControlName="reemplazaAId">
              <mat-option value="">Ninguna (póliza nueva)</mat-option>
              @for (p of renovables(); track p.id) {
                <mat-option [value]="p.id"
                  >{{ tipos[p.tipo] }} · {{ p.numero }} (vence
                  {{ p.vence | date: 'dd/MM/yyyy' }})</mat-option
                >
              }
            </mat-select>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <tc-campo-archivo
            class="basis-full"
            etiqueta="Póliza"
            accept="application/pdf"
            [obligatorio]="true"
            [(archivo)]="documento"
          />
          <span class="flex-1"></span>
          <button mat-flat-button type="submit" [disabled]="!documento() || ocupado()">
            Registrar póliza
          </button>
        </div>
        <p class="m-0 text-sm">
          Se avisa a la administración y al consejo 60, 30 y 7 días antes del vencimiento y el día
          que vence.
        </p>
      </form>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por aseguradora o número" />
    <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Pólizas" tabindex="0">
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
            <th scope="col" tcColumna="aseguradora" [tabla]="tabla">Aseguradora</th>
            <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tabla">Valor asegurado</th>
            <th scope="col" tcColumna="vigencia" [tabla]="tabla">Vigencia</th>
            <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
            <th scope="col"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (p of tabla.filas(); track p.id) {
            <tr>
              <td>{{ tipos[p.tipo] }}</td>
              <td>
                {{ p.aseguradora }}<br /><span class="font-mono text-sm">{{ p.numero }}</span>
              </td>
              <td class="tc-num">{{ pesos(p.valorAsegurado) }}</td>
              <td>{{ p.inicio | date: 'dd/MM/yyyy' }} – {{ p.vence | date: 'dd/MM/yyyy' }}</td>
              <td>
                @if (p.reemplazadaPorId) {
                  Renovada
                } @else if (dias(p.vence) < 0) {
                  <span class="tc-error">Vencida</span>
                } @else if (dias(p.vence) <= 60) {
                  <span class="tc-error">Vence en {{ dias(p.vence) }} días</span>
                } @else {
                  Vigente
                }
              </td>
              <td><button mat-button type="button" (click)="descargar(p)">Documento</button></td>
            </tr>
          } @empty {
            @if (polizas().length === 0) {
              <tr>
                <td colspan="6">Sin pólizas registradas.</td>
              </tr>
            }
          }
        </tbody>
      </table>
    </div>
  `,
})
export class Polizas {
  readonly polizas = input.required<Poliza[]>();
  readonly cambio = output<void>();

  private readonly api = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipos = NOMBRE_TIPO_POLIZA;
  protected readonly listaTipos = Object.keys(NOMBRE_TIPO_POLIZA) as TipoPoliza[];
  protected readonly pesos = pesos;
  private readonly hoy = aFechaLocal(new Date());
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly documento = signal<File | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['AREAS_COMUNES' as TipoPoliza, Validators.required],
    aseguradora: ['', [Validators.required, Validators.maxLength(150)]],
    numero: ['', [Validators.required, Validators.maxLength(80)]],
    valorAsegurado: [0, [Validators.required, Validators.min(1)]],
    inicio: ['', Validators.required],
    vence: ['', Validators.required],
    reemplazaAId: [''],
  });
  /** Pólizas que aún no se han renovado: la nueva las reemplaza (mismo tipo, vence después). */
  protected readonly renovables = computed(() => this.polizas().filter((p) => !p.reemplazadaPorId));
  protected readonly tabla = new FiltroTabla<Poliza>(
    this.polizas,
    [
      { clave: 'tipo', titulo: 'Tipo', valor: (p) => NOMBRE_TIPO_POLIZA[p.tipo] },
      { clave: 'aseguradora', titulo: 'Aseguradora', valor: (p) => p.aseguradora },
      {
        clave: 'valor',
        titulo: 'Valor asegurado',
        valor: (p) => p.valorAsegurado,
        filtro: 'ninguno',
      },
      // Vigencia: se ordena por la fecha de vencimiento.
      { clave: 'vigencia', titulo: 'Vigencia', valor: (p) => p.vence, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => this.estadoPoliza(p) },
    ],
    (p) => p.numero,
  );

  protected dias(fecha: string): number {
    return diasHasta(fecha, this.hoy);
  }

  /** El mismo texto de la columna Estado, para buscar y filtrar. */
  private estadoPoliza(p: Poliza): string {
    const dias = this.dias(p.vence);
    if (p.reemplazadaPorId) return 'Renovada';
    if (dias < 0) return 'Vencida';
    return dias <= 60 ? `Vence en ${dias} días` : 'Vigente';
  }

  protected async crear(): Promise<void> {
    const documento = this.documento();
    if (!documento) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      await this.api.crearPoliza(
        {
          ...v,
          aseguradora: v.aseguradora.trim(),
          numero: v.numero.trim(),
          valorAsegurado: Number(v.valorAsegurado),
          reemplazaAId: v.reemplazaAId || null,
        },
        documento,
      );
      this.formulario.reset();
      this.documento.set(null);
      this.cambio.emit();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async descargar(p: Poliza): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.documentoPoliza(p.id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
