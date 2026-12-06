import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { RetencionPlataforma } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

// El mismo rango que valida el servidor (migración 0036).
const DIAS = [
  Validators.required,
  Validators.min(1),
  Validators.max(3650),
  Validators.pattern(/^\d+$/),
];

/**
 * Plazos de retención que tuCasa aplica a todos los conjuntos. Las tareas diarias leen el valor
 * vigente en cada corrida; cada cambio queda en la auditoría con el antes y el después.
 */
@Component({
  selector: 'tc-retencion-datos',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Retención de datos</h1>
    <p class="max-w-3xl">
      Días que se conservan estos datos en todos los conjuntos. Al cumplirse el plazo, una tarea
      diaria los borra de forma definitiva; un plazo más corto aplica también a lo que ya existe en
      la siguiente revisión. Cada cambio queda en la auditoría con el valor anterior y el nuevo.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    <form [formGroup]="formulario" class="flex max-w-3xl flex-col gap-1" (ngSubmit)="guardar()">
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Correos enviados (días)</mat-label>
        <input matInput type="number" min="1" max="3650" formControlName="diasCuerpoCorreos" />
        <mat-hint
          >Se vacían el asunto y el cuerpo de los correos ya despachados. Quedan el destinatario, el
          tipo, el estado y las fechas como constancia del envío.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Avisos push cerrados (días)</mat-label>
        <input matInput type="number" min="1" max="3650" formControlName="diasAvisosPush" />
        <mat-hint
          >Se borran los avisos push ya enviados o fallidos, contados desde que se
          cerraron.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field subscriptSizing="dynamic">
        <mat-label>Eventos de apps de domicilios (días)</mat-label>
        <input matInput type="number" min="1" max="3650" formControlName="diasEventosDomicilios" />
        <mat-hint
          >Se borran los eventos ya procesados con las apps y las marcas de pedidos cancelados,
          contados desde su última actualización.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <p class="tc-secundario m-0 text-sm">
        @if (vigente()?.actualizadoEn; as cuando) {
          Última modificación: {{ cuando | date: 'dd/MM/yyyy HH:mm' }}.
        } @else {
          Rigen los valores por defecto de tuCasa.
        }
        Los emprendimientos cerrados los decide cada conjunto en su configuración.
      </p>
      <div class="mt-2">
        <button mat-flat-button type="submit" [disabled]="ocupado() || !vigente()">
          Guardar plazos
        </button>
      </div>
    </form>
  `,
})
export class RetencionDatos implements OnInit {
  private readonly api = inject(PlataformaApi);
  private readonly aviso = inject(MatSnackBar);
  protected readonly vigente = signal<RetencionPlataforma | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    diasCuerpoCorreos: [0, DIAS],
    diasAvisosPush: [0, DIAS],
    diasEventosDomicilios: [0, DIAS],
  });

  ngOnInit(): void {
    void this.cargar();
  }

  private mostrar(retencion: RetencionPlataforma): void {
    this.vigente.set(retencion);
    this.formulario.reset({
      diasCuerpoCorreos: retencion.diasCuerpoCorreos,
      diasAvisosPush: retencion.diasAvisosPush,
      diasEventosDomicilios: retencion.diasEventosDomicilios,
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      this.mostrar(await this.api.retencion());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    const v = this.formulario.getRawValue();
    this.ocupado.set(true);
    this.error.set(null);
    try {
      this.mostrar(
        await this.api.guardarRetencion({
          diasCuerpoCorreos: Number(v.diasCuerpoCorreos),
          diasAvisosPush: Number(v.diasAvisosPush),
          diasEventosDomicilios: Number(v.diasEventosDomicilios),
        }),
      );
      this.aviso.open('Plazos guardados.', 'Cerrar', { duration: 4000 });
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.ocupado.set(false);
    }
  }
}
