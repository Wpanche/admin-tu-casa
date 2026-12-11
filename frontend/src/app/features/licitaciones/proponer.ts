import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { LicitacionesApi } from '../../core/api/licitaciones-api';
import { ErrorApi } from '../../core/api/tipos';
import type { PortalPropuesta } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { formatearPesos } from '../cartera/formato-cartera';
import { CampoArchivo } from '../../shared/campo-archivo';
import { CampoPesos } from '../../shared/campo-pesos';

/**
 * Página del proveedor invitado a una licitación (enlace que le llega por correo). Envía su
 * propuesta y puede corregirla hasta el cierre; nadie del conjunto la ve antes de esa hora.
 */
@Component({
  selector: 'tc-proponer',
  imports: [
    CampoPesos,
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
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
              Este enlace no existe o la licitación ya no está disponible. Si crees que es un error,
              escríbele a la administración del conjunto.
            </p>
          </mat-card-content>
        </mat-card>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (portal(); as p) {
        <header>
          <p class="tc-secundario m-0">{{ p.conjunto }} · {{ p.ciudad }}</p>
          <h1 class="m-0 text-2xl">{{ p.titulo }}</h1>
          <p class="tc-secundario m-0">
            {{ p.categoria }} · Invitación para {{ p.proveedor }} · Recibe propuestas hasta el
            {{ p.cierraEn | date: 'dd/MM/yyyy HH:mm' }}
          </p>
        </header>
        <p class="m-0 whitespace-pre-line">{{ p.descripcion }}</p>

        @if (p.propuesta; as mia) {
          <mat-card appearance="outlined">
            <mat-card-content class="!pt-4">
              <h2 class="tc-titulo-seccion mt-0">Tu propuesta</h2>
              <p class="m-0">
                {{ pesos(mia.valor) }} · {{ mia.plazoDias }} días · versión {{ mia.versiones }},
                enviada el {{ mia.actualizadaEn | date: 'dd/MM/yyyy HH:mm' }}
              </p>
              <p class="m-0 whitespace-pre-line">{{ mia.descripcion }}</p>
            </mat-card-content>
          </mat-card>
        }

        @if (p.abierta) {
          <mat-card appearance="outlined">
            <mat-card-content class="!pt-4">
              <h2 class="tc-titulo-seccion mt-0">
                {{ p.propuesta ? 'Corregir la propuesta' : 'Enviar tu propuesta' }}
              </h2>
              <p class="tc-secundario">
                La propuesta queda sellada: el conjunto solo la ve después del cierre. Puedes
                reemplazarla las veces que necesites antes de esa hora.
              </p>
              <form [formGroup]="formulario" (ngSubmit)="enviar()" class="flex flex-col gap-1">
                <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
                  <mat-form-field>
                    <mat-label>Valor total con impuestos</mat-label>
                    <span matTextPrefix>$&nbsp;</span>
                    <input tcPesos matInput min="1" formControlName="valor" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                  <mat-form-field>
                    <mat-label>Plazo de ejecución (días)</mat-label>
                    <input matInput type="number" min="1" max="3650" formControlName="plazoDias" />
                    <mat-error tcErrorCampo></mat-error>
                  </mat-form-field>
                </div>
                <mat-form-field>
                  <mat-label>Resumen de la propuesta</mat-label>
                  <textarea
                    matInput
                    formControlName="descripcion"
                    rows="4"
                    maxlength="2000"
                  ></textarea>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <tc-campo-archivo
                  etiqueta="Propuesta detallada (PDF)"
                  accept="application/pdf"
                  [obligatorio]="true"
                  [(archivo)]="documento"
                />
                <div class="flex justify-end">
                  <button mat-flat-button type="submit" [disabled]="ocupado() || !documento()">
                    {{ p.propuesta ? 'Reemplazar propuesta' : 'Enviar propuesta' }}
                  </button>
                </div>
              </form>
              @if (confirmacion()) {
                <p class="tc-aviso mb-0 mt-3" role="status">{{ confirmacion() }}</p>
              }
            </mat-card-content>
          </mat-card>
        } @else {
          <p class="tc-aviso" role="status">
            La licitación cerró y ya no recibe propuestas. La administración te avisará el
            resultado.
          </p>
        }
      }
    </main>
  `,
})
export class Proponer {
  readonly token = input.required<string>();

  private readonly api = inject(LicitacionesApi);

  protected readonly pesos = formatearPesos;
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly noValido = signal(false);
  protected readonly error = signal('');
  protected readonly confirmacion = signal('');
  protected readonly portal = signal<PortalPropuesta | null>(null);
  protected readonly documento = signal<File | null>(null);

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    valor: [null as number | null, [Validators.required, Validators.min(1)]],
    plazoDias: [
      null as number | null,
      [Validators.required, Validators.min(1), Validators.max(3650)],
    ],
    descripcion: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(2000)]],
  });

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

  protected async enviar(): Promise<void> {
    const documento = this.documento();
    if (this.formulario.invalid || !documento) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set('');
    this.confirmacion.set('');
    try {
      const portal = await this.api.proponer(this.token(), {
        valor: Number(v.valor),
        plazoDias: Number(v.plazoDias),
        descripcion: v.descripcion,
        documento,
      });
      this.portal.set(portal);
      this.formulario.reset();
      this.documento.set(null);
      this.confirmacion.set(
        `Recibimos tu propuesta por ${this.pesos(Number(v.valor))}. Queda sellada hasta el cierre.`,
      );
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
