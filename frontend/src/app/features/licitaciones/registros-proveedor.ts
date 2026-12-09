import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { LicitacionesApi } from '../../core/api/licitaciones-api';
import type { RegistroProveedor } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { CLASE_ESTADO_REGISTRO, NOMBRE_ESTADO_REGISTRO } from './etiquetas-licitaciones';

/**
 * Proveedores que se registraron desde la página pública. Al aprobar uno, queda en el listado
 * de proveedores del conjunto y se le puede invitar a licitar.
 */
@Component({
  selector: 'tc-registros-proveedor',
  imports: [DatePipe, MatButtonModule, MatProgressBarModule],
  template: `
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <p class="tc-secundario max-w-3xl pt-4">
      Los proveedores se registran desde la página pública del conjunto con su RUT. Revisa los
      documentos antes de aprobar: el proveedor aprobado queda disponible para invitarlo a licitar.
    </p>
    <ul class="m-0 flex max-w-4xl list-none flex-col gap-3 p-0">
      @for (r of registros(); track r.id) {
        <li class="tc-registro">
          <div class="flex flex-wrap items-baseline gap-x-3">
            <h2 class="m-0 flex-1 text-base font-medium">{{ r.nombre }} · NIT {{ r.nit }}</h2>
            <span class="tc-pastilla" [class]="claseEstado[r.estado]">{{ estados[r.estado] }}</span>
          </div>
          <p class="tc-secundario m-0 text-sm">
            {{ r.contactoNombre }} · {{ r.telefono }} · {{ r.correo }} · recibido el
            {{ r.recibidoEn | date: 'dd/MM/yyyy HH:mm' }}
          </p>
          <p class="m-0 whitespace-pre-line">{{ r.servicios }}</p>
          @if (r.motivoRechazo) {
            <p class="m-0 text-sm">Motivo del rechazo: {{ r.motivoRechazo }}</p>
          }
          <div class="flex flex-wrap gap-2">
            <button mat-stroked-button type="button" (click)="descargar(r, 'rut')">Ver RUT</button>
            @if (r.tieneCamara) {
              <button mat-stroked-button type="button" (click)="descargar(r, 'camara')">
                Ver cámara de comercio
              </button>
            }
            @if (esAdmin() && r.estado === 'PENDIENTE') {
              <span class="flex-1"></span>
              <button mat-button type="button" [disabled]="ocupado()" (click)="rechazar(r)">
                Rechazar
              </button>
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aprobar(r)">
                Aprobar
              </button>
            }
          </div>
        </li>
      } @empty {
        @if (!cargando()) {
          <li class="tc-vacio">Ningún proveedor se ha registrado desde la página pública.</li>
        }
      }
    </ul>
  `,
  styles: `
    .tc-registro {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
      padding: 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-md, 12px);
      background: var(--mat-sys-surface-container-lowest);
    }
  `,
})
export class RegistrosProveedor {
  readonly esAdmin = input.required<boolean>();

  private readonly api = inject(LicitacionesApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly estados = NOMBRE_ESTADO_REGISTRO;
  protected readonly claseEstado = CLASE_ESTADO_REGISTRO;
  protected readonly registros = signal<RegistroProveedor[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (!this.sesion.conjuntoActivoId()) return;
      untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.registros.set(await this.api.registros());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async resolver(accion: () => Promise<RegistroProveedor>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      const resuelto = await accion();
      this.registros.update((todos) => todos.map((r) => (r.id === resuelto.id ? resuelto : r)));
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected aprobar(r: RegistroProveedor): Promise<void> {
    return this.resolver(
      () => this.api.aprobarRegistro(r.id),
      `${r.nombre} quedó en el listado de proveedores.`,
    );
  }

  protected async rechazar(r: RegistroProveedor): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: `Rechazar a ${r.nombre}`,
      etiqueta: 'Motivo',
      descripcion: 'El proveedor lo recibe por correo.',
      accion: 'Rechazar',
    });
    if (motivo === null) return;
    await this.resolver(
      () => this.api.rechazarRegistro(r.id, motivo.trim()),
      'Registro rechazado; el proveedor recibió el motivo.',
    );
  }

  protected async descargar(r: RegistroProveedor, cual: 'rut' | 'camara'): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.documentoRegistro(r.id, cual)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
