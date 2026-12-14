import { Component, computed, ElementRef, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { Miembro, Unidad } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import {
  COLUMNAS_PLANILLA,
  esPegadoDeVariasCeldas,
  filasPegadas,
  filaVacia,
  leerReside,
  problemasDeFila,
  type ColumnaPlanilla,
  type FilaPlanilla,
} from './planilla';

/** Copia del registro sin esa clave. */
function sinClave<V>(registro: Record<string, V>, clave: string): Record<string, V> {
  const copia = { ...registro };
  delete copia[clave];
  return copia;
}

interface Resultado {
  readonly ok: boolean;
  readonly mensaje: string;
}

/**
 * Planilla tipo hoja de cálculo para registrar el propietario de cada unidad: se escribe en las
 * celdas o se pegan columnas copiadas de Excel (nombre, correo y reside) y se invitan todos juntos.
 */
@Component({
  selector: 'tc-planilla-propietarios',
  imports: [FormsModule, MatButtonModule, MatCheckboxModule, MatProgressBarModule, Vacio, TABLA_FILTRABLE],
  template: `
    <p class="tc-secundario max-w-3xl">
      Escribe el nombre y el correo del propietario en cada unidad, o copia las columnas
      <strong>Nombre</strong>, <strong>Correo</strong> y <strong>Reside</strong> (sí/no) desde Excel
      y pégalas en la primera celda. <kbd>Enter</kbd> baja a la siguiente fila. Cada propietario
      recibe un correo con una contraseña temporal válida por 7 días.
    </p>

    <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar unidad o propietario">
      <mat-checkbox [checked]="soloSinPropietario()" (change)="soloSinPropietario.set($event.checked)">
        Solo unidades sin propietario ({{ sinPropietario() }})
      </mat-checkbox>
      @if (conDatos() > 0) {
        <button mat-button type="button" (click)="descartar()" [disabled]="guardando()">Descartar</button>
      }
      <button mat-flat-button type="button" (click)="registrar()" [disabled]="!puedeRegistrar()">
        {{ textoBoton() }}
      </button>
    </tc-barra-tabla>

    @if (cargando() || guardando()) {
      <mat-progress-bar
        aria-label="Procesando"
        [mode]="guardando() ? 'determinate' : 'indeterminate'"
        [value]="avance()"
      />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (conProblemas() > 0) {
      <p class="tc-error text-sm" role="status">
        Hay {{ conProblemas() }} {{ conProblemas() === 1 ? 'fila incompleta' : 'filas incompletas' }}: revisa las celdas en rojo.
      </p>
    }

    @if (!cargando() && filas().length === 0) {
      <tc-vacio icono="task_alt">Todas las unidades activas tienen propietario.</tc-vacio>
    } @else {
      <div class="tc-tabla-contenedor" role="region" aria-label="Planilla de propietarios" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
              <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
              <th scope="col" tcColumna="propietario" [tabla]="tabla">Propietario registrado</th>
              <th scope="col">Nombre completo</th>
              <th scope="col">Correo electrónico</th>
              <th scope="col">Reside</th>
              <th scope="col">Estado</th>
            </tr>
          </thead>
          <tbody>
            @for (u of tabla.filas(); track u.id; let i = $index) {
              @let f = fila(u.id);
              @let problemas = problemasDe(u.id);
              <tr>
                <th scope="row" class="whitespace-nowrap font-normal">{{ u.torreBloque }} {{ u.numero }}</th>
                <td>{{ tipos[u.tipo] }}</td>
                <td>
                  @for (p of propietariosDe(u.id); track p.membresiaId) {
                    <div>
                      {{ p.nombreCompleto }}
                      <span class="tc-secundario text-sm">{{ p.resideEnUnidad ? '· reside' : '· no reside' }}</span>
                    </div>
                  } @empty {
                    <span class="tc-secundario">—</span>
                  }
                </td>
                @if (resultados()[u.id]?.ok) {
                  <td colspan="3" class="tc-secundario">Registrado: queda en «Propietario registrado».</td>
                } @else {
                  <td>
                    <input
                      class="tc-celda planilla-nombre"
                      autocomplete="off"
                      [attr.data-fila]="i"
                      data-columna="nombre"
                      [attr.aria-label]="'Nombre del propietario de ' + u.torreBloque + ' ' + u.numero"
                      [disabled]="guardando()"
                      [ngModel]="f.nombre"
                      (ngModelChange)="cambiar(u, { nombre: $event })"
                      (paste)="pegar($event, i, 'nombre')"
                      (keydown.enter)="bajar($event, i, 'nombre')"
                      [class.tc-invalido]="problemas.includes('Falta el nombre')"
                      [attr.aria-invalid]="problemas.includes('Falta el nombre')"
                    />
                  </td>
                  <td>
                    <input
                      class="tc-celda planilla-correo"
                      type="email"
                      autocomplete="off"
                      [attr.data-fila]="i"
                      data-columna="correo"
                      [attr.aria-label]="'Correo del propietario de ' + u.torreBloque + ' ' + u.numero"
                      [disabled]="guardando()"
                      [ngModel]="f.correo"
                      (ngModelChange)="cambiar(u, { correo: $event })"
                      (paste)="pegar($event, i, 'correo')"
                      (keydown.enter)="bajar($event, i, 'correo')"
                      [class.tc-invalido]="problemas.includes('Falta el correo') || problemas.includes('El correo no es válido')"
                      [attr.aria-invalid]="problemas.includes('Falta el correo') || problemas.includes('El correo no es válido')"
                    />
                  </td>
                  <td>
                    <mat-checkbox
                      [checked]="f.reside"
                      [disabled]="guardando()"
                      (change)="cambiar(u, { reside: $event.checked })"
                      [aria-label]="'El propietario de ' + u.torreBloque + ' ' + u.numero + ' reside en la unidad'"
                    />
                  </td>
                }
                <td class="text-sm">
                  @if (resultados()[u.id]; as r) {
                    <span [class]="r.ok ? 'tc-pastilla tc-ok' : 'tc-error'">{{ r.mensaje }}</span>
                  } @else if (problemas.length > 0) {
                    <span class="tc-error">{{ problemas.join(' · ') }}</span>
                  } @else if (!vacia(f)) {
                    <span class="tc-pastilla tc-espera">Por invitar</span>
                  }
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    }
  `,
  styles: `
    .planilla-nombre {
      width: 16rem;
    }
    .planilla-correo {
      width: 18rem;
    }
    kbd {
      font: inherit;
      padding: 0 0.25rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 4px;
    }
  `,
})
export class PlanillaPropietarios {
  private readonly api = inject(ConjuntoApi);
  private readonly avisos = inject(MatSnackBar);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);

  /** Unidades del conjunto (se listan solo las activas). */
  readonly unidades = input.required<readonly Unidad[]>();

  protected readonly tipos = NOMBRE_TIPO_UNIDAD;
  protected readonly cargando = signal(true);
  protected readonly guardando = signal(false);
  protected readonly avance = signal(0);
  protected readonly error = signal('');
  protected readonly soloSinPropietario = signal(true);
  private readonly propietarios = signal<readonly Miembro[]>([]);
  private readonly borrador = signal<Record<string, FilaPlanilla>>({});
  protected readonly resultados = signal<Record<string, Resultado>>({});

  private readonly propietariosPorUnidad = computed(() => {
    const mapa = new Map<string, Miembro[]>();
    for (const m of this.propietarios()) {
      if (!m.unidadId) continue;
      mapa.set(m.unidadId, [...(mapa.get(m.unidadId) ?? []), m]);
    }
    return mapa;
  });
  private readonly activas = computed(() => this.unidades().filter((u) => u.activa));
  protected readonly sinPropietario = computed(
    () => this.activas().filter((u) => !this.propietariosPorUnidad().has(u.id)).length,
  );
  /** Filas visibles; las que se acaban de registrar siguen a la vista para ver su resultado. */
  protected readonly filas = computed(() =>
    this.soloSinPropietario()
      ? this.activas().filter((u) => !this.propietariosPorUnidad().has(u.id) || this.resultados()[u.id])
      : this.activas(),
  );
  protected readonly tabla = new FiltroTabla<Unidad>(
    this.filas,
    [
      { clave: 'unidad', titulo: 'Unidad', valor: (u) => `${u.torreBloque} ${u.numero}`, filtro: 'texto' },
      { clave: 'tipo', titulo: 'Tipo', valor: (u) => this.tipos[u.tipo] },
      {
        clave: 'propietario',
        titulo: 'Propietario registrado',
        valor: (u) => this.propietariosDe(u.id).map((p) => p.nombreCompleto).join(', '),
        filtro: 'texto',
      },
    ],
    (u) => this.propietariosDe(u.id).map((p) => p.email).join(' '),
  );
  private readonly pendientes = computed(() =>
    this.filas().filter((u) => {
      const f = this.borrador()[u.id];
      return f !== undefined && !filaVacia(f);
    }),
  );
  protected readonly conDatos = computed(() => this.pendientes().length);
  protected readonly conProblemas = computed(
    () => this.pendientes().filter((u) => problemasDeFila(this.borrador()[u.id]).length > 0).length,
  );
  protected readonly puedeRegistrar = computed(
    () => !this.guardando() && this.conDatos() > 0 && this.conProblemas() === 0,
  );
  protected readonly textoBoton = computed(() => {
    const n = this.conDatos();
    if (this.guardando()) return 'Invitando…';
    if (n === 0) return 'Invitar propietarios';
    return n === 1 ? 'Invitar 1 propietario' : `Invitar ${n} propietarios`;
  });

  constructor() {
    void this.cargar();
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const miembros = await this.api.miembros();
      this.propietarios.set(miembros.filter((m) => m.activo && m.tipoResidente === 'PROPIETARIO'));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected propietariosDe(unidadId: string): readonly Miembro[] {
    return this.propietariosPorUnidad().get(unidadId) ?? [];
  }

  /** Valores de la fila: lo escrito o, si no hay nada, la fila vacía con «reside» según el tipo. */
  protected fila(unidadId: string): FilaPlanilla {
    return this.borrador()[unidadId] ?? this.filaInicial(unidadId);
  }

  private filaInicial(unidadId: string): FilaPlanilla {
    const unidad = this.unidades().find((u) => u.id === unidadId);
    return { nombre: '', correo: '', reside: unidad?.tipo !== 'LOCAL' && unidad?.tipo !== 'PARQUEADERO' };
  }

  protected problemasDe(unidadId: string): string[] {
    const f = this.borrador()[unidadId];
    return f ? problemasDeFila(f) : [];
  }

  protected vacia(f: FilaPlanilla): boolean {
    return filaVacia(f);
  }

  protected cambiar(unidad: Unidad, cambio: Partial<FilaPlanilla>): void {
    this.borrador.update((b) => ({ ...b, [unidad.id]: { ...this.fila(unidad.id), ...cambio } }));
    this.limpiarResultado(unidad.id);
  }

  /** Pega un bloque copiado de Excel desde la celda actual hacia la derecha y hacia abajo. */
  protected pegar(evento: ClipboardEvent, filaInicio: number, columna: ColumnaPlanilla): void {
    const texto = evento.clipboardData?.getData('text/plain') ?? '';
    if (!esPegadoDeVariasCeldas(texto)) return;
    evento.preventDefault();
    const filas = this.tabla.filas();
    const columnaInicio = COLUMNAS_PLANILLA.indexOf(columna);
    const bloque = filasPegadas(texto);
    const cambios: Record<string, FilaPlanilla> = {};
    let ignoradas = 0;
    bloque.forEach((celdas, desplazamiento) => {
      const unidad = filas[filaInicio + desplazamiento];
      if (!unidad) {
        ignoradas++;
        return;
      }
      let fila = { ...this.fila(unidad.id) };
      celdas.forEach((valor, c) => {
        const destino = COLUMNAS_PLANILLA[columnaInicio + c];
        if (destino === 'nombre') fila = { ...fila, nombre: valor };
        if (destino === 'correo') fila = { ...fila, correo: valor };
        if (destino === 'reside') fila = { ...fila, reside: leerReside(valor) ?? fila.reside };
      });
      cambios[unidad.id] = fila;
      this.limpiarResultado(unidad.id);
    });
    this.borrador.update((b) => ({ ...b, ...cambios }));
    const pegadas = bloque.length - ignoradas;
    let mensaje = pegadas === 1 ? 'Se pegó 1 fila.' : `Se pegaron ${pegadas} filas.`;
    if (ignoradas > 0) mensaje += ` ${ignoradas} no cupieron: no hay más unidades debajo.`;
    this.avisos.open(mensaje, 'Cerrar', { duration: 4000 });
  }

  /** Enter baja a la misma columna de la fila siguiente, como en una hoja de cálculo. */
  protected bajar(evento: Event, fila: number, columna: ColumnaPlanilla): void {
    evento.preventDefault();
    this.host.nativeElement
      .querySelector<HTMLInputElement>(`input[data-fila="${fila + 1}"][data-columna="${columna}"]`)
      ?.focus();
  }

  protected descartar(): void {
    this.borrador.set({});
    this.resultados.set({});
  }

  /** Invita uno por uno a los propietarios de las filas con datos; las que fallan quedan para corregir. */
  protected async registrar(): Promise<void> {
    if (!this.puedeRegistrar()) return;
    const pendientes = this.pendientes();
    this.guardando.set(true);
    this.avance.set(0);
    this.error.set('');
    let invitados = 0;
    for (const [indice, unidad] of pendientes.entries()) {
      const f = this.borrador()[unidad.id];
      try {
        const email = f.correo.trim().toLowerCase();
        const ocupante = await this.api.invitarOcupante(unidad.id, {
          tipo: 'PROPIETARIO',
          nombreCompleto: f.nombre.trim(),
          email,
          resideEnUnidad: f.reside,
        });
        invitados++;
        // La administración siempre recibe el correo y el estado de la cuenta; los valores por
        // defecto solo satisfacen el tipo (el API los anula para los demás ocupantes).
        const miembro: Miembro = {
          ...ocupante,
          email: ocupante.email ?? email,
          cuentaActiva: ocupante.cuentaActiva ?? true,
          correoSuprimido: ocupante.correoSuprimido ?? false,
          unidadId: unidad.id,
        };
        this.propietarios.update((lista) => [...lista, miembro]);
        this.borrador.update((b) => sinClave(b, unidad.id));
        this.resultados.update((r) => ({ ...r, [unidad.id]: { ok: true, mensaje: 'Invitado' } }));
      } catch (error) {
        this.resultados.update((r) => ({ ...r, [unidad.id]: { ok: false, mensaje: mensajeDeError(error) } }));
      }
      this.avance.set(Math.round(((indice + 1) / pendientes.length) * 100));
    }
    this.guardando.set(false);
    const fallidos = pendientes.length - invitados;
    let mensaje = invitados === 1 ? '1 propietario invitado.' : `${invitados} propietarios invitados.`;
    if (fallidos > 0) mensaje += ` ${fallidos} con error: revisa la columna Estado.`;
    this.avisos.open(mensaje, 'Cerrar', { duration: 6000 });
  }

  private limpiarResultado(unidadId: string): void {
    if (!this.resultados()[unidadId]) return;
    this.resultados.update((r) => sinClave(r, unidadId));
  }
}
