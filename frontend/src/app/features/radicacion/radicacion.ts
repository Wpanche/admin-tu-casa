import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked, viewChild } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { Router, RouterLink } from '@angular/router';
import { GestionApi } from '../../core/api/gestion-api';
import { RadicacionApi, type DocumentoARadicar } from '../../core/api/radicacion-api';
import type {
  CategoriaEgreso,
  EnlaceRadicacion,
  EstadoRadicado,
  Proveedor,
  Radicado,
} from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { formatearPesos } from '../cartera/formato-cartera';
import { NOMBRE_ESTADO_EGRESO } from '../transparencia/etiquetas-transparencia';
import { abrirDialogoEgreso } from './dialogo-egreso';
import { FormularioRadicacion } from './formulario-radicacion';
import { NOMBRE_ESTADO_RADICADO, NOMBRE_TIPO_DOCUMENTO, contarDias } from './etiquetas-radicacion';

const CLASE_ESTADO: Record<EstadoRadicado, string> = {
  RADICADO: 'tc-espera',
  EN_EGRESO: 'tc-ok',
  DEVUELTO: 'tc-mal',
};
const VIGENCIA_ENLACE_DIAS = 90;

/**
 * Bandeja de facturas y cuentas de cobro de los proveedores: la administración radica lo que le
 * llega, habilita enlaces para que el proveedor radique por su cuenta y convierte cada documento
 * en egreso o lo devuelve. El consejo y los órganos de control consultan la bandeja.
 */
@Component({
  selector: 'tc-radicacion',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTabsModule,
    FormularioRadicacion,
    Vacio,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="text-2xl">Facturas y cuentas de cobro</h1>
    <p class="tc-secundario mt-0 max-w-3xl">
      Aquí llegan los documentos que radican los proveedores. Cada uno se convierte en un egreso,
      que sigue la aprobación del consejo, o se devuelve con el motivo.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    <mat-tab-group mat-stretch-tabs="false" animationDuration="0ms">
      <mat-tab label="Bandeja">
        <div class="flex flex-wrap items-center gap-3 pt-4">
          <p class="m-0 flex-1" role="status">{{ resumen() }}</p>
          <mat-form-field subscriptSizing="dynamic" class="w-56">
            <mat-label>Estado</mat-label>
            <mat-select [value]="filtro()" (selectionChange)="filtro.set($event.value)">
              <mat-option [value]="null">Todos</mat-option>
              @for (e of estados; track e[0]) {
                <mat-option [value]="e[0]">{{ e[1] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
        </div>
        @if (radicados().length === 0 && !cargando()) {
          <tc-vacio icono="inbox"
            >No hay documentos {{ filtro() ? 'en este estado' : 'radicados' }}.</tc-vacio
          >
        } @else {
          <tc-barra-tabla [tabla]="tablaRadicados" etiqueta="Buscar por radicado, proveedor o número" />
          <div
            class="tc-tabla-contenedor mt-3"
            role="region"
            aria-label="Documentos radicados"
            tabindex="0"
          >
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="radicado" [tabla]="tablaRadicados">Radicado</th>
                  <th scope="col" tcColumna="proveedor" [tabla]="tablaRadicados">Proveedor y documento</th>
                  <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaRadicados">Valor</th>
                  <th scope="col" tcColumna="vence" [tabla]="tablaRadicados">Vence</th>
                  <th scope="col" tcColumna="estado" [tabla]="tablaRadicados">Estado</th>
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                @for (r of tablaRadicados.filas(); track r.id) {
                  <tr>
                    <td>
                      <span class="font-medium">{{ r.rotulo }}</span>
                      <br /><span class="tc-secundario text-sm">{{
                        r.radicadoEn | date: 'dd/MM/yyyy'
                      }}</span>
                      <br /><span class="tc-secundario text-sm">{{
                        r.radicadoPor ?? 'Por el proveedor'
                      }}</span>
                    </td>
                    <td>
                      <span class="font-medium">{{ r.proveedorNombre }}</span>
                      <br />{{ tipos[r.tipo] }} {{ r.numero }} ·
                      {{ r.fechaEmision | date: 'dd/MM/yyyy' }} <br /><span
                        class="tc-secundario text-sm"
                        >{{ r.concepto }}</span
                      >
                    </td>
                    <td class="tc-num">
                      {{ pesos(r.valor) }}
                      @if (r.iva > 0) {
                        <br /><span class="tc-secundario text-sm">IVA {{ pesos(r.iva) }}</span>
                      }
                    </td>
                    <td>
                      @if (r.fechaVencimiento) {
                        {{ r.fechaVencimiento | date: 'dd/MM/yyyy' }}
                        @if (r.estado === 'RADICADO') {
                          <br /><span class="text-sm" [class.tc-texto-error]="vencido(r)">{{
                            plazo(r)
                          }}</span>
                        }
                      } @else {
                        <span class="tc-secundario">—</span>
                      }
                    </td>
                    <td>
                      <span class="tc-pastilla" [class]="claseEstado[r.estado]">{{
                        nombresEstado[r.estado]
                      }}</span>
                      @if (r.egresoId && r.egresoRotulo) {
                        <br /><a class="text-sm" [routerLink]="['/egresos', r.egresoId]"
                          >{{ r.egresoRotulo }}
                          @if (r.egresoEstado) {
                            · {{ estadosEgreso[r.egresoEstado] }}
                          }
                        </a>
                      }
                      @if (r.motivoDevolucion) {
                        <br /><span class="text-sm">{{ r.motivoDevolucion }}</span>
                      }
                    </td>
                    <td>
                      <div class="flex flex-wrap justify-end gap-1">
                        <button
                          mat-button
                          type="button"
                          (click)="ver(r, false)"
                          [attr.aria-label]="'Ver el PDF de ' + r.rotulo"
                        >
                          PDF
                        </button>
                        @if (r.tieneXml) {
                          <button
                            mat-button
                            type="button"
                            (click)="ver(r, true)"
                            [attr.aria-label]="'Ver el XML de ' + r.rotulo"
                          >
                            XML
                          </button>
                        }
                        @if (esAdmin() && r.estado === 'RADICADO') {
                          <button
                            mat-stroked-button
                            type="button"
                            (click)="crearEgreso(r)"
                            [disabled]="ocupado()"
                          >
                            Crear egreso
                          </button>
                          <button
                            mat-button
                            type="button"
                            (click)="devolver(r)"
                            [disabled]="ocupado()"
                          >
                            Devolver
                          </button>
                        }
                      </div>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      </mat-tab>

      @if (esAdmin()) {
        <mat-tab label="Radicar">
          <section class="max-w-2xl pt-4" aria-labelledby="titulo-radicar">
            <h2 id="titulo-radicar" class="tc-titulo-seccion">Radicar un documento</h2>
            <p class="tc-secundario mt-0 text-sm">
              Para lo que llegó por correo o en papel. La factura debe estar a nombre del NIT del
              conjunto y su emisor registrado como proveedor.
            </p>
            <tc-formulario-radicacion
              [proveedores]="proveedoresActivos()"
              [ocupado]="ocupado()"
              (enviar)="radicar($event)"
            />
          </section>
        </mat-tab>

        <mat-tab label="Enlaces de proveedores">
          <section class="max-w-3xl pt-4" aria-labelledby="titulo-enlaces">
            <h2 id="titulo-enlaces" class="tc-titulo-seccion">Enlaces para radicar</h2>
            <p class="tc-secundario mt-0 text-sm">
              Con su enlace, el proveedor radica sin cuenta en tuCasa y ve el estado de sus
              documentos. Crear un enlace nuevo invalida el anterior de ese proveedor.
            </p>
            <form [formGroup]="enlace" (ngSubmit)="crearEnlace()" class="flex flex-wrap gap-x-3">
              <mat-form-field class="min-w-56 flex-1">
                <mat-label>Proveedor</mat-label>
                <mat-select formControlName="proveedorId">
                  @for (p of proveedoresActivos(); track p.id) {
                    <mat-option [value]="p.id">{{ p.nombre }}</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="min-w-56 flex-1">
                <mat-label>Correo para enviarlo (opcional)</mat-label>
                <input matInput type="email" formControlName="correo" maxlength="254" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="w-32">
                <mat-label>Días de vigencia</mat-label>
                <input matInput type="number" min="1" max="365" formControlName="dias" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-flat-button type="submit" [disabled]="ocupado()">Crear enlace</button>
            </form>

            @if (enlaceNuevo(); as url) {
              <div class="tc-aviso mt-2 flex flex-wrap items-center gap-2" role="status">
                <span class="flex-1 break-all">
                  Enlace creado. Cópialo ahora: por seguridad no se vuelve a mostrar.
                  <br /><code>{{ url }}</code>
                </span>
                <button mat-stroked-button type="button" (click)="copiar(url)">
                  <mat-icon aria-hidden="true">content_copy</mat-icon> Copiar
                </button>
              </div>
            }

            @if (enlaces().length === 0) {
              <tc-vacio icono="link_off">Ningún proveedor tiene un enlace vigente.</tc-vacio>
            } @else {
              <tc-barra-tabla [tabla]="tablaEnlaces" etiqueta="Buscar proveedor o correo" />
              <div
                class="tc-tabla-contenedor mt-3"
                role="region"
                aria-label="Enlaces vigentes"
                tabindex="0"
              >
                <table class="tc-tabla w-full">
                  <thead>
                    <tr>
                      <th scope="col" tcColumna="proveedor" [tabla]="tablaEnlaces">Proveedor</th>
                      <th scope="col" tcColumna="correo" [tabla]="tablaEnlaces">Enviado a</th>
                      <th scope="col" tcColumna="vence" [tabla]="tablaEnlaces">Vence</th>
                      <th scope="col"><span class="sr-only">Acciones</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (e of tablaEnlaces.filas(); track e.id) {
                      <tr>
                        <td>{{ e.proveedorNombre }}</td>
                        <td>{{ e.correo ?? '—' }}</td>
                        <td>{{ e.venceEn | date: 'dd/MM/yyyy' }}</td>
                        <td class="text-right">
                          <button
                            mat-button
                            type="button"
                            (click)="revocar(e)"
                            [disabled]="ocupado()"
                          >
                            Revocar
                          </button>
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          </section>
        </mat-tab>
      }
    </mat-tab-group>
  `,
  styles: `
    .tc-texto-error {
      color: var(--mat-sys-error);
    }
  `,
})
export class Radicacion {
  private readonly api = inject(RadicacionApi);
  private readonly gestion = inject(GestionApi);
  private readonly transparencia = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);
  private readonly router = inject(Router);
  private readonly formularioRadicacion = viewChild(FormularioRadicacion);

  protected readonly tipos = NOMBRE_TIPO_DOCUMENTO;
  protected readonly nombresEstado = NOMBRE_ESTADO_RADICADO;
  protected readonly estadosEgreso = NOMBRE_ESTADO_EGRESO;
  protected readonly claseEstado = CLASE_ESTADO;
  protected readonly estados = Object.entries(NOMBRE_ESTADO_RADICADO) as [EstadoRadicado, string][];
  protected readonly pesos = formatearPesos;

  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly filtro = signal<EstadoRadicado | null>('RADICADO');
  protected readonly radicados = signal<Radicado[]>([]);
  protected readonly proveedores = signal<Proveedor[]>([]);
  protected readonly categorias = signal<CategoriaEgreso[]>([]);
  protected readonly enlaces = signal<EnlaceRadicacion[]>([]);
  protected readonly tablaRadicados = new FiltroTabla<Radicado>(
    this.radicados,
    [
      { clave: 'radicado', titulo: 'Radicado', valor: (r) => r.rotulo, filtro: 'texto' },
      { clave: 'proveedor', titulo: 'Proveedor', valor: (r) => r.proveedorNombre, filtro: 'texto' },
      { clave: 'valor', titulo: 'Valor', valor: (r) => r.valor, filtro: 'ninguno' },
      { clave: 'vence', titulo: 'Vence', valor: (r) => r.fechaVencimiento, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (r) => NOMBRE_ESTADO_RADICADO[r.estado] },
    ],
    (r) =>
      [
        r.radicadoPor ?? 'Por el proveedor',
        NOMBRE_TIPO_DOCUMENTO[r.tipo],
        r.numero,
        r.concepto,
        r.egresoRotulo,
        r.motivoDevolucion,
      ]
        .filter(Boolean)
        .join(' '),
  );
  protected readonly tablaEnlaces = new FiltroTabla<EnlaceRadicacion>(this.enlaces, [
    { clave: 'proveedor', titulo: 'Proveedor', valor: (e) => e.proveedorNombre, filtro: 'texto' },
    { clave: 'correo', titulo: 'Enviado a', valor: (e) => e.correo ?? '—', filtro: 'texto' },
    { clave: 'vence', titulo: 'Vence', valor: (e) => e.venceEn, filtro: 'ninguno' },
  ]);
  protected readonly enlaceNuevo = signal('');
  private readonly hoy = aFechaLocal(new Date());

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly proveedoresActivos = computed(() =>
    this.proveedores().filter((p) => p.activo),
  );
  protected readonly resumen = computed(() => {
    const lista = this.radicados();
    if (this.filtro() !== 'RADICADO')
      return `${lista.length} ${lista.length === 1 ? 'documento' : 'documentos'}`;
    const total = lista.reduce((suma, r) => suma + r.valor, 0);
    const vencidos = lista.filter((r) => this.vencido(r)).length;
    const base =
      lista.length === 1
        ? `1 documento por gestionar, por ${this.pesos(total)}`
        : `${lista.length} documentos por gestionar, por ${this.pesos(total)}`;
    return vencidos > 0
      ? `${base}. ${vencidos} ${vencidos === 1 ? 'está vencido' : 'están vencidos'}.`
      : `${base}.`;
  });

  protected readonly enlace = inject(NonNullableFormBuilder).group({
    proveedorId: ['', Validators.required],
    correo: ['', [Validators.email, Validators.maxLength(254)]],
    dias: [VIGENCIA_ENLACE_DIAS, [Validators.required, Validators.min(1), Validators.max(365)]],
  });

  constructor() {
    effect(() => {
      const estado = this.filtro();
      untracked(() => void this.cargarBandeja(estado));
    });
    effect(() => {
      if (this.esAdmin()) untracked(() => void this.cargarGestion());
    });
  }

  protected vencido(r: Radicado): boolean {
    return r.estado === 'RADICADO' && !!r.fechaVencimiento && r.fechaVencimiento < this.hoy;
  }

  protected plazo(r: Radicado): string {
    return r.fechaVencimiento ? contarDias(this.hoy, r.fechaVencimiento) : '';
  }

  private async ejecutar(accion: () => Promise<void>): Promise<boolean> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  private async cargarBandeja(estado: EstadoRadicado | null): Promise<void> {
    this.cargando.set(true);
    try {
      this.radicados.set(await this.api.listar(estado));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async cargarGestion(): Promise<void> {
    try {
      const [proveedores, categorias, enlaces] = await Promise.all([
        this.gestion.proveedores(),
        this.transparencia.categorias(),
        this.api.enlaces(),
      ]);
      this.proveedores.set(proveedores);
      this.categorias.set(categorias.filter((c) => c.activa));
      this.enlaces.set(enlaces);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async ver(r: Radicado, xml: boolean): Promise<void> {
    await this.ejecutar(() => abrirDescarga(async () => (await this.api.documento(r.id, xml)).url));
  }

  protected async radicar(datos: DocumentoARadicar): Promise<void> {
    let rotulo = '';
    const ok = await this.ejecutar(async () => {
      rotulo = (await this.api.radicar(datos)).rotulo;
    });
    if (!ok) return;
    this.formularioRadicacion()?.reiniciar();
    this.aviso.open(`Documento radicado como ${rotulo}.`, 'Cerrar', { duration: 5000 });
    await this.cargarBandeja(this.filtro());
  }

  protected async crearEgreso(r: Radicado): Promise<void> {
    const datos = await abrirDialogoEgreso(this.dialogo, {
      radicado: r,
      categorias: this.categorias(),
    });
    if (!datos) return;
    let egresoId = '';
    const ok = await this.ejecutar(async () => {
      egresoId = (await this.api.crearEgreso(r.id, datos)).egreso.id;
    });
    if (!ok) return;
    const ref = this.aviso.open(
      'Egreso creado en borrador. Envíalo al consejo desde su detalle.',
      'Abrir',
      {
        duration: 8000,
      },
    );
    ref.onAction().subscribe(() => void this.router.navigate(['/egresos', egresoId]));
    await this.cargarBandeja(this.filtro());
  }

  protected async devolver(r: Radicado): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Devolver ${this.tipos[r.tipo].toLowerCase()} ${r.numero}`,
      etiqueta: 'Motivo de la devolución',
      descripcion:
        r.origen === 'PROVEEDOR'
          ? 'El proveedor recibe el motivo por correo y puede radicarlo de nuevo corregido.'
          : 'El documento queda devuelto y se puede radicar de nuevo corregido.',
      accion: 'Devolver',
    });
    if (motivo === null) return;
    if (await this.ejecutar(async () => void (await this.api.devolver(r.id, motivo)))) {
      this.aviso.open('Documento devuelto.', 'Cerrar', { duration: 4000 });
      await this.cargarBandeja(this.filtro());
    }
  }

  protected async crearEnlace(): Promise<void> {
    if (this.enlace.invalid) return;
    const { proveedorId, correo, dias } = this.enlace.getRawValue();
    const ok = await this.ejecutar(async () => {
      const creado = await this.api.crearEnlace({
        proveedorId,
        correo: correo.trim() || null,
        dias,
      });
      this.enlaceNuevo.set(creado.url);
      this.enlaces.set(await this.api.enlaces());
    });
    if (ok) {
      this.enlace.reset({ proveedorId: '', correo: '', dias: VIGENCIA_ENLACE_DIAS });
      if (correo.trim())
        this.aviso.open(`Enviamos el enlace a ${correo.trim()}.`, 'Cerrar', { duration: 5000 });
    }
  }

  protected async copiar(url: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(url);
      this.aviso.open('Enlace copiado.', 'Cerrar', { duration: 3000 });
    } catch {
      this.aviso.open(
        'No se pudo copiar; selecciona el enlace y cópialo a mano.',
        'Cerrar',
        AVISO_ERROR,
      );
    }
  }

  protected async revocar(e: EnlaceRadicacion): Promise<void> {
    const ok = await this.ejecutar(async () => {
      await this.api.revocarEnlace(e.id);
      this.enlaces.set(await this.api.enlaces());
    });
    if (ok)
      this.aviso.open(`El enlace de ${e.proveedorNombre} dejó de funcionar.`, 'Cerrar', {
        duration: 4000,
      });
  }
}
