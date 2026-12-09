import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RegistrosApi } from '../../core/api/registros-api';
import type { RequisitoVehiculo, TipoVehiculo } from '../../core/api/tipos';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import { Vacio } from '../../shared/vacio';

interface Edicion {
  tipoVehiculo: TipoVehiculo;
  nombre: string;
  descripcion: string;
  pideVencimiento: boolean;
}

const NUEVO: Edicion = {
  tipoVehiculo: 'CARRO',
  nombre: '',
  descripcion: '',
  pideVencimiento: false,
};

/** La administración define qué documentos se piden para cada tipo de vehículo. */
@Component({
  selector: 'tc-requisitos-vehiculo',
  imports: [
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    MatTooltipModule,
    Vacio,
  ],
  template: `
    <p class="m-0 text-sm">
      Quien registra un vehículo sube estos documentos; lo apruebas cuando estén completos y
      vigentes. Quitar o cambiar un requisito no altera los vehículos ya aprobados.
    </p>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (requisitos().length === 0) {
      <tc-vacio icono="assignment">Aún no pides documentos para ningún tipo de vehículo.</tc-vacio>
    }
    @for (g of grupos(); track g.tipo) {
      <h3 class="mb-1 mt-4 text-base">{{ tipos[g.tipo] }}</h3>
      <ul class="tc-lista-requisitos">
        @for (r of g.requisitos; track r.id) {
          <li>
            <div class="min-w-0 flex-1">
              <strong>{{ r.nombre }}</strong>
              @if (r.pideVencimiento) {
                <span class="tc-pastilla tc-info ml-2">Con vencimiento</span>
              }
              @if (r.descripcion) {
                <p class="m-0 text-sm">{{ r.descripcion }}</p>
              }
            </div>
            <button
              mat-icon-button
              type="button"
              (click)="editar(r)"
              [attr.aria-label]="'Editar ' + r.nombre"
              [matTooltip]="'Editar ' + r.nombre"
            >
              <mat-icon>edit</mat-icon>
            </button>
            <button
              mat-icon-button
              type="button"
              (click)="retirar(r)"
              [attr.aria-label]="'Dejar de pedir ' + r.nombre"
              [matTooltip]="'Dejar de pedir ' + r.nombre"
            >
              <mat-icon>delete</mat-icon>
            </button>
          </li>
        }
      </ul>
    }

    <form
      class="mt-4 flex flex-col gap-1"
      (ngSubmit)="guardar()"
      [attr.aria-label]="editando() ? 'Editar documento requerido' : 'Agregar documento requerido'"
    >
      <h3 class="m-0 text-base">
        {{ editando() ? 'Editar documento requerido' : 'Agregar documento requerido' }}
      </h3>
      <div class="flex flex-wrap items-start gap-2">
        <mat-form-field class="w-full sm:w-40">
          <mat-label>Tipo de vehículo</mat-label>
          <mat-select
            name="tipo"
            [(ngModel)]="edicion.tipoVehiculo"
            [disabled]="editando() !== null"
          >
            @for (t of listaTipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
        <mat-form-field class="w-full sm:w-56">
          <mat-label>Documento</mat-label>
          <input
            matInput
            name="nombre"
            [(ngModel)]="edicion.nombre"
            required
            minlength="3"
            maxlength="80"
          />
          <mat-hint>Ej. Licencia de tránsito, SOAT</mat-hint>
        </mat-form-field>
        <mat-form-field class="w-full sm:w-72">
          <mat-label>Indicaciones (opcional)</mat-label>
          <input matInput name="descripcion" [(ngModel)]="edicion.descripcion" maxlength="300" />
        </mat-form-field>
      </div>
      <mat-checkbox name="vence" [(ngModel)]="edicion.pideVencimiento"
        >Tiene fecha de vencimiento (se pide al subirlo)</mat-checkbox
      >
      <div class="flex flex-wrap gap-2">
        <button mat-stroked-button type="submit" [disabled]="ocupado()">
          {{ editando() ? 'Guardar' : 'Agregar' }}
        </button>
        @if (editando()) {
          <button mat-button type="button" (click)="cancelar()">Cancelar</button>
        }
      </div>
    </form>
  `,
  styles: `
    .tc-lista-requisitos {
      margin: 0;
      padding: 0;
      list-style: none;
      border-top: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-lista-requisitos li {
      display: flex;
      align-items: center;
      gap: 0.25rem;
      padding: 0.375rem 0;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
  `,
})
export class RequisitosVehiculo {
  private readonly api = inject(RegistrosApi);
  private readonly dialogo = inject(MatDialog);

  protected readonly tipos = NOMBRE_TIPO_VEHICULO;
  protected readonly listaTipos = Object.entries(NOMBRE_TIPO_VEHICULO) as [TipoVehiculo, string][];
  protected readonly requisitos = signal<RequisitoVehiculo[]>([]);
  protected readonly editando = signal<string | null>(null);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected edicion: Edicion = { ...NUEVO };

  protected readonly grupos = computed(() =>
    this.listaTipos
      .map(([tipo]) => ({
        tipo,
        requisitos: this.requisitos().filter((r) => r.tipoVehiculo === tipo),
      }))
      .filter((g) => g.requisitos.length > 0),
  );

  constructor() {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    try {
      this.requisitos.set(await this.api.requisitosVehiculo());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected editar(r: RequisitoVehiculo): void {
    this.editando.set(r.id);
    this.edicion = {
      tipoVehiculo: r.tipoVehiculo,
      nombre: r.nombre,
      descripcion: r.descripcion ?? '',
      pideVencimiento: r.pideVencimiento,
    };
  }

  protected cancelar(): void {
    this.editando.set(null);
    this.edicion = { ...NUEVO, tipoVehiculo: this.edicion.tipoVehiculo };
  }

  protected async guardar(): Promise<void> {
    const nombre = this.edicion.nombre.trim();
    if (nombre.length < 3) {
      this.error.set('Escribe el nombre del documento (mínimo 3 letras).');
      return;
    }
    const cambio = {
      nombre,
      descripcion: this.edicion.descripcion.trim() || null,
      pideVencimiento: this.edicion.pideVencimiento,
    };
    await this.ejecutar(async () => {
      const id = this.editando();
      if (id) await this.api.actualizarRequisitoVehiculo(id, cambio);
      else
        await this.api.crearRequisitoVehiculo({
          ...cambio,
          tipoVehiculo: this.edicion.tipoVehiculo,
        });
      this.cancelar();
      await this.cargar();
    });
  }

  protected async retirar(r: RequisitoVehiculo): Promise<void> {
    const si = await confirmar(this.dialogo, {
      titulo: `Dejar de pedir «${r.nombre}»`,
      mensaje: 'Los vehículos que se revisen en adelante ya no lo necesitarán.',
      accion: 'Dejar de pedir',
    });
    if (!si) return;
    await this.ejecutar(async () => {
      await this.api.retirarRequisitoVehiculo(r.id);
      await this.cargar();
    });
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    this.error.set('');
    try {
      await accion();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}
