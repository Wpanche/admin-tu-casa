import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar } from '@angular/material/snack-bar';
import { GestionApi } from '../../core/api/gestion-api';
import type { Proveedor } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';

/** Directorio de proveedores del conjunto. */
@Component({
  selector: 'tc-proveedores',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatInputModule,
    VALIDACION,
  ],
  template: `
    @if (esAdmin()) {
      <form
        [formGroup]="formulario"
        (ngSubmit)="guardar()"
        class="flex max-w-4xl flex-wrap items-center gap-3 pt-4"
      >
        <mat-form-field class="flex-1">
          <mat-label>Nombre o razón social</mat-label>
          <input matInput formControlName="nombre" maxlength="150" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="w-40">
          <mat-label>NIT</mat-label>
          <input matInput formControlName="nit" maxlength="20" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="flex-1">
          <mat-label>Contacto (opcional)</mat-label>
          <input matInput formControlName="contacto" maxlength="300" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (editando()) {
          <mat-checkbox formControlName="activo">Activo</mat-checkbox>
          <button mat-button type="button" (click)="limpiar()">Cancelar</button>
        }
        <button mat-flat-button type="submit" [disabled]="ocupado()">
          {{ editando() ? 'Guardar' : 'Agregar' }}
        </button>
      </form>
    }
    <div class="tc-tabla-contenedor mt-2 max-w-4xl" role="region" aria-label="Proveedores" tabindex="0">
    <table class="tc-tabla w-full">
      <thead>
        <tr>
          <th scope="col">Proveedor</th>
          <th scope="col">NIT</th>
          <th scope="col">Contacto</th>
          <th scope="col">Estado</th>
          @if (esAdmin()) {
            <th scope="col"><span class="sr-only">Acciones</span></th>
          }
        </tr>
      </thead>
      <tbody>
        @for (p of proveedores(); track p.id) {
          <tr>
            <td>{{ p.nombre }}</td>
            <td class="font-mono">{{ p.nit }}</td>
            <td>{{ p.contacto ?? '—' }}</td>
            <td>{{ p.activo ? 'Activo' : 'Inactivo' }}</td>
            @if (esAdmin()) {
              <td><button mat-button type="button" (click)="editar(p)">Editar</button></td>
            }
          </tr>
        } @empty {
          <tr>
            <td colspan="5">Sin proveedores registrados.</td>
          </tr>
        }
      </tbody>
    </table>
    </div>
  `,
})
export class Proveedores {
  readonly proveedores = input.required<Proveedor[]>();
  readonly cambio = output<void>();

  private readonly api = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly editando = signal<Proveedor | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.maxLength(150)]],
    nit: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(20)]],
    contacto: ['', Validators.maxLength(300)],
    activo: [true],
  });

  protected editar(p: Proveedor): void {
    this.editando.set(p);
    this.formulario.setValue({
      nombre: p.nombre,
      nit: p.nit,
      contacto: p.contacto ?? '',
      activo: p.activo,
    });
  }

  protected limpiar(): void {
    this.editando.set(null);
    this.formulario.reset();
  }

  protected async guardar(): Promise<void> {
    const v = this.formulario.getRawValue();
    const entrada = {
      nombre: v.nombre.trim(),
      nit: v.nit.trim(),
      contacto: v.contacto.trim() || null,
      activo: v.activo,
    };
    const editando = this.editando();
    this.ocupado.set(true);
    try {
      if (editando) await this.api.actualizarProveedor(editando.id, entrada);
      else await this.api.crearProveedor(entrada);
      this.limpiar();
      this.cambio.emit();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
