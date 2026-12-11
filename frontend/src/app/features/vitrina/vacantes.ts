import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { TipoContrato, Vacante, Vitrina } from '../../core/api/tipos';
import { VitrinaApi } from '../../core/api/vitrina-api';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../../shared/formato';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { CampoPesos } from '../../shared/campo-pesos';

export const CONTRATOS: Record<TipoContrato, string> = {
  TERMINO_INDEFINIDO: 'Término indefinido',
  TERMINO_FIJO: 'Término fijo',
  OBRA_LABOR: 'Obra o labor',
  PRESTACION_SERVICIOS: 'Prestación de servicios',
  MEDIO_TIEMPO: 'Medio tiempo',
};

/** Vacantes de empleo del conjunto. Las hojas de vida llegan por el medio que diga la vacante. */
@Component({
  selector: 'tc-vacantes',
  imports: [
    CampoPesos,
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    @if (vitrina().puedeEditar) {
      <form
        [formGroup]="formulario"
        (ngSubmit)="guardar()"
        class="flex max-w-3xl flex-col gap-1 pt-4"
        [attr.aria-label]="editando() ? 'Editar vacante' : 'Nueva vacante'"
      >
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Cargo</mat-label>
            <input matInput formControlName="cargo" maxlength="120" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Tipo de contrato</mat-label>
            <mat-select formControlName="tipoContrato">
              @for (t of tipos; track t) {
                <mat-option [value]="t">{{ contratos[t] }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap gap-3">
          <mat-form-field class="flex-1">
            <mat-label>Salario mensual (opcional)</mat-label>
            <span matTextPrefix>$&nbsp;</span>
            <input tcPesos matInput min="1" formControlName="salario" />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="flex-1">
            <mat-label>Recibe hojas de vida hasta</mat-label>
            <input matInput [matDatepicker]="selectorFecha1" formControlName="cierra" [min]="hoy" />
            <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
            <mat-datepicker #selectorFecha1 />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
        </div>
        <mat-form-field>
          <mat-label>Descripción y requisitos</mat-label>
          <textarea matInput formControlName="descripcion" rows="4" maxlength="4000"></textarea>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Cómo postularse</mat-label>
          <input matInput formControlName="comoPostular" maxlength="500" />
          <mat-hint>Por ejemplo: hoja de vida al correo de la administración</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <div class="flex flex-wrap items-center gap-3">
          @if (editando()) {
            <button mat-button type="button" (click)="limpiar()">Cancelar</button>
          }
          <button mat-flat-button type="submit" [disabled]="ocupado()">
            {{ editando() ? 'Guardar' : 'Publicar vacante' }}
          </button>
        </div>
      </form>
    }
    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar cargo" />
    <div class="tc-tabla-contenedor mt-4" role="region" aria-label="Vacantes" tabindex="0">
      <table class="tc-tabla w-full">
        <thead>
          <tr>
            <th scope="col" tcColumna="cargo" [tabla]="tabla">Cargo</th>
            <th scope="col" tcColumna="contrato" [tabla]="tabla">Contrato</th>
            <th scope="col" class="tc-num" tcColumna="salario" [tabla]="tabla">Salario</th>
            <th scope="col" tcColumna="cierra" [tabla]="tabla">Cierra</th>
            <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
            @if (vitrina().puedeEditar) {
              <th scope="col"><span class="sr-only">Acciones</span></th>
            }
          </tr>
        </thead>
        <tbody>
          @for (v of tabla.filas(); track v.id) {
            <tr>
              <td>{{ v.cargo }}</td>
              <td>{{ contratos[v.tipoContrato] }}</td>
              <td class="tc-num">{{ v.salario ? pesos(v.salario) : '—' }}</td>
              <td>{{ v.cierra | date: 'mediumDate' }}</td>
              <td>{{ estado(v) }}</td>
              @if (vitrina().puedeEditar) {
                <td>
                  @if (estado(v) === 'Abierta') {
                    <button mat-button type="button" (click)="editar(v)">Editar</button>
                    <button mat-button type="button" [disabled]="ocupado()" (click)="cerrar(v)">
                      Cerrar
                    </button>
                  }
                </td>
              }
            </tr>
          } @empty {
            @if (vitrina().vacantes.length === 0) {
              <tr>
                <td colspan="6">Sin vacantes publicadas.</td>
              </tr>
            }
          }
        </tbody>
      </table>
    </div>
  `,
})
export class Vacantes {
  readonly vitrina = input.required<Vitrina>();
  readonly cambio = output<Vitrina>();

  private readonly api = inject(VitrinaApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly contratos = CONTRATOS;
  protected readonly tipos = Object.keys(CONTRATOS) as TipoContrato[];
  protected readonly pesos = pesos;
  protected readonly hoy = aFechaLocal(new Date());
  private readonly vacantes = computed(() => this.vitrina().vacantes);
  protected readonly tabla = new FiltroTabla<Vacante>(
    this.vacantes,
    [
      { clave: 'cargo', titulo: 'Cargo', valor: (v) => v.cargo, filtro: 'texto' },
      { clave: 'contrato', titulo: 'Contrato', valor: (v) => CONTRATOS[v.tipoContrato] },
      { clave: 'salario', titulo: 'Salario', valor: (v) => v.salario || null, filtro: 'ninguno' },
      { clave: 'cierra', titulo: 'Cierra', valor: (v) => v.cierra, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (v) => this.estado(v) },
    ],
    (v) => v.descripcion,
  );
  protected readonly editando = signal<Vacante | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    cargo: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(120)]],
    tipoContrato: ['TERMINO_INDEFINIDO' as TipoContrato, Validators.required],
    salario: [null as number | null, Validators.min(1)],
    cierra: ['', Validators.required],
    descripcion: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(4000)]],
    comoPostular: ['', [Validators.required, Validators.minLength(5), Validators.maxLength(500)]],
  });

  protected estado(v: Vacante): string {
    if (v.cerradaEn) return 'Cerrada';
    return v.cierra < this.hoy ? 'Vencida' : 'Abierta';
  }

  protected editar(v: Vacante): void {
    this.editando.set(v);
    this.formulario.setValue({
      cargo: v.cargo,
      tipoContrato: v.tipoContrato,
      salario: v.salario ?? null,
      cierra: v.cierra,
      descripcion: v.descripcion,
      comoPostular: v.comoPostular,
    });
  }

  protected limpiar(): void {
    this.editando.set(null);
    this.formulario.reset();
  }

  private async ejecutar(accion: () => Promise<Vitrina>): Promise<boolean> {
    this.ocupado.set(true);
    try {
      this.cambio.emit(await accion());
      return true;
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    const f = this.formulario.getRawValue();
    const entrada = {
      cargo: f.cargo.trim(),
      tipoContrato: f.tipoContrato,
      salario: f.salario || null,
      cierra: f.cierra,
      descripcion: f.descripcion.trim(),
      comoPostular: f.comoPostular.trim(),
    };
    const editando = this.editando();
    const ok = await this.ejecutar(() =>
      editando ? this.api.actualizarVacante(editando.id, entrada) : this.api.crearVacante(entrada),
    );
    if (ok) this.limpiar();
  }

  protected cerrar(v: Vacante): void {
    void this.ejecutar(() => this.api.cerrarVacante(v.id));
  }
}
