import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormArray, NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { claveConcepto } from './seccion-cartera';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';
import { VALIDACION } from '../../shared/validacion';
import { CampoPesos } from '../../shared/campo-pesos';

const CATEGORIA = 'egresos.categoria.';
const CATEGORIA_NUEVA = 'egresos.categoria.nueva.';
const MAX_VALOR = 10_000_000_000_000;

const CAMPOS: readonly CampoEscalar[] = [
  { campo: 'umbral_unanimidad', tipo: 'entero', min: 1, max: MAX_VALOR, pesos: true },
  { campo: 'dias_recordatorio', tipo: 'entero', min: 1, max: 30 },
  { campo: 'tope_urgente', tipo: 'entero', min: 1, max: MAX_VALOR, pesos: true },
  { campo: 'dias_aviso_vencimiento', tipo: 'entero', min: 0, max: 30 },
  { campo: 'permite_urgentes', tipo: 'booleano' },
  { campo: 'licitacion_min_propuestas', tipo: 'entero', min: 1, max: 10 },
  { campo: 'umbral_licitacion', tipo: 'entero', min: 1, max: MAX_VALOR, pesos: true },
];

interface CategoriaJson {
  nombre: string;
  activa: boolean;
  presupuestos: Record<string, number>;
}

function esCategoria(valor: unknown): valor is CategoriaJson {
  return typeof valor === 'object' && valor !== null && 'presupuestos' in valor;
}

/** Egresos: reglas de aprobación del consejo y categorías de gasto con su presupuesto anual. */
@Component({
  selector: 'tc-seccion-egresos',
  imports: [
    CampoPesos,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    SeccionEscalares,
    VALIDACION,
  ],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        Todo egreso lo aprueba el consejo antes de pagarse. Por encima del umbral (sumando lo pagado
        al mismo proveedor en los últimos 30 días) se exige la aprobación de todos los consejeros.
        En las licitaciones, adjudicar con menos propuestas que el mínimo y por un valor desde el
        umbral de licitación exige una justificación que vota el consejo.
      </p>
      <tc-seccion-escalares
        seccion="EGRESOS"
        prefijo="egresos."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
      <h3 class="mt-4 text-base">Categorías de gasto</h3>
      <form [formGroup]="formulario" (ngSubmit)="proponer()" class="flex flex-col gap-2">
        <div formArrayName="categorias" class="flex flex-col gap-2">
          @for (grupo of categorias.controls; track grupo; let i = $index) {
            <div
              [formGroupName]="i"
              class="grid grid-cols-1 items-center gap-x-3 rounded-lg border border-solid p-2 sm:grid-cols-[2fr_1.2fr_auto]"
            >
              <mat-form-field>
                <mat-label>Categoría</mat-label>
                <input matInput formControlName="nombre" maxlength="100" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Presupuesto {{ anio }}</mat-label>
                <span matTextPrefix>$&nbsp;</span>
                <input tcPesos matInput formControlName="presupuesto" min="0" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              @if (grupo.controls.id.value) {
                <mat-checkbox formControlName="activa">Activa</mat-checkbox>
              } @else if (!soloLectura()) {
                <button mat-button type="button" (click)="categorias.removeAt(i)">Quitar</button>
              }
            </div>
          } @empty {
            <p class="m-0">Aún no hay categorías; sin ellas no se pueden registrar egresos.</p>
          }
        </div>
        @if (!soloLectura()) {
          <div>
            <button mat-stroked-button type="button" (click)="agregar()">
              <mat-icon>add</mat-icon>
              Agregar categoría
            </button>
          </div>
        }
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        @if (!soloLectura()) {
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">
              {{ enOperacion() ? 'Enviar categorías al consejo' : 'Guardar categorías' }}
            </button>
          </div>
        }
      </form>
    </div>
  `,
})
export class SeccionEgresos {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly campos = CAMPOS;
  protected readonly anio = String(new Date().getFullYear());
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = this.fb.group({
    categorias: this.fb.array<ReturnType<SeccionEgresos['grupo']>>([]),
  });

  protected get categorias(): FormArray<ReturnType<SeccionEgresos['grupo']>> {
    return this.formulario.controls.categorias;
  }

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'EGRESOS')?.parametros ?? [],
  );

  constructor() {
    effect(() => {
      this.categorias.clear();
      for (const p of this.parametros()) {
        if (!p.parametro.startsWith(CATEGORIA) || !esCategoria(p.valor)) continue;
        const grupo = this.grupo(p.parametro.slice(CATEGORIA.length), p.valor);
        const bloqueado =
          this.soloLectura() || p.pendiente || this.configuracion().solicitudOperacion !== null;
        if (bloqueado) grupo.disable();
        this.categorias.push(grupo);
      }
    });
  }

  private grupo(id: string | null, c: CategoriaJson) {
    const presupuesto = c.presupuestos[this.anio];
    return this.fb.group({
      id: [id],
      nombre: [c.nombre, [Validators.required, Validators.maxLength(100)]],
      presupuesto: [presupuesto === undefined ? '' : String(presupuesto), [Validators.min(0)]],
      activa: [c.activa],
      presupuestos: [c.presupuestos],
    });
  }

  protected agregar(): void {
    this.categorias.push(this.grupo(null, { nombre: '', activa: true, presupuestos: {} }));
  }

  private cambios(): CambioPropuesto[] {
    const anteriores = new Map(this.parametros().map((p) => [p.parametro, p.valor]));
    const usadas = new Set<string>();
    const cambios: CambioPropuesto[] = [];
    for (const grupo of this.categorias.controls) {
      if (grupo.disabled) continue;
      const { id, nombre, presupuesto, activa, presupuestos } = grupo.getRawValue();
      const otros: Record<string, number> = Object.fromEntries(
        Object.entries(presupuestos as Record<string, number>).filter(([a]) => a !== this.anio),
      );
      const valor: CategoriaJson = {
        nombre: nombre.trim(),
        activa,
        presupuestos:
          String(presupuesto).trim() === ''
            ? otros
            : { ...otros, [this.anio]: Number(presupuesto) },
      };
      if (id) {
        const anterior = anteriores.get(`${CATEGORIA}${id}`);
        if (JSON.stringify(ordenado(valor)) !== JSON.stringify(ordenado(anterior))) {
          cambios.push({ parametro: `${CATEGORIA}${id}`, valor });
        }
      } else {
        const clave = claveConcepto(valor.nombre, usadas);
        usadas.add(clave);
        cambios.push({ parametro: `${CATEGORIA_NUEVA}${clave}`, valor });
      }
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    const cambios = this.cambios();
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      this.propuesta.emit(await this.api.proponer(motivo, cambios));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }
}

/** Copia con las claves de los presupuestos ordenadas, para comparar sin falsos cambios. */
function ordenado(valor: unknown): unknown {
  if (!esCategoria(valor)) return valor;
  const presupuestos = Object.fromEntries(
    Object.entries(valor.presupuestos).sort(([a], [b]) => a.localeCompare(b)),
  );
  return { nombre: valor.nombre, activa: valor.activa, presupuestos };
}
