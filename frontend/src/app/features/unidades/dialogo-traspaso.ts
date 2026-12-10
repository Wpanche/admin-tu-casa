import { Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Ocupante } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { correoConDominio, VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

export interface DatosDialogoTraspaso {
  readonly unidadId: string;
  readonly etiquetaUnidad: string;
  /** Ocupantes vigentes de la unidad: de aquí salen los propietarios y sus hogares. */
  readonly ocupantes: readonly Ocupante[];
}

/** Máximo de compradores en un traspaso (el mismo límite del API). */
const MAXIMO_NUEVOS = 10;

/**
 * Traspaso de propiedad (venta): quiénes venden, quiénes compran y la fecha. Antes de confirmar
 * muestra quiénes salen de la unidad con los que venden.
 */
@Component({
  selector: 'tc-dialogo-traspaso',
  imports: [
    SELECTOR_FECHA,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Traspasar propiedad · {{ datos.etiquetaUnidad }}</h2>
    <form [formGroup]="formulario" (ngSubmit)="registrar()">
      <mat-dialog-content>
        <mat-form-field class="w-full">
          <mat-label>Fecha del traspaso</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="fecha" [max]="hoy" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-hint>El día de la venta (escritura o entrega). No puede ser futura.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>

        <fieldset class="tc-traspaso-grupo">
          <legend>Quiénes venden</legend>
          @for (p of propietarios; track p.membresiaId) {
            <mat-checkbox [checked]="salientes().has(p.membresiaId)" (change)="marcarSaliente(p.membresiaId, $event.checked)">
              {{ p.nombreCompleto }} <span class="tc-secundario">({{ p.email }})</span>
            </mat-checkbox>
          }
        </fieldset>

        <fieldset class="tc-traspaso-grupo" formArrayName="nuevos">
          <legend>Nuevos propietarios</legend>
          @for (fila of formulario.controls.nuevos.controls; track fila; let i = $index) {
            <div class="tc-traspaso-nuevo" [formGroupName]="i">
              <mat-form-field>
                <mat-label>Nombre completo</mat-label>
                <input matInput formControlName="nombreCompleto" autocomplete="off" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Correo electrónico</mat-label>
                <input matInput type="email" formControlName="email" autocomplete="off" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-checkbox formControlName="resideEnUnidad">Reside</mat-checkbox>
              @if (formulario.controls.nuevos.length > 1) {
                <button mat-icon-button type="button" (click)="quitarNuevo(i)" [attr.aria-label]="'Quitar comprador ' + (i + 1)">
                  <mat-icon>close</mat-icon>
                </button>
              }
            </div>
          }
          @if (formulario.controls.nuevos.length < maximoNuevos) {
            <button mat-button type="button" (click)="agregarNuevo()"><mat-icon>add</mat-icon> Agregar otro comprador</button>
          }
        </fieldset>

        @if (salen().length > 0) {
          <div class="tc-aviso" role="note">
            <p class="m-0 font-medium">Salen de la unidad el {{ fechaTexto() }}:</p>
            <ul class="my-1 pl-5">
              @for (o of salen(); track o.membresiaId) {
                <li>{{ o.nombreCompleto }}{{ o.hogarDeId ? ' (de su hogar)' : '' }}</li>
              }
            </ul>
            <p class="m-0 text-sm">
              Se desactivan los vehículos que registraron, se cancelan sus visitas y trasteos pendientes y
              pierden el acceso si no tienen otra unidad. El arriendo, si lo hay, sigue. La cartera es de la
              unidad: pasa a los nuevos propietarios.
            </p>
          </div>
        }
        <p class="text-sm">Cada nuevo propietario recibe un correo con una contraseña temporal válida por 7 días.</p>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado() || salientes().size === 0">Registrar traspaso</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    .tc-traspaso-grupo {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      margin: 0.75rem 0;
      padding: 0;
      border: 0;
    }
    .tc-traspaso-grupo legend {
      margin-bottom: 0.25rem;
      font: var(--mat-sys-title-small);
    }
    .tc-traspaso-nuevo {
      display: grid;
      grid-template-columns: minmax(10rem, 1fr) minmax(12rem, 1.2fr) auto auto;
      align-items: start;
      gap: 0 0.75rem;
    }
    .tc-traspaso-nuevo .mat-mdc-checkbox,
    .tc-traspaso-nuevo .mat-mdc-icon-button {
      margin-top: 0.5rem;
    }
    @media (max-width: 40rem) {
      .tc-traspaso-nuevo {
        grid-template-columns: 1fr auto;
      }
    }
  `,
})
export class DialogoTraspaso {
  protected readonly datos = inject<DatosDialogoTraspaso>(MAT_DIALOG_DATA);
  private readonly api = inject(ConjuntoApi);
  private readonly ref = inject<MatDialogRef<DialogoTraspaso, Ocupante[]>>(MatDialogRef);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly hoy = aFechaLocal(new Date());
  protected readonly maximoNuevos = MAXIMO_NUEVOS;
  protected readonly propietarios = this.datos.ocupantes.filter((o) => o.tipoResidente === 'PROPIETARIO');
  /** Por defecto venden todos: es el caso común (la unidad completa cambia de dueño). */
  protected readonly salientes = signal<ReadonlySet<string>>(new Set(this.propietarios.map((p) => p.membresiaId)));
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = this.fb.group({
    fecha: [this.hoy, [Validators.required]],
    nuevos: this.fb.array([this.nuevoComprador()]),
  });
  private readonly fecha = toSignal(this.formulario.controls.fecha.valueChanges, { initialValue: this.hoy });

  /** Los que venden y los familiares de su hogar. */
  protected readonly salen = computed(() => {
    const venden = this.salientes();
    return this.datos.ocupantes.filter(
      (o) => venden.has(o.membresiaId) || (!!o.hogarDeId && venden.has(o.hogarDeId)),
    );
  });
  protected readonly fechaTexto = computed(() => {
    const [a, m, d] = (this.fecha() || this.hoy).split('-');
    return `${d}/${m}/${a}`;
  });

  protected marcarSaliente(membresiaId: string, marcado: boolean): void {
    this.salientes.update((actual) => {
      const nuevo = new Set(actual);
      if (marcado) nuevo.add(membresiaId);
      else nuevo.delete(membresiaId);
      return nuevo;
    });
  }

  protected agregarNuevo(): void {
    this.formulario.controls.nuevos.push(this.nuevoComprador());
  }

  protected quitarNuevo(indice: number): void {
    this.formulario.controls.nuevos.removeAt(indice);
  }

  protected async registrar(): Promise<void> {
    const fecha = this.formulario.controls.fecha.value;
    if (fecha > this.hoy) {
      this.formulario.controls.fecha.setErrors({ fechaFutura: 'La fecha no puede ser posterior a hoy.' });
    }
    if (this.formulario.invalid || this.salientes().size === 0) {
      this.formulario.markAllAsTouched();
      return;
    }
    this.ocupado.set(true);
    this.error.set('');
    try {
      const nuevos = this.formulario.controls.nuevos.getRawValue().map((n) => ({
        nombreCompleto: n.nombreCompleto.trim(),
        email: n.email.trim().toLowerCase(),
        resideEnUnidad: n.resideEnUnidad,
      }));
      this.ref.close(
        await this.api.traspasarPropiedad(this.datos.unidadId, { fecha, salientes: [...this.salientes()], nuevos }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  private nuevoComprador() {
    return this.fb.group({
      nombreCompleto: ['', [Validators.required, Validators.maxLength(200)]],
      email: ['', [Validators.required, correoConDominio]],
      resideEnUnidad: [true],
    });
  }
}
