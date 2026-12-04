import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked, viewChild } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RadicacionApi, type DocumentoARadicar } from '../../core/api/radicacion-api';
import { ErrorApi } from '../../core/api/tipos';
import type { EstadoParaProveedor, PortalProveedor } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { formatearPesos } from '../cartera/formato-cartera';
import { NOMBRE_ESTADO_PROVEEDOR, NOMBRE_TIPO_DOCUMENTO } from './etiquetas-radicacion';
import { FormularioRadicacion } from './formulario-radicacion';

const CLASE_ESTADO: Record<EstadoParaProveedor, string> = {
  RECIBIDO: 'tc-info',
  EN_TRAMITE: 'tc-espera',
  PAGADO: 'tc-ok',
  DEVUELTO: 'tc-mal',
};

/**
 * Página pública del proveedor (enlace que le envía la administración): radica sus facturas y
 * cuentas de cobro sin cuenta en tuCasa y ve en qué va cada una. El token del enlace es la
 * credencial, así que la página no muestra nada más del conjunto.
 */
@Component({
  selector: 'tc-radicar-proveedor',
  imports: [DatePipe, MatCardModule, MatProgressBarModule, FormularioRadicacion],
  template: `
    <main class="mx-auto flex w-full max-w-2xl flex-col gap-4 p-4">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
      }
      @if (noValido()) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title><h1 class="m-0 text-2xl">Enlace no válido</h1></mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="mb-0">
              Este enlace no existe, venció o la administración lo reemplazó por uno nuevo. Pídele a
              la administración del conjunto un enlace vigente.
            </p>
          </mat-card-content>
        </mat-card>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (portal(); as p) {
        <header>
          <h1 class="m-0 text-2xl">Radicar facturas a {{ p.conjunto }}</h1>
          <p class="tc-secundario m-0">
            {{ p.proveedor }} · NIT {{ p.proveedorNit }} · Enlace vigente hasta el
            {{ p.venceEn | date: 'dd/MM/yyyy' }}
          </p>
        </header>

        <mat-card appearance="outlined">
          <mat-card-content class="!pt-4">
            <tc-formulario-radicacion [ocupado]="ocupado()" (enviar)="radicar($event)" />
            @if (confirmacion()) {
              <p class="tc-aviso mb-0 mt-3" role="status">{{ confirmacion() }}</p>
            }
          </mat-card-content>
        </mat-card>

        <section aria-labelledby="titulo-mis-documentos">
          <h2 id="titulo-mis-documentos" class="tc-titulo-seccion">Tus documentos</h2>
          @if (p.radicados.length === 0) {
            <p class="tc-secundario">Todavía no has radicado documentos con este enlace.</p>
          } @else {
            <ul class="m-0 flex list-none flex-col gap-2 p-0">
              @for (r of p.radicados; track r.rotulo) {
                <li class="tc-documento">
                  <div class="flex flex-wrap items-baseline gap-x-3">
                    <span class="flex-1 font-medium">{{ tipos[r.tipo] }} {{ r.numero }}</span>
                    <span class="tc-num">{{ pesos(r.valor) }}</span>
                  </div>
                  <div class="flex flex-wrap items-center gap-x-3 text-sm">
                    <span class="tc-secundario flex-1">
                      {{ r.rotulo }} · radicado el {{ r.radicadoEn | date: 'dd/MM/yyyy' }}
                    </span>
                    <span class="tc-pastilla" [class]="claseEstado[r.estado]">{{
                      estados[r.estado]
                    }}</span>
                  </div>
                  @if (r.motivoDevolucion) {
                    <p class="m-0 text-sm">Motivo de la devolución: {{ r.motivoDevolucion }}</p>
                  }
                </li>
              }
            </ul>
          }
        </section>
      }
    </main>
  `,
  styles: `
    .tc-documento {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-md, 12px);
      background: var(--mat-sys-surface-container-lowest);
    }
  `,
})
export class RadicarProveedor {
  readonly token = input.required<string>();

  private readonly api = inject(RadicacionApi);
  private readonly formulario = viewChild(FormularioRadicacion);

  protected readonly tipos = NOMBRE_TIPO_DOCUMENTO;
  protected readonly estados = NOMBRE_ESTADO_PROVEEDOR;
  protected readonly claseEstado = CLASE_ESTADO;
  protected readonly pesos = formatearPesos;
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly noValido = signal(false);
  protected readonly error = signal('');
  protected readonly confirmacion = signal('');
  protected readonly portal = signal<PortalProveedor | null>(null);

  constructor() {
    effect(() => {
      const token = this.token();
      untracked(() => void this.cargar(token));
    });
  }

  private async cargar(token: string): Promise<void> {
    this.cargando.set(true);
    try {
      this.portal.set(await this.api.portal(token));
    } catch (error) {
      if (error instanceof ErrorApi && error.estado === 404) this.noValido.set(true);
      else this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async radicar(datos: DocumentoARadicar): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    this.confirmacion.set('');
    try {
      const radicado = await this.api.radicarComoProveedor(this.token(), datos);
      this.formulario()?.reiniciar();
      this.confirmacion.set(
        `Recibimos ${this.tipos[radicado.tipo].toLowerCase()} ${radicado.numero} por ` +
          `${this.pesos(radicado.valor)}. Número de radicado: ${radicado.rotulo}.`,
      );
      this.portal.set(await this.api.portal(this.token()));
    } catch (error) {
      if (error instanceof ErrorApi && error.estado === 404) {
        this.portal.set(null);
        this.noValido.set(true);
      } else {
        this.error.set(mensajeDeError(error));
      }
    } finally {
      this.ocupado.set(false);
    }
  }
}
