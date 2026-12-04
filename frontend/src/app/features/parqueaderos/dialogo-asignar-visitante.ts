import { DatePipe } from '@angular/common';
import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MAT_DIALOG_DATA, MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { ParqueaderosApi } from '../../core/api/parqueaderos-api';
import type { Acceso, Celda, Ocupacion, TipoVehiculo } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { normalizarPlaca } from './estado-celda';

export interface DatosAsignarVisitante {
  /** Ingresos de visitantes adentro y sin celda. */
  readonly accesos: readonly Acceso[];
  /** Ingreso a preseleccionar (por ejemplo, al llegar desde la validación de la visita). */
  readonly registroAccesoId: string | null;
  /** Placa sugerida si el ingreso no la trae. */
  readonly placa: string | null;
}

const NOMBRE_CATEGORIA: Record<Celda['categoria'], string> = {
  VISITANTE: 'Visitantes',
  PRIVADO: 'Privada ofrecida',
  COMUNAL: 'Comunal',
  MOVILIDAD_REDUCIDA: 'Movilidad reducida',
};

/** Asigna una celda a un visitante con un toque, entre las que sugiere el servidor. */
@Component({
  selector: 'tc-dialogo-asignar-visitante',
  imports: [
    DatePipe,
    FormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSlideToggleModule,
  ],
  template: `
    <h2 mat-dialog-title>Asignar parqueadero a visitante</h2>
    <mat-dialog-content class="flex flex-col gap-3">
      @if (datos.accesos.length === 0) {
        <p class="tc-aviso m-0">No hay visitantes adentro sin parqueadero. Registra primero su ingreso en portería.</p>
      } @else {
        <fieldset class="m-0 border-0 p-0">
          <legend class="mb-1 text-sm font-medium">Visitante</legend>
          <ul class="m-0 flex list-none flex-col gap-1 p-0" role="radiogroup" aria-label="Visitante">
            @for (a of datos.accesos; track a.id) {
              <li>
                <button
                  type="button"
                  role="radio"
                  [attr.aria-checked]="a.id === accesoId()"
                  class="flex w-full cursor-pointer items-center gap-2 rounded-lg border border-solid p-2 text-left"
                  [class.border-[var(--mat-sys-primary)]]="a.id === accesoId()"
                  [class.bg-[var(--mat-sys-primary-container)]]="a.id === accesoId()"
                  [class.border-[var(--mat-sys-outline-variant)]]="a.id !== accesoId()"
                  [class.bg-transparent]="a.id !== accesoId()"
                  style="color: inherit; font: inherit"
                  (click)="elegir(a)"
                >
                  <mat-icon aria-hidden="true">{{ a.id === accesoId() ? 'radio_button_checked' : 'radio_button_unchecked' }}</mat-icon>
                  <span class="flex-1">
                    <strong>{{ a.nombrePersona ?? 'Sin nombre' }}</strong> → {{ a.unidadEtiqueta }}
                    @if (a.placa) {
                      <span class="font-mono">· {{ a.placa }}</span>
                    }
                    <span class="block text-sm opacity-70">Ingresó {{ a.horaEntrada | date: 'HH:mm' }}</span>
                  </span>
                </button>
              </li>
            }
          </ul>
        </fieldset>

        <div class="flex flex-wrap items-center gap-3">
          <mat-button-toggle-group
            [value]="tipoVehiculo()"
            (change)="cambiarTipo($event.value)"
            aria-label="Tipo de vehículo"
          >
            @for (t of tipos; track t) {
              <mat-button-toggle [value]="t">{{ nombresTipo[t] }}</mat-button-toggle>
            }
          </mat-button-toggle-group>
          <mat-slide-toggle [checked]="movilidadReducida()" (change)="cambiarMovilidad($event.checked)">
            Movilidad reducida
          </mat-slide-toggle>
        </div>

        <mat-form-field subscriptSizing="dynamic">
          <mat-label>Placa</mat-label>
          <input
            matInput
            class="font-mono !text-xl"
            autocomplete="off"
            autocapitalize="characters"
            maxlength="10"
            [ngModel]="placa()"
            (ngModelChange)="placa.set($event)"
          />
          <mat-hint>Se toma del ingreso; corrígela si no coincide.</mat-hint>
        </mat-form-field>

        <section aria-labelledby="sugeridas">
          <h3 id="sugeridas" class="m-0 mb-2 text-base">Celdas sugeridas</h3>
          @if (cargando()) {
            <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
          }
          <ul class="m-0 grid list-none grid-cols-2 gap-2 p-0 sm:grid-cols-3">
            @for (c of sugerencias(); track c.id; let primera = $first) {
              <li>
                <button
                  mat-stroked-button
                  type="button"
                  class="!h-auto w-full !py-3"
                  [class.!border-2]="primera"
                  [class.!border-[var(--mat-sys-primary)]]="primera"
                  [disabled]="!puedeAsignar() || ocupado()"
                  [attr.aria-label]="'Asignar celda ' + c.codigo + ', zona ' + c.zona + (primera ? ' (recomendada)' : '')"
                  (click)="asignar(c)"
                >
                  <span class="flex flex-col items-center">
                    <span class="text-2xl font-bold">{{ c.codigo }}</span>
                    <span class="text-xs">{{ c.zona }} · {{ categorias[c.categoria] }}</span>
                    @if (primera) {
                      <span class="text-xs font-medium">Recomendada</span>
                    }
                  </span>
                </button>
              </li>
            } @empty {
              @if (!cargando()) {
                <li class="col-span-full">No hay celdas libres para {{ nombresTipo[tipoVehiculo()].toLowerCase() }}.</li>
              }
            }
          </ul>
        </section>
      }
      @if (error()) {
        <p class="tc-error m-0" role="alert">{{ error() }}</p>
      }
    </mat-dialog-content>
    <mat-dialog-actions>
      <button mat-button type="button" mat-dialog-close>Cancelar</button>
    </mat-dialog-actions>
  `,
})
export class DialogoAsignarVisitante implements OnInit {
  protected readonly datos = inject<DatosAsignarVisitante>(MAT_DIALOG_DATA);
  private readonly ref = inject<MatDialogRef<DialogoAsignarVisitante, Ocupacion>>(MatDialogRef);
  private readonly api = inject(ParqueaderosApi);

  protected readonly tipos: readonly TipoVehiculo[] = ['CARRO', 'MOTO', 'BICICLETA'];
  protected readonly nombresTipo = NOMBRE_TIPO_VEHICULO;
  protected readonly categorias = NOMBRE_CATEGORIA;
  protected readonly accesoId = signal<string | null>(null);
  protected readonly tipoVehiculo = signal<TipoVehiculo>('CARRO');
  protected readonly movilidadReducida = signal(false);
  protected readonly placa = signal('');
  protected readonly sugerencias = signal<Celda[]>([]);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly puedeAsignar = computed(
    () => this.accesoId() !== null && normalizarPlaca(this.placa()).length > 0,
  );
  private consulta = 0;

  ngOnInit(): void {
    const { accesos, registroAccesoId } = this.datos;
    const inicial = accesos.find((a) => a.id === registroAccesoId) ?? (accesos.length === 1 ? accesos[0] : null);
    if (inicial) this.elegir(inicial);
    else if (registroAccesoId) {
      this.error.set('Ese ingreso ya tiene parqueadero o el visitante ya salió.');
    }
    if (accesos.length > 0) void this.cargarSugerencias();
  }

  protected elegir(acceso: Acceso): void {
    this.accesoId.set(acceso.id);
    const placa = acceso.placa ?? (acceso.id === this.datos.registroAccesoId ? this.datos.placa : null);
    this.placa.set(placa ?? '');
  }

  protected cambiarTipo(tipo: TipoVehiculo): void {
    this.tipoVehiculo.set(tipo);
    void this.cargarSugerencias();
  }

  protected cambiarMovilidad(valor: boolean): void {
    this.movilidadReducida.set(valor);
    void this.cargarSugerencias();
  }

  private async cargarSugerencias(): Promise<void> {
    const consulta = ++this.consulta;
    this.cargando.set(true);
    try {
      const celdas = await this.api.sugerencias(this.tipoVehiculo(), this.movilidadReducida());
      if (consulta === this.consulta) this.sugerencias.set(celdas);
    } catch (error) {
      if (consulta === this.consulta) {
        this.sugerencias.set([]);
        this.error.set(mensajeDeError(error));
      }
    } finally {
      if (consulta === this.consulta) this.cargando.set(false);
    }
  }

  protected async asignar(celda: Celda): Promise<void> {
    const registroAccesoId = this.accesoId();
    if (!registroAccesoId || !this.puedeAsignar()) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.ref.close(
        await this.api.asignarVisitante({
          registroAccesoId,
          parqueaderoId: celda.id,
          tipoVehiculo: this.tipoVehiculo(),
          placa: normalizarPlaca(this.placa()) || null,
        }),
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
      // La celda pudo ocuparse mientras tanto: se actualizan las sugerencias.
      void this.cargarSugerencias();
    } finally {
      this.ocupado.set(false);
    }
  }
}
