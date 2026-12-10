import { DatePipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, OnInit, signal } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { RouterLink } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import { SuscripcionesApi } from '../../core/api/suscripciones-api';
import type { Conjunto, Periodicidad, Tarifa } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_PERIODICIDAD } from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { VALIDACION } from '../../shared/validacion';
import { SELECTOR_FECHA } from '../../shared/selectores-fecha';

const PERIODICIDADES = Object.keys(NOMBRE_PERIODICIDAD) as Periodicidad[];

/** Versión de la tarifa vigente en la fecha: la última que empezó ese día o antes. */
function vigenteEn(tarifas: readonly Tarifa[], fecha: string): Tarifa | undefined {
  return tarifas
    .filter((t) => t.vigenteDesde <= fecha)
    .reduce<Tarifa | undefined>(
      (a, t) => (!a || t.vigenteDesde > a.vigenteDesde ? t : a),
      undefined,
    );
}

/**
 * SUPER_ADMIN: alta de un conjunto con su suscripción. Se elige la versión de la tarifa (la
 * vigente en la fecha de inicio), la periodicidad y la fecha de inicio; la suscripción empieza en
 * prueba con los días de esa tarifa.
 */
@Component({
  selector: 'tc-dialogo-conjunto',
  imports: [
    SELECTOR_FECHA,
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatDialogModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h2 mat-dialog-title>Nuevo conjunto</h2>
    <form [formGroup]="formulario" (ngSubmit)="guardar()">
      <mat-dialog-content class="flex flex-col gap-2">
        <mat-form-field>
          <mat-label>Nombre</mat-label>
          <input matInput formControlName="nombre" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>NIT</mat-label>
          <input matInput formControlName="nit" />
          <mat-hint>Sin puntos; con dígito de verificación separado por guion.</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Dirección</mat-label>
          <input matInput formControlName="direccion" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Ciudad</mat-label>
          <input matInput formControlName="ciudad" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Teléfono (opcional)</mat-label>
          <input matInput formControlName="telefono" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Correo de la administración (opcional)</mat-label>
          <input matInput type="email" formControlName="emailAdministracion" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>

        <h3 class="m-0 mt-2 text-base font-medium">Suscripción a tuCasa</h3>
        @if (cargadas() && tarifas().length === 0) {
          <p class="tc-aviso m-0" role="note">
            Aún no hay tarifa base: regístrala en
            <a routerLink="/plataforma/tarifas" mat-dialog-close>Tarifa y facturación</a> antes de
            crear conjuntos.
          </p>
        }
        <mat-form-field>
          <mat-label>Fecha de inicio</mat-label>
          <input matInput [matDatepicker]="selectorFecha1" formControlName="fechaInicio" [min]="hoy" />
          <mat-datepicker-toggle matIconSuffix [for]="selectorFecha1" />
          <mat-datepicker #selectorFecha1 />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Tarifa</mat-label>
          <mat-select formControlName="tarifaId" (selectionChange)="ajustarInicio($event.value)">
            @for (t of tarifas(); track t.id) {
              <mat-option [value]="t.id">
                {{ t.nombre }} · desde {{ t.vigenteDesde | date: 'dd/MM/yyyy' }}
              </mat-option>
            }
          </mat-select>
          @if (tarifaElegida(); as t) {
            <mat-hint>
              @if (t.diasPrueba > 0) {
                Empieza en prueba por {{ t.diasPrueba }} días.
              } @else {
                Sin prueba: se factura desde el primer día.
              }
            </mat-hint>
          }
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field>
          <mat-label>Periodicidad</mat-label>
          <mat-select formControlName="periodicidad">
            @for (p of periodicidades; track p) {
              <mat-option [value]="p">{{ nombresPeriodicidad[p] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button mat-button type="button" mat-dialog-close>Cancelar</button>
        <button mat-flat-button type="submit" [disabled]="ocupado() || tarifas().length === 0">
          Crear
        </button>
      </mat-dialog-actions>
    </form>
  `,
})
export class DialogoConjunto implements OnInit {
  private readonly api = inject(PlataformaApi);
  private readonly suscripciones = inject(SuscripcionesApi);
  private readonly ref = inject<MatDialogRef<DialogoConjunto, Conjunto>>(MatDialogRef);
  private readonly destruir = inject(DestroyRef);

  protected readonly hoy = aFechaLocal(new Date());
  protected readonly periodicidades = PERIODICIDADES;
  protected readonly nombresPeriodicidad = NOMBRE_PERIODICIDAD;
  protected readonly tarifas = signal<Tarifa[]>([]);
  protected readonly cargadas = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.maxLength(200)]],
    nit: ['', [Validators.required, Validators.pattern(/^[0-9]{6,12}(-[0-9])?$/)]],
    direccion: ['', Validators.required],
    ciudad: ['', Validators.required],
    telefono: [''],
    emailAdministracion: ['', Validators.email],
    fechaInicio: [this.hoy, Validators.required],
    tarifaId: ['', Validators.required],
    periodicidad: ['MENSUAL' as Periodicidad, Validators.required],
  });
  private readonly tarifaId = toSignal(this.formulario.controls.tarifaId.valueChanges, {
    initialValue: '',
  });
  protected readonly tarifaElegida = computed(() =>
    this.tarifas().find((t) => t.id === this.tarifaId()),
  );

  async ngOnInit(): Promise<void> {
    // Al cambiar la fecha de inicio se propone la versión de la tarifa vigente ese día.
    this.formulario.controls.fechaInicio.valueChanges
      .pipe(takeUntilDestroyed(this.destruir))
      .subscribe((fecha) => this.proponer(fecha));
    try {
      this.tarifas.set(await this.suscripciones.tarifas());
      this.proponer(this.formulario.controls.fechaInicio.value);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargadas.set(true);
    }
  }

  private proponer(fecha: string): void {
    const vigente = fecha ? vigenteEn(this.tarifas(), fecha) : undefined;
    if (vigente) this.formulario.controls.tarifaId.setValue(vigente.id);
  }

  /** Una versión que empieza después de la fecha elegida solo aplica desde su vigencia. */
  protected ajustarInicio(tarifaId: string): void {
    const tarifa = this.tarifas().find((t) => t.id === tarifaId);
    const inicio = this.formulario.controls.fechaInicio;
    if (tarifa && tarifa.vigenteDesde > inicio.value) {
      inicio.setValue(tarifa.vigenteDesde, { emitEvent: false });
    }
  }

  protected async guardar(): Promise<void> {
    if (this.formulario.invalid) return;
    this.ocupado.set(true);
    this.error.set('');
    const v = this.formulario.getRawValue();
    try {
      const creado = await this.api.crearConjunto({
        nombre: v.nombre.trim(),
        nit: v.nit.trim(),
        direccion: v.direccion.trim(),
        ciudad: v.ciudad.trim(),
        telefono: v.telefono.trim() || null,
        emailAdministracion: v.emailAdministracion.trim() || null,
        tarifaId: v.tarifaId,
        periodicidad: v.periodicidad,
        fechaInicio: v.fechaInicio,
      });
      this.ref.close(creado);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
