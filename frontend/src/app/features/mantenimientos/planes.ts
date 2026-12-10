import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { GestionApi } from '../../core/api/gestion-api';
import type {
  ActivoMantenimiento,
  Ejecucion,
  PlanMantenimiento,
  Proveedor,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { diasHasta } from './contratos-polizas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { CampoArchivo } from '../../shared/campo-archivo';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

/**
 * Activos (ascensores, bombas, extintores…), planes de mantenimiento preventivo y su bitácora
 * de ejecuciones. Un activo que exige certificación no registra ejecuciones sin certificado.
 */
@Component({
  selector: 'tc-planes',
  imports: [SELECTOR_FECHA, CampoArchivo, 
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
    <h3 class="mt-4 text-base">Activos</h3>
    @if (esAdmin()) {
      <form
        [formGroup]="activo"
        (ngSubmit)="guardarActivo()"
        class="flex max-w-4xl flex-wrap items-center gap-3"
      >
        <mat-form-field class="flex-1">
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" maxlength="150" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Tipo</mat-label>
          <input matInput formControlName="tipo" maxlength="80" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Ubicación (opcional)</mat-label>
          <input matInput formControlName="ubicacion" maxlength="150" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-checkbox formControlName="requiereCertificacion">Exige certificación</mat-checkbox>
        @if (activoEditado()) {
          <mat-checkbox formControlName="activo">En uso</mat-checkbox>
          <button mat-button type="button" (click)="limpiarActivo()">Cancelar</button>
        }
        <button mat-flat-button type="submit" [disabled]="ocupado()">
          {{ activoEditado() ? 'Guardar' : 'Agregar activo' }}
        </button>
      </form>
    }
    <ul class="max-w-4xl">
      @for (a of activos(); track a.id) {
        <li>
          <strong>{{ a.nombre }}</strong> · {{ a.tipo }}
          @if (a.ubicacion) {
            · {{ a.ubicacion }}
          }
          @if (a.requiereCertificacion) {
            · exige certificación
          }
          @if (!a.activo) {
            · fuera de uso
          }
          @if (esAdmin()) {
            <button mat-button type="button" (click)="editarActivo(a)">Editar</button>
          }
        </li>
      } @empty {
        <li>Sin activos registrados.</li>
      }
    </ul>

    <h3 class="mt-4 text-base">Planes de mantenimiento</h3>
    @if (esAdmin() && activos().length > 0) {
      <form [formGroup]="plan" (ngSubmit)="guardarPlan()" class="flex max-w-4xl flex-col gap-1">
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Activo</mat-label>
            <mat-select formControlName="activoId">
              @for (a of activosEnUso(); track a.id) {
                <mat-option [value]="a.id">{{ a.nombre }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-[2]">
            <mat-label>Actividad</mat-label>
            <input matInput formControlName="actividad" maxlength="300" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Proveedor (opcional)</mat-label>
            <mat-select formControlName="proveedorId">
              <mat-option [value]="null">Sin proveedor</mat-option>
              @for (p of proveedoresActivos(); track p.id) {
                <mat-option [value]="p.id">{{ p.nombre }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap items-center gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Cada cuántos días</mat-label>
            <input matInput type="number" formControlName="frecuenciaDias" min="1" max="3650" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Próxima fecha</mat-label>
            <input matInput [matDatepicker]="selectorFecha1" formControlName="proximaFecha" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Alertar días antes</mat-label>
            <input matInput type="number" formControlName="diasAlerta" min="1" max="365" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          @if (planEditado()) {
            <mat-checkbox formControlName="activo">Activo</mat-checkbox>
            <button mat-button type="button" (click)="limpiarPlan()">Cancelar</button>
          }
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ planEditado() ? 'Guardar' : 'Agregar plan' }}
          </button>
        </div>
      </form>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por activo o actividad" />
    <div class="tc-tabla-contenedor mt-2" role="region" aria-label="Planes de mantenimiento" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col" tcColumna="activo" [tabla]="tabla">Activo</th>
          <th scope="col" tcColumna="actividad" [tabla]="tabla">Actividad</th>
          <th scope="col" tcColumna="frecuencia" [tabla]="tabla">Frecuencia</th>
          <th scope="col" tcColumna="proxima" [tabla]="tabla">Próxima</th>
          <th scope="col"><span class="sr-only">Acciones</span></th>
        </tr>
      </thead>
      <tbody>
        @for (p of tabla.filas(); track p.id) {
          <tr>
            <td>{{ p.activoNombre }}</td>
            <td>
              {{ p.actividad }}
              @if (p.proveedorNombre) {
                <br /><span class="text-sm">{{ p.proveedorNombre }}</span>
              }
            </td>
            <td>Cada {{ p.frecuenciaDias }} días</td>
            <td>
              {{ p.proximaFecha | date: 'dd/MM/yyyy' }}
              @if (!p.activo) {
                <br /><span class="text-sm">Plan inactivo</span>
              } @else if (dias(p.proximaFecha) < 0) {
                <br /><span class="tc-error text-sm">Vencido</span>
              } @else if (dias(p.proximaFecha) <= p.diasAlerta) {
                <br /><span class="tc-error text-sm">En {{ dias(p.proximaFecha) }} días</span>
              }
            </td>
            <td class="whitespace-nowrap">
              <button mat-button type="button" (click)="verBitacora(p)">Bitácora</button>
              @if (esAdmin()) {
                <button mat-button type="button" (click)="editarPlan(p)">Editar</button>
              }
            </td>
          </tr>
        } @empty {
          @if (planes().length === 0) {
            <tr>
              <td colspan="5">Sin planes de mantenimiento.</td>
            </tr>
          }
        }
      </tbody>
    </table>
    </div>

    @if (seleccionado(); as p) {
      <section class="mt-6 max-w-4xl" aria-labelledby="bitacora">
        <h3 id="bitacora" class="text-base">Bitácora: {{ p.activoNombre }} · {{ p.actividad }}</h3>
        @if (esAdmin()) {
          <form [formGroup]="ejecucion" (ngSubmit)="registrar(p)" class="flex flex-col gap-1">
            <div class="flex flex-wrap gap-3">
              <mat-form-field class="flex-1">
                <mat-label>Fecha de ejecución</mat-label>
                <input matInput [matDatepicker]="selectorFecha2" formControlName="fecha" [max]="hoy" />
                <mat-datepicker-toggle matIconSuffix [for]="selectorFecha2" />
                <mat-datepicker #selectorFecha2 />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="flex-1">
                <mat-label>Proveedor</mat-label>
                <mat-select formControlName="proveedorId">
                  <mat-option [value]="null">Sin proveedor</mat-option>
                  @for (pr of proveedoresActivos(); track pr.id) {
                    <mat-option [value]="pr.id">{{ pr.nombre }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              @if (exigeCertificado(p)) {
                <mat-form-field class="flex-1">
                  <mat-label>Certificado vence</mat-label>
                  <input matInput [matDatepicker]="selectorFecha3" formControlName="certificadoVence" />
                  <mat-datepicker-toggle matIconSuffix [for]="selectorFecha3" />
                  <mat-datepicker #selectorFecha3 />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
            </div>
            <mat-form-field>
              <mat-label>Observaciones (opcional)</mat-label>
              <textarea
                matInput
                formControlName="observaciones"
                rows="2"
                maxlength="2000"
              ></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div class="flex flex-wrap items-center gap-3">
              <tc-campo-archivo
                etiqueta="Soporte (opcional)"
                accept="application/pdf,image/jpeg,image/png"
                [(archivo)]="soporte"
              />
              <tc-campo-archivo
                [etiqueta]="'Certificado' + (exigeCertificado(p) ? '' : ' (opcional)')"
                accept="application/pdf,image/jpeg,image/png"
                [obligatorio]="exigeCertificado(p)"
                [(archivo)]="certificado"
              />
              <span class="flex-1"></span>
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Registrar ejecución
              </button>
            </div>
          </form>
        }
        <ul>
          @for (e of ejecuciones(); track e.id) {
            <li>
              {{ e.fecha | date: 'dd/MM/yyyy' }}
              @if (e.proveedorNombre) {
                · {{ e.proveedorNombre }}
              }
              · registró {{ e.registradoPorNombre }}
              @if (e.certificadoVence) {
                · certificado hasta {{ e.certificadoVence | date: 'dd/MM/yyyy' }}
              }
              @if (e.observaciones) {
                <br /><span class="text-sm">{{ e.observaciones }}</span>
              }
              @if (e.tieneSoporte) {
                <button mat-button type="button" (click)="descargar(p, e, false)">Soporte</button>
              }
              @if (e.tieneCertificado) {
                <button mat-button type="button" (click)="descargar(p, e, true)">
                  Certificado
                </button>
              }
            </li>
          } @empty {
            <li>Sin ejecuciones registradas.</li>
          }
        </ul>
      </section>
    }
  `,
})
export class Planes {
  readonly activos = input.required<ActivoMantenimiento[]>();
  readonly planes = input.required<PlanMantenimiento[]>();
  readonly proveedores = input.required<Proveedor[]>();
  readonly cambio = output<void>();

  private readonly api = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly hoy = aFechaLocal(new Date());
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly activosEnUso = computed(() => this.activos().filter((a) => a.activo));
  protected readonly proveedoresActivos = computed(() =>
    this.proveedores().filter((p) => p.activo),
  );
  protected readonly tabla = new FiltroTabla<PlanMantenimiento>(
    this.planes,
    [
      { clave: 'activo', titulo: 'Activo', valor: (p) => p.activoNombre },
      { clave: 'actividad', titulo: 'Actividad', valor: (p) => p.actividad, filtro: 'texto' },
      { clave: 'frecuencia', titulo: 'Frecuencia', valor: (p) => p.frecuenciaDias, filtro: 'ninguno' },
      { clave: 'proxima', titulo: 'Próxima', valor: (p) => p.proximaFecha, filtro: 'ninguno' },
    ],
    (p) => p.proveedorNombre ?? '',
  );
  protected readonly activoEditado = signal<ActivoMantenimiento | null>(null);
  protected readonly planEditado = signal<PlanMantenimiento | null>(null);
  protected readonly seleccionado = signal<PlanMantenimiento | null>(null);
  protected readonly ejecuciones = signal<Ejecucion[]>([]);
  protected readonly ocupado = signal(false);
  protected soporte: File | null = null;
  protected certificado: File | null = null;

  protected readonly activo = this.fb.group({
    nombre: ['', [Validators.required, Validators.maxLength(150)]],
    tipo: ['', [Validators.required, Validators.maxLength(80)]],
    ubicacion: ['', Validators.maxLength(150)],
    requiereCertificacion: [false],
    activo: [true],
  });
  protected readonly plan = this.fb.group({
    activoId: ['', Validators.required],
    actividad: ['', [Validators.required, Validators.maxLength(300)]],
    frecuenciaDias: [30, [Validators.required, Validators.min(1), Validators.max(3650)]],
    proveedorId: [null as string | null],
    proximaFecha: ['', Validators.required],
    diasAlerta: [7, [Validators.required, Validators.min(1), Validators.max(365)]],
    activo: [true],
  });
  protected readonly ejecucion = this.fb.group({
    fecha: [this.hoy, Validators.required],
    proveedorId: [null as string | null],
    observaciones: ['', Validators.maxLength(2000)],
    certificadoVence: [''],
  });

  protected dias(fecha: string): number {
    return diasHasta(fecha, this.hoy);
  }

  protected exigeCertificado(p: PlanMantenimiento): boolean {
    return this.activos().find((a) => a.id === p.activoId)?.requiereCertificacion ?? false;
  }

  protected editarActivo(a: ActivoMantenimiento): void {
    this.activoEditado.set(a);
    this.activo.setValue({
      nombre: a.nombre,
      tipo: a.tipo,
      ubicacion: a.ubicacion ?? '',
      requiereCertificacion: a.requiereCertificacion,
      activo: a.activo,
    });
  }

  protected limpiarActivo(): void {
    this.activoEditado.set(null);
    this.activo.reset();
  }

  protected async guardarActivo(): Promise<void> {
    const v = this.activo.getRawValue();
    const entrada = {
      ...v,
      nombre: v.nombre.trim(),
      tipo: v.tipo.trim(),
      ubicacion: v.ubicacion.trim() || null,
    };
    const editado = this.activoEditado();
    let motivo: string | null = null;
    if (editado?.requiereCertificacion && !v.requiereCertificacion) {
      motivo = await this.pedirMotivo('Quitar la exigencia de certificación');
      if (motivo === null) return;
    }
    await this.ejecutar(async () => {
      if (editado) await this.api.actualizarActivo(editado.id, { ...entrada, motivo });
      else await this.api.crearActivo(entrada);
      this.limpiarActivo();
    });
  }

  protected editarPlan(p: PlanMantenimiento): void {
    this.planEditado.set(p);
    this.plan.setValue({
      activoId: p.activoId,
      actividad: p.actividad,
      frecuenciaDias: p.frecuenciaDias,
      proveedorId: p.proveedorId,
      proximaFecha: p.proximaFecha,
      diasAlerta: p.diasAlerta,
      activo: p.activo,
    });
  }

  protected limpiarPlan(): void {
    this.planEditado.set(null);
    this.plan.reset();
  }

  protected async guardarPlan(): Promise<void> {
    const v = this.plan.getRawValue();
    const entrada = {
      ...v,
      actividad: v.actividad.trim(),
      frecuenciaDias: Number(v.frecuenciaDias),
      diasAlerta: Number(v.diasAlerta),
    };
    const editado = this.planEditado();
    let motivo: string | null = null;
    if (editado) {
      const aplaza = v.proximaFecha > editado.proximaFecha;
      const desactiva = editado.activo && !v.activo;
      if (aplaza || desactiva) {
        motivo = await this.pedirMotivo(aplaza ? 'Aplazar el mantenimiento' : 'Desactivar el plan');
        if (motivo === null) return;
      }
    }
    await this.ejecutar(async () => {
      if (editado) await this.api.actualizarPlan(editado.id, { ...entrada, motivo });
      else await this.api.crearPlan(entrada);
      this.limpiarPlan();
    });
  }

  /** Aplazar, desactivar o quitar la certificación queda en la auditoría con su motivo. */
  private pedirMotivo(titulo: string): Promise<string | null> {
    return pedirTexto(this.dialogo, {
      titulo,
      etiqueta: 'Motivo (queda en la auditoría)',
      accion: 'Guardar',
      obligatorio: true,
    });
  }

  protected async verBitacora(p: PlanMantenimiento): Promise<void> {
    this.seleccionado.set(p);
    this.ejecucion.reset({ fecha: this.hoy, proveedorId: p.proveedorId });
    try {
      this.ejecuciones.set(await this.api.ejecuciones(p.id));
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async registrar(p: PlanMantenimiento): Promise<void> {
    const v = this.ejecucion.getRawValue();
    await this.ejecutar(async () => {
      await this.api.registrarEjecucion(
        p.id,
        {
          fecha: v.fecha,
          proveedorId: v.proveedorId,
          observaciones: v.observaciones.trim() || null,
          certificadoVence: v.certificadoVence || null,
        },
        this.soporte,
        this.certificado,
      );
      this.soporte = null;
      this.certificado = null;
      this.avisos.open('Ejecución registrada; el plan quedó con su próxima fecha.', 'Cerrar', {
        duration: 5000,
      });
      await this.verBitacora(p);
    });
  }

  protected async descargar(
    p: PlanMantenimiento,
    e: Ejecucion,
    certificado: boolean,
  ): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.archivoEjecucion(p.id, e.id, certificado)).url);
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
