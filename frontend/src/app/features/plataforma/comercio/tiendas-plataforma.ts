import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaComercioApi } from '../../../core/api/comercio-api';
import type {
  CategoriaComercio,
  EstadisticaPauta,
  Pauta,
  Periodicidad,
  PlanPublicidad,
  Tienda,
  TiendaEntrada,
} from '../../../core/api/tipos';
import { pedirTexto } from '../../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../../shared/errores';
import { aFechaLocal } from '../../../shared/fechas';
import { pesos } from '../../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../../shared/tabla';
import { Vacio } from '../../../shared/vacio';
import { VALIDACION } from '../../../shared/validacion';
import {
  CLASE_ESTADO_PAUTA,
  CLASE_ESTADO_TIENDA,
  NOMBRE_ESTADO_PAUTA,
  NOMBRE_ESTADO_TIENDA,
} from '../../comercio/etiquetas-comercio';
import { FormularioTienda } from './formulario-tienda';
import { SELECTOR_FECHA } from '../../../shared/selectores-fecha';

const MESES_ESTADISTICAS = 6;

/**
 * Tiendas cercanas: registro, verificación y suspensión; sus pautas (lo que pagan a tuCasa)
 * y los conteos agregados de impresiones y clics por conjunto.
 */
@Component({
  selector: 'tc-tiendas-plataforma',
  imports: [
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    FormularioTienda,
    Vacio,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <div class="flex flex-col gap-4 pt-4">
      @if (editando() === undefined) {
        <div>
          <button mat-flat-button type="button" (click)="editando.set(null)">
            <mat-icon aria-hidden="true">add_business</mat-icon> Registrar tienda
          </button>
        </div>
      } @else {
        <section class="tc-tarjeta max-w-3xl" aria-labelledby="titulo-tienda">
          <h2 id="titulo-tienda" class="tc-titulo-seccion">
            {{ editando() ? 'Editar ' + editando()!.nombreComercial : 'Registrar tienda' }}
          </h2>
          <tc-formulario-tienda
            [categorias]="categorias()"
            [tienda]="editando() ?? null"
            [ocupado]="ocupado()"
            (enviar)="guardar($event)"
            (cancelar)="editando.set(undefined)"
          />
        </section>
      }

      @if (tiendas().length === 0) {
        <tc-vacio icono="storefront">No hay tiendas registradas.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tablaTiendas" etiqueta="Buscar tienda o dirección" />
        <div class="tc-tabla-contenedor">
          <table class="tc-tabla w-full max-w-5xl">
            <thead>
              <tr>
                <th scope="col" tcColumna="tienda" [tabla]="tablaTiendas">Tienda</th>
                <th scope="col" tcColumna="categoria" [tabla]="tablaTiendas">Categoría</th>
                <th scope="col" tcColumna="estado" [tabla]="tablaTiendas">Estado</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (t of tablaTiendas.filas(); track t.id) {
                <tr [class.tc-seleccionada]="seleccionada()?.id === t.id">
                  <td>
                    <span class="font-medium">{{ t.nombreComercial }}</span>
                    <span class="tc-secundario block">{{ t.direccion }}</span>
                  </td>
                  <td>{{ t.categoriaNombre }}</td>
                  <td>
                    <span class="tc-pastilla" [class]="claseTienda[t.estado]">{{
                      estadosTienda[t.estado]
                    }}</span>
                  </td>
                  <td class="tc-num">
                    <button mat-button type="button" (click)="seleccionar(t)">Gestionar</button>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }

      @if (seleccionada(); as t) {
        <section class="tc-tarjeta flex max-w-5xl flex-col gap-3" aria-labelledby="titulo-gestion">
          <div class="flex flex-wrap items-center gap-2">
            <h2 id="titulo-gestion" class="tc-titulo-seccion m-0 flex-1">
              {{ t.nombreComercial }}
            </h2>
            <button mat-button type="button" (click)="editando.set(t)">Editar</button>
            @if (t.estado !== 'VERIFICADA') {
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="verificar(t)">
                Verificar
              </button>
            }
            @if (t.estado !== 'SUSPENDIDA') {
              <button mat-button type="button" [disabled]="ocupado()" (click)="suspender(t)">
                Suspender
              </button>
            }
          </div>
          @if (t.motivoSuspension && t.estado === 'SUSPENDIDA') {
            <p class="tc-aviso m-0">Suspendida: {{ t.motivoSuspension }}</p>
          }

          <h3 class="tc-titulo-seccion m-0">Pautas</h3>
          <form
            [formGroup]="nuevaPauta"
            (ngSubmit)="crearPauta(t)"
            class="flex flex-wrap items-center gap-x-3"
          >
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Plan</mat-label>
              <mat-select formControlName="planId">
                @for (p of planesVigentes(); track p.id) {
                  <mat-option [value]="p.id"
                    >{{ p.nombre }} · {{ p.radioKm }} km ·
                    {{ pesos(p.valorMensual) }}/mes</mat-option
                  >
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-40">
              <mat-label>Periodicidad</mat-label>
              <mat-select formControlName="periodicidad">
                <mat-option value="MENSUAL">Mensual</mat-option>
                <mat-option value="ANUAL">Anual</mat-option>
              </mat-select>
            </mat-form-field>
            <mat-form-field class="min-w-40">
              <mat-label>Desde</mat-label>
              <input matInput [matDatepicker]="selectorFecha1" formControlName="desde" />
              <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
              <mat-datepicker #selectorFecha1 />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button mat-stroked-button type="submit" [disabled]="ocupado()">Crear pauta</button>
          </form>
          @if (pautas().length === 0) {
            <tc-vacio icono="campaign">La tienda no tiene pautas.</tc-vacio>
          } @else {
            <tc-barra-tabla [tabla]="tablaPautas" etiqueta="Buscar pauta por plan o referencia" />
            <div class="tc-tabla-contenedor">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="plan" [tabla]="tablaPautas">Plan</th>
                    <th scope="col" tcColumna="vigencia" [tabla]="tablaPautas">Vigencia</th>
                    <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaPautas">Valor</th>
                    <th scope="col" tcColumna="estado" [tabla]="tablaPautas">Estado</th>
                    <th scope="col"><span class="sr-only">Acciones</span></th>
                  </tr>
                </thead>
                <tbody>
                  @for (p of tablaPautas.filas(); track p.id) {
                    <tr>
                      <td>{{ p.planNombre }} · {{ p.radioKm }} km</td>
                      <td>
                        {{ p.desde | date: 'd MMM y' }} a {{ p.hasta | date: 'd MMM y' }}
                        @if (p.vigente) {
                          <span class="tc-pastilla tc-ok">Al aire</span>
                        }
                      </td>
                      <td class="tc-num">{{ pesos(p.valor) }}</td>
                      <td>
                        <span class="tc-pastilla" [class]="clasePauta[p.estado]">{{
                          estadosPauta[p.estado]
                        }}</span>
                        @if (p.referenciaPago) {
                          <span class="tc-secundario block">Ref. {{ p.referenciaPago }}</span>
                        }
                      </td>
                      <td class="tc-num">
                        @if (p.estado === 'PENDIENTE_PAGO') {
                          <button
                            mat-button
                            type="button"
                            [disabled]="ocupado()"
                            (click)="pagar(p)"
                          >
                            Registrar pago
                          </button>
                        }
                        @if (p.estado !== 'ANULADA') {
                          <button
                            mat-button
                            type="button"
                            [disabled]="ocupado()"
                            (click)="anular(p)"
                          >
                            Anular
                          </button>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }

          <h3 class="tc-titulo-seccion m-0">Impresiones y clics (últimos {{ meses }} meses)</h3>
          @if (estadisticas().length === 0) {
            <tc-vacio icono="bar_chart">Aún no hay impresiones registradas.</tc-vacio>
          } @else {
            <tc-barra-tabla [tabla]="tablaEstadisticas" etiqueta="Buscar por mes o conjunto" />
            <div class="tc-tabla-contenedor">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col" tcColumna="mes" [tabla]="tablaEstadisticas">Mes</th>
                    <th scope="col" tcColumna="conjunto" [tabla]="tablaEstadisticas">Conjunto</th>
                    <th scope="col" class="tc-num" tcColumna="impresiones" [tabla]="tablaEstadisticas">Impresiones</th>
                    <th scope="col" class="tc-num" tcColumna="clics" [tabla]="tablaEstadisticas">Clics de contacto</th>
                  </tr>
                </thead>
                <tbody>
                  @for (e of tablaEstadisticas.filas(); track e.mes + e.conjuntoId) {
                    <tr>
                      <td>{{ e.mes }}</td>
                      <td>{{ e.conjuntoNombre }}</td>
                      <td class="tc-num">{{ e.impresiones }}</td>
                      <td class="tc-num">{{ e.clicsContacto }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </section>
      }
    </div>
  `,
  styles: `
    .tc-seleccionada {
      background: var(--mat-sys-surface-container-low);
    }
  `,
})
export class TiendasPlataforma {
  readonly tiendas = input.required<Tienda[]>();
  readonly categorias = input.required<CategoriaComercio[]>();
  readonly planes = input.required<PlanPublicidad[]>();
  /** Pide a la consola recargar las tiendas tras un cambio. */
  readonly cambio = output<void>();

  private readonly api = inject(PlataformaComercioApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly pesos = pesos;
  protected readonly meses = MESES_ESTADISTICAS;
  protected readonly estadosTienda = NOMBRE_ESTADO_TIENDA;
  protected readonly claseTienda = CLASE_ESTADO_TIENDA;
  protected readonly estadosPauta = NOMBRE_ESTADO_PAUTA;
  protected readonly clasePauta = CLASE_ESTADO_PAUTA;

  /** `undefined`: sin formulario; `null`: tienda nueva; una tienda: edición. */
  protected readonly editando = signal<Tienda | null | undefined>(undefined);
  private readonly seleccionadaId = signal<string | null>(null);
  protected readonly seleccionada = computed(
    () => this.tiendas().find((t) => t.id === this.seleccionadaId()) ?? null,
  );
  protected readonly pautas = signal<Pauta[]>([]);
  protected readonly estadisticas = signal<EstadisticaPauta[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly tablaTiendas = new FiltroTabla<Tienda>(
    this.tiendas,
    [
      { clave: 'tienda', titulo: 'Tienda', valor: (t) => t.nombreComercial, filtro: 'texto' },
      { clave: 'categoria', titulo: 'Categoría', valor: (t) => t.categoriaNombre },
      { clave: 'estado', titulo: 'Estado', valor: (t) => NOMBRE_ESTADO_TIENDA[t.estado] },
    ],
    (t) => t.direccion ?? '',
  );
  protected readonly tablaPautas = new FiltroTabla<Pauta>(
    this.pautas,
    [
      { clave: 'plan', titulo: 'Plan', valor: (p) => `${p.planNombre} · ${p.radioKm} km` },
      { clave: 'vigencia', titulo: 'Vigencia', valor: (p) => p.desde, filtro: 'ninguno' },
      { clave: 'valor', titulo: 'Valor', valor: (p) => p.valor, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => NOMBRE_ESTADO_PAUTA[p.estado] },
    ],
    (p) => p.referenciaPago ?? '',
  );
  protected readonly tablaEstadisticas = new FiltroTabla<EstadisticaPauta>(this.estadisticas, [
    { clave: 'mes', titulo: 'Mes', valor: (e) => e.mes },
    { clave: 'conjunto', titulo: 'Conjunto', valor: (e) => e.conjuntoNombre },
    { clave: 'impresiones', titulo: 'Impresiones', valor: (e) => e.impresiones, filtro: 'ninguno' },
    { clave: 'clics', titulo: 'Clics de contacto', valor: (e) => e.clicsContacto, filtro: 'ninguno' },
  ]);
  protected readonly planesVigentes = computed(() => this.planes().filter((p) => !p.vigenteHasta));

  protected readonly nuevaPauta = inject(NonNullableFormBuilder).group({
    planId: ['', Validators.required],
    periodicidad: ['MENSUAL' as Periodicidad],
    desde: [aFechaLocal(new Date()), Validators.required],
  });

  protected async seleccionar(t: Tienda): Promise<void> {
    this.seleccionadaId.set(t.id);
    await this.cargarDetalle(t.id);
  }

  private async cargarDetalle(id: string): Promise<void> {
    try {
      const [pautas, estadisticas] = await Promise.all([
        this.api.pautas(id),
        this.api.estadisticas(id, MESES_ESTADISTICAS),
      ]);
      this.pautas.set(pautas);
      this.estadisticas.set(estadisticas);
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async hacer(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 5000 });
      this.cambio.emit();
      const id = this.seleccionadaId();
      if (id) await this.cargarDetalle(id);
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async guardar(datos: TiendaEntrada): Promise<void> {
    const actual = this.editando();
    const listo = await this.hacer(
      () => (actual ? this.api.actualizarTienda(actual.id, datos) : this.api.crearTienda(datos)),
      actual ? 'Tienda actualizada.' : 'Tienda registrada. Verifícala para que pueda pautar.',
    );
    if (listo) this.editando.set(undefined);
  }

  protected async verificar(t: Tienda): Promise<void> {
    await this.hacer(() => this.api.verificar(t.id), `${t.nombreComercial} quedó verificada.`);
  }

  protected async suspender(t: Tienda): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Suspender ${t.nombreComercial}`,
      etiqueta: 'Motivo',
      descripcion: 'Deja de mostrarse en todos los conjuntos aunque tenga pauta pagada.',
      accion: 'Suspender',
    });
    if (motivo !== null)
      await this.hacer(() => this.api.suspender(t.id, motivo), 'Tienda suspendida.');
  }

  protected async crearPauta(t: Tienda): Promise<void> {
    if (this.nuevaPauta.invalid) {
      this.nuevaPauta.markAllAsTouched();
      return;
    }
    const datos = this.nuevaPauta.getRawValue();
    const lista = await this.hacer(
      () => this.api.crearPauta(t.id, datos),
      'Pauta creada. Sale al aire cuando registres el pago.',
    );
    if (lista) this.nuevaPauta.controls.planId.reset();
  }

  protected async pagar(p: Pauta): Promise<void> {
    const referencia = await pedirTexto(this.dialogo, {
      titulo: 'Registrar pago a tuCasa',
      etiqueta: 'Referencia del pago',
      descripcion: `${p.planNombre}: ${pesos(p.valor)}.`,
      accion: 'Registrar',
    });
    if (referencia !== null) {
      await this.hacer(() => this.api.registrarPago(p.id, referencia), 'Pago registrado.');
    }
  }

  protected async anular(p: Pauta): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Anular pauta',
      etiqueta: 'Motivo',
      accion: 'Anular',
    });
    if (motivo !== null)
      await this.hacer(() => this.api.anularPauta(p.id, motivo), 'Pauta anulada.');
  }
}
