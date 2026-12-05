import { Component, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { PlataformaComercioApi } from '../../../core/api/comercio-api';
import type { CategoriaComercio } from '../../../core/api/tipos';
import { pedirTexto } from '../../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../../shared/errores';
import { Vacio } from '../../../shared/vacio';
import { VALIDACION } from '../../../shared/validacion';

/** Categorías que comparten tiendas y emprendimientos. Una inactiva no recibe publicaciones. */
@Component({
  selector: 'tc-categorias-plataforma',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSlideToggleModule,
    Vacio,
    VALIDACION,
  ],
  template: `
    <div class="flex flex-col gap-4 pt-4">
      <form
        [formGroup]="formulario"
        (ngSubmit)="crear()"
        class="flex max-w-3xl flex-wrap items-center gap-x-3"
      >
        <mat-form-field class="min-w-56 flex-1">
          <mat-label>Nueva categoría</mat-label>
          <input matInput formControlName="nombre" maxlength="60" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <button mat-flat-button type="submit" [disabled]="ocupado()">Agregar</button>
      </form>

      @if (categorias().length === 0) {
        <tc-vacio icono="category">No hay categorías.</tc-vacio>
      } @else {
        <ul class="m-0 flex max-w-3xl list-none flex-col gap-2 p-0">
          @for (c of categorias(); track c.id) {
            <li class="tc-tarjeta flex flex-wrap items-center gap-3">
              <span class="flex-1 font-medium">{{ c.nombre }}</span>
              <mat-slide-toggle
                [checked]="c.activa"
                [disabled]="ocupado()"
                (change)="guardar(c, c.nombre, $event.checked)"
                >Activa</mat-slide-toggle
              >
              <button mat-button type="button" [disabled]="ocupado()" (click)="renombrar(c)">
                Renombrar
              </button>
            </li>
          }
        </ul>
      }
    </div>
  `,
})
export class CategoriasPlataforma {
  readonly categorias = input.required<CategoriaComercio[]>();
  readonly cambio = output<void>();

  private readonly api = inject(PlataformaComercioApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly ocupado = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(60)]],
  });

  private async hacer(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 5000 });
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
      // Recarga también tras un error, para que el interruptor vuelva al estado real.
      this.cambio.emit();
    }
  }

  protected async crear(): Promise<void> {
    if (this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const nombre = this.formulario.getRawValue().nombre.trim();
    if (
      await this.hacer(() => this.api.crearCategoria({ nombre, activa: true }), 'Categoría creada.')
    ) {
      this.formulario.reset();
    }
  }

  protected async guardar(c: CategoriaComercio, nombre: string, activa: boolean): Promise<void> {
    await this.hacer(
      () => this.api.actualizarCategoria(c.id, { nombre, activa }),
      'Categoría actualizada.',
    );
  }

  protected async renombrar(c: CategoriaComercio): Promise<void> {
    const nombre = await pedirTexto(this.dialogo, {
      titulo: `Renombrar «${c.nombre}»`,
      etiqueta: 'Nombre',
      accion: 'Guardar',
    });
    if (nombre !== null) await this.guardar(c, nombre, c.activa);
  }
}
