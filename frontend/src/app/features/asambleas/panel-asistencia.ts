import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AsambleasApi } from '../../core/api/asambleas-api';
import type {
  AsistenciaAsamblea,
  DetalleAsamblea,
  Representacion,
  Unidad,
} from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import {
  NOMBRE_ORIGEN,
  NOMBRE_REPRESENTACION,
  NOMBRE_RETIRO,
  formatearPorcentaje,
} from './etiquetas-asambleas';

/**
 * Asistencia de la asamblea. La mesa (administración) registra a quien llega al salón y a
 * quien se retira; la historia completa de llegadas y retiros es la constancia del quórum.
 * En una reunión virtual cada asistente se registra desde la app y la mesa no registra
 * llegadas. Retirar a alguien que se registró desde la app exige un motivo.
 */
@Component({
  selector: 'tc-panel-asistencia',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    Vacio,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    @let d = detalle();
    @if (esAdmin() && d.asamblea.estado === 'EN_CURSO' && d.asamblea.modalidad !== 'VIRTUAL') {
      <section class="max-w-3xl" aria-labelledby="titulo-mesa">
        <h3 id="titulo-mesa" class="tc-titulo-seccion mt-0">Registrar llegada en el salón</h3>
        <form [formGroup]="llegada" (ngSubmit)="registrar()" class="flex flex-wrap gap-x-3">
          <mat-form-field class="min-w-40 flex-1">
            <mat-label>Unidad</mat-label>
            <mat-select formControlName="unidadId">
              @for (u of ausentes(); track u.id) {
                <mat-option [value]="u.id">{{ etiqueta(u) }}</mat-option>
              }
            </mat-select>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field class="min-w-40 flex-1">
            <mat-label>Asiste</mat-label>
            <mat-select formControlName="representacion">
              @for (r of representaciones; track r[0]) {
                <mat-option [value]="r[0]">{{ r[1] }}</mat-option>
              }
            </mat-select>
            <mat-hint>Apoderado: la unidad debe tener poder registrado</mat-hint>
          </mat-form-field>
          @if (representacion() === 'PROPIETARIO') {
            <mat-form-field class="min-w-40 flex-1">
              <mat-label>Documento de quien asiste</mat-label>
              <input matInput formControlName="asistenteDocumento" maxlength="30" />
              @if (esSegunda()) {
                <mat-hint>Obligatorio en segunda convocatoria</mat-hint>
              } @else {
                <mat-hint>Opcional</mat-hint>
              }
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          }
          <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar llegada</button>
        </form>
      </section>
    }

    <section class="mt-4" aria-labelledby="titulo-presentes">
      <h3 id="titulo-presentes" class="tc-titulo-seccion">Presentes ahora</h3>
      @if (presentes().length === 0) {
        <tc-vacio icono="person_off">No hay unidades presentes.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar unidad o asistente" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Unidades presentes" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="asiste" [tabla]="tabla">Asiste</th>
                <th scope="col" class="tc-num" tcColumna="coeficiente" [tabla]="tabla">Coeficiente</th>
                <th scope="col" tcColumna="llegada" [tabla]="tabla">Llegó</th>
                @if (esAdmin()) {
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                }
              </tr>
            </thead>
            <tbody>
              @for (a of tabla.filas(); track a.id) {
                <tr>
                  <td>{{ a.unidad }}</td>
                  <td>
                    {{ nombresRepresentacion[a.representacion] }} · {{ origenes[a.origen] }}
                    @if (a.asistente) {
                      <br /><span class="tc-secundario text-sm">{{ a.asistente }}</span>
                    }
                  </td>
                  <td class="tc-num">{{ porcentaje(a.coeficiente) }}</td>
                  <td>{{ a.llegadaEn | date: 'HH:mm' }}</td>
                  @if (esAdmin()) {
                    <td class="text-right">
                      <button
                        mat-button
                        type="button"
                        [disabled]="ocupado()"
                        (click)="retirar(a)"
                        [attr.aria-label]="'Registrar el retiro de la unidad ' + a.unidad"
                      >
                        Retiro
                      </button>
                    </td>
                  }
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>

    @if (retiros().length > 0) {
      <section class="mt-4" aria-labelledby="titulo-historia">
        <h3 id="titulo-historia" class="tc-titulo-seccion">Retiros</h3>
        <ul class="m-0 list-none p-0 text-sm">
          @for (a of retiros(); track a.id) {
            <li>
              {{ a.unidad }}: llegó a las {{ a.llegadaEn | date: 'HH:mm' }} y salió a las
              {{ a.retiroEn | date: 'HH:mm' }}
              @if (a.retiradaPor) {
                <span class="tc-secundario">· {{ nombresRetiro[a.retiradaPor] }}</span>
              }
              @if (a.motivoRetiro) {
                <span class="tc-secundario">· Motivo: {{ a.motivoRetiro }}</span>
              }
            </li>
          }
        </ul>
      </section>
    }
  `,
})
export class PanelAsistencia {
  readonly detalle = input.required<DetalleAsamblea>();
  readonly esAdmin = input(false);
  readonly unidades = input<Unidad[]>([]);
  readonly cambio = output<void>();

  private readonly api = inject(AsambleasApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  protected readonly representaciones = Object.entries(NOMBRE_REPRESENTACION) as [
    Representacion,
    string,
  ][];
  protected readonly nombresRepresentacion = NOMBRE_REPRESENTACION;
  protected readonly origenes = NOMBRE_ORIGEN;
  protected readonly nombresRetiro = NOMBRE_RETIRO;
  protected readonly porcentaje = formatearPorcentaje;
  protected readonly ocupado = signal(false);

  protected readonly presentes = computed(() =>
    this.detalle().asistencias.filter((a) => a.retiroEn === null),
  );
  protected readonly tabla = new FiltroTabla<AsistenciaAsamblea>(
    this.presentes,
    [
      { clave: 'unidad', titulo: 'Unidad', valor: (a) => a.unidad, filtro: 'texto' },
      {
        clave: 'asiste',
        titulo: 'Asiste',
        valor: (a) => `${NOMBRE_REPRESENTACION[a.representacion]} · ${NOMBRE_ORIGEN[a.origen]}`,
      },
      { clave: 'coeficiente', titulo: 'Coeficiente', valor: (a) => Number(a.coeficiente), filtro: 'ninguno' },
      { clave: 'llegada', titulo: 'Llegó', valor: (a) => a.llegadaEn, filtro: 'ninguno' },
    ],
    (a) => a.asistente ?? '',
  );
  protected readonly retiros = computed(() =>
    this.detalle().asistencias.filter((a) => a.retiroEn !== null),
  );
  protected readonly ausentes = computed(() => {
    const presentes = new Set(this.presentes().map((a) => a.unidadId));
    return this.unidades().filter((u) => u.activa && !presentes.has(u.id));
  });
  protected readonly esSegunda = computed(() => this.detalle().asamblea.convocatoria === 'SEGUNDA');

  protected readonly llegada = inject(NonNullableFormBuilder).group({
    unidadId: ['', Validators.required],
    representacion: ['PROPIETARIO' as Representacion],
    asistenteDocumento: ['', [Validators.maxLength(30), Validators.pattern(/^[0-9A-Za-z.\- ]*$/)]],
  });
  protected readonly representacion = toSignal(this.llegada.controls.representacion.valueChanges, {
    initialValue: this.llegada.controls.representacion.value,
  });

  protected etiqueta(u: Unidad): string {
    return `${u.torreBloque} ${u.numero}`.trim();
  }

  private async ejecutar(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 4000 });
      this.cambio.emit();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async registrar(): Promise<void> {
    const { unidadId, representacion, asistenteDocumento } = this.llegada.getRawValue();
    const documento = representacion === 'PROPIETARIO' ? asistenteDocumento.trim() : '';
    if (this.esSegunda() && representacion === 'PROPIETARIO' && !documento) {
      this.llegada.controls.asistenteDocumento.setErrors({ required: true });
    }
    this.llegada.markAllAsTouched();
    if (this.llegada.invalid) return;
    const listo = await this.ejecutar(
      () =>
        this.api.registrarAsistencia(
          this.detalle().asamblea.id,
          unidadId,
          representacion,
          documento || undefined,
        ),
      'Llegada registrada',
    );
    if (listo) {
      this.llegada.reset({ unidadId: '', representacion: 'PROPIETARIO', asistenteDocumento: '' });
    }
  }

  protected async retirar(a: AsistenciaAsamblea): Promise<void> {
    let motivo: string | undefined;
    if (a.origen === 'APP') {
      const texto = await pedirTexto(this.dialogo, {
        titulo: `Retirar la unidad ${a.unidad}`,
        etiqueta: 'Motivo',
        descripcion:
          'Esta unidad registró su asistencia desde la app. El motivo queda en la historia ' +
          'de la asamblea y en la auditoría.',
        accion: 'Registrar retiro',
      });
      if (!texto) return;
      motivo = texto;
    }
    await this.ejecutar(
      () => this.api.retirarAsistencia(this.detalle().asamblea.id, a.unidadId, motivo),
      `Retiro de la unidad ${a.unidad} registrado`,
    );
  }
}
