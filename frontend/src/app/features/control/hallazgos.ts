import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, RouterLink } from '@angular/router';
import type { Hallazgo, SeveridadHallazgo } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ESTADO_HALLAZGO, NOMBRE_SEVERIDAD } from '../transparencia/etiquetas-transparencia';
import { VALIDACION } from '../../shared/validacion';

/** Hallazgos de auditoría y revisoría; los propietarios ven los que se les publicaron. */
@Component({
  selector: 'tc-hallazgos',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (puedeCrear()) {
      <section aria-labelledby="nuevo-hallazgo" class="mb-6 max-w-3xl pt-4">
        <h2 id="nuevo-hallazgo" class="text-lg">Registrar un hallazgo</h2>
        <form [formGroup]="formulario" (ngSubmit)="crear()" class="flex flex-col gap-1">
          <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-[2fr_1fr]">
            <mat-form-field>
              <mat-label>Título</mat-label>
              <input matInput formControlName="titulo" maxlength="200" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Severidad</mat-label>
              <mat-select formControlName="severidad">
                @for (s of severidades; track s[0]) {
                  <mat-option [value]="s[0]">{{ s[1] }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-form-field>
            <mat-label>Descripción</mat-label>
            <textarea matInput formControlName="descripcion" rows="4" maxlength="5000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              Registrar hallazgo
            </button>
          </div>
        </form>
      </section>
    }
    <div class="tc-tabla-contenedor mt-4 max-w-5xl" role="region" aria-label="Registrar un hallazgo" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col">Número</th>
          <th scope="col">Hallazgo</th>
          <th scope="col">Severidad</th>
          <th scope="col">Responder antes de</th>
          <th scope="col">Estado</th>
        </tr>
      </thead>
      <tbody>
        @for (h of hallazgos(); track h.id) {
          <tr>
            <td>
              <a [routerLink]="['/control/hallazgos', h.id]" class="font-mono">{{ h.numero }}</a>
            </td>
            <td>
              {{ h.titulo }}<br /><span class="text-sm">{{ h.autorNombre }}</span>
            </td>
            <td>{{ severidad[h.severidad] }}</td>
            <td>{{ h.fechaLimiteRespuesta | date: 'dd/MM/yyyy' }}</td>
            <td>
              {{ estado[h.estado] }}
              @if (h.publicado) {
                <br /><span class="text-sm">Publicado a propietarios</span>
              }
            </td>
          </tr>
        } @empty {
          <tr>
            <td colspan="5">Sin hallazgos.</td>
          </tr>
        }
      </tbody>
    </table>
    </div>
  `,
})
export class Hallazgos {
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);
  private readonly avisos = inject(MatSnackBar);

  protected readonly severidad = NOMBRE_SEVERIDAD;
  protected readonly estado = NOMBRE_ESTADO_HALLAZGO;
  protected readonly severidades = Object.entries(NOMBRE_SEVERIDAD) as [
    SeveridadHallazgo,
    string,
  ][];
  protected readonly puedeCrear = computed(() => this.sesion.tieneRol('AUDITOR', 'REVISOR_FISCAL'));
  protected readonly hallazgos = signal<Hallazgo[]>([]);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    titulo: ['', [Validators.required, Validators.maxLength(200)]],
    severidad: ['OBSERVACION' as SeveridadHallazgo, Validators.required],
    descripcion: ['', [Validators.required, Validators.maxLength(5000)]],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.error.set('');
    try {
      this.hallazgos.set(await this.api.hallazgos());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async crear(): Promise<void> {
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const hallazgo = await this.api.crearHallazgo({
        titulo: v.titulo.trim(),
        descripcion: v.descripcion.trim(),
        severidad: v.severidad,
        evidencias: [],
      });
      await this.router.navigate(['/control/hallazgos', hallazgo.id]);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
