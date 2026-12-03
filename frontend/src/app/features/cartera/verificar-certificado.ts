import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { CarteraApi } from '../../core/api/cartera-api';
import type { Verificacion } from '../../core/api/tipos';
import { ErrorApi } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_CERTIFICADO, NOMBRE_VERIFICACION } from './formato-cartera';

/**
 * Verificación pública de un paz y salvo o certificado de deuda (enlace del QR del PDF). No
 * requiere sesión; muestra si el documento está vigente, vencido o anulado y su huella SHA-256.
 */
@Component({
  selector: 'tc-verificar-certificado',
  imports: [DatePipe, MatCardModule, MatProgressBarModule],
  template: `
    <main class="mx-auto flex w-full max-w-lg flex-col gap-3 p-4">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Verificando" />
      }
      @if (noEncontrado()) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title><h1 class="m-0 text-2xl">Certificado no encontrado</h1></mat-card-title>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="mb-0">
              No existe un certificado con el código {{ codigo() }}. Revisa que el código esté
              completo; si el documento lo emitió tuCasa, el código aparece debajo del QR.
            </p>
          </mat-card-content>
        </mat-card>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (datos(); as d) {
        <mat-card appearance="outlined">
          <mat-card-header>
            <mat-card-title
              ><h1 class="m-0 text-2xl">{{ tipos[d.tipo] }}</h1></mat-card-title
            >
            <mat-card-subtitle>{{ d.conjunto }}</mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2 flex flex-col gap-2">
            <p class="m-0 text-xl" role="status">
              <span
                class="tc-pastilla"
                [class.tc-ok]="d.estado === 'VIGENTE'"
                [class.tc-mal]="d.estado !== 'VIGENTE'"
              >
                {{ estados[d.estado] ?? d.estado }}
              </span>
            </p>
            @if (d.motivoAnulacion) {
              <p class="m-0">Motivo de la anulación: {{ d.motivoAnulacion }}</p>
            }
            <dl class="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              <dt>Código</dt>
              <dd class="m-0">{{ d.codigo }}</dd>
              <dt>Unidad</dt>
              <dd class="m-0">{{ d.unidad }}</dd>
              <dt>Fecha de corte</dt>
              <dd class="m-0">{{ d.fechaCorte | date: 'dd/MM/yyyy' }}</dd>
              <dt>Emitido</dt>
              <dd class="m-0">{{ d.emitido | date: 'dd/MM/yyyy' }}</dd>
              <dt>Vigente hasta</dt>
              <dd class="m-0">{{ d.vigenteHasta | date: 'dd/MM/yyyy' }}</dd>
              @if (d.firmadoPor) {
                <dt>Firmado por</dt>
                <dd class="m-0">{{ d.firmadoPor }}</dd>
              }
            </dl>
            @if (d.hashSha256) {
              <p class="m-0 break-all text-xs">
                Huella SHA-256 del PDF original: {{ d.hashSha256 }}. Si la huella del archivo que
                recibiste es distinta, el documento fue modificado.
              </p>
            }
          </mat-card-content>
        </mat-card>
      }
    </main>
  `,
})
export class VerificarCertificado {
  readonly codigo = input.required<string>();
  private readonly api = inject(CarteraApi);
  protected readonly datos = signal<Verificacion | null>(null);
  protected readonly cargando = signal(false);
  protected readonly noEncontrado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly tipos = NOMBRE_TIPO_CERTIFICADO;
  protected readonly estados = NOMBRE_VERIFICACION;

  constructor() {
    effect(() => {
      const codigo = this.codigo();
      untracked(() => void this.verificar(codigo));
    });
  }

  private async verificar(codigo: string): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    this.noEncontrado.set(false);
    this.datos.set(null);
    try {
      this.datos.set(await this.api.verificar(codigo));
    } catch (e) {
      if (e instanceof ErrorApi && e.estado === 404) this.noEncontrado.set(true);
      else this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }
}
