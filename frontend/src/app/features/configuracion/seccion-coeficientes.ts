import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import type { CambioPropuesto, Configuracion, Solicitud, TipoUnidad, Torre, Unidad } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import {
  aDiezmilesimas,
  CIEN_POR_CIENTO,
  coeficienteExacto,
  coeficienteLegible,
  formatearCoeficiente,
} from '../../shared/coeficientes';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import { AyudaCoeficiente } from './ayuda-coeficiente';
import { DialogoUnidad } from './dialogo-unidad';
import { ImportacionUnidades } from './importacion-unidades';
import { MatTooltipModule } from '@angular/material/tooltip';

interface CambioUnidad {
  coeficiente?: string;
  activa?: boolean;
}

interface NuevaUnidad {
  torre: string;
  numero: string;
  tipo: TipoUnidad;
  coeficiente: string;
}

interface Borrador {
  unidades: Record<string, CambioUnidad>;
  nuevas: NuevaUnidad[];
}

const BORRADOR_VACIO: Borrador = { unidades: {}, nuevas: [] };

/** Borrador de altas, bajas y coeficientes con el indicador de la suma (debe ser 100 %). */
@Component({
  selector: 'tc-seccion-coeficientes',
  imports: [
    FormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    ImportacionUnidades,
    MatTooltipModule,
    Vacio,
    AyudaCoeficiente,
    TABLA_FILTRABLE,
  ],
  template: `
    <section class="pt-4" aria-labelledby="suma-titulo">
      <h2 id="suma-titulo" class="text-lg">Suma de coeficientes de las unidades activas</h2>
      <p class="text-2xl font-medium" [class.tc-error]="!sumaCompleta()">
        {{ sumaTexto() }}
        @if (hayCambios()) {
          <span class="text-base font-normal">(vigente: {{ exacto(configuracion().sumaCoeficientes) }})</span>
        }
      </p>
      <mat-progress-bar aria-label="Cargando" mode="determinate" [value]="porcentajeBarra()" aria-hidden="true" />
      @if (!sumaCompleta()) {
        <p class="text-sm">
          La suma debe ser exactamente 100 % para pasar a operación{{ enOperacion() ? ' y para enviar cambios al consejo' : '' }}.
        </p>
      }
      <tc-ayuda-coeficiente />
    </section>

    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (!cargando() && unidades().length === 0 && borrador().nuevas.length === 0) {
      <tc-vacio icono="apartment">
        Aún no hay unidades. Agrégalas una por una o cárgalas desde Excel.
      </tc-vacio>
    } @else {
      <tc-barra-tabla class="mt-4" [tabla]="tabla" etiqueta="Buscar unidad" />
      <div class="tc-tabla-contenedor mt-4" tabindex="0">
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
              <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
              <th scope="col">Coeficiente (%)</th>
              <th scope="col">Activa</th>
              @if (!soloLectura()) {
                <th scope="col"><span class="sr-only">Acciones</span></th>
              }
            </tr>
          </thead>
          <tbody>
            @for (u of tabla.filas(); track u.id) {
              <tr [class.tc-inactivo]="!activaDe(u)">
                <td>{{ u.torreBloque }} {{ u.numero }}</td>
                <td>{{ tipos[u.tipo] }}</td>
                <td>
                  <input
                    class="tc-celda"
                    inputmode="decimal"
                    [attr.aria-label]="'Coeficiente de ' + u.torreBloque + ' ' + u.numero"
                    [disabled]="bloqueado(u.id, 'coeficiente')"
                    [ngModel]="coeficienteDe(u)"
                    (ngModelChange)="cambiarCoeficiente(u, $event)"
                    [class.tc-invalido]="aDiezmilesimas(coeficienteDe(u)) === null"
                    [attr.aria-invalid]="aDiezmilesimas(coeficienteDe(u)) === null"
                  />
                  @if (pendiente(u.id, 'coeficiente')) {
                    <span class="text-sm">En aprobación</span>
                  }
                </td>
                <td>
                  <mat-checkbox
                    [disabled]="bloqueado(u.id, 'activa')"
                    [checked]="activaDe(u)"
                    (change)="cambiarActiva(u, $event.checked)"
                    [aria-label]="'Unidad ' + u.torreBloque + ' ' + u.numero + ' activa'"
                  />
                </td>
                @if (!soloLectura()) {
                  <td>
                    <button mat-icon-button type="button" (click)="editar(u)" aria-label="Editar torre, número o tipo" matTooltip="Editar torre, número o tipo">
                      <mat-icon>edit</mat-icon>
                    </button>
                  </td>
                }
              </tr>
            }
            @for (n of borrador().nuevas; track $index) {
              <tr>
                <td>{{ n.torre }} {{ n.numero }} <span class="text-sm">(nueva)</span></td>
                <td>{{ tipos[n.tipo] }}</td>
                <td>{{ coeficiente(n.coeficiente) }}</td>
                <td>Sí</td>
                <td>
                  <button mat-icon-button type="button" (click)="quitarNueva($index)" aria-label="Quitar del borrador" matTooltip="Quitar del borrador">
                    <mat-icon>close</mat-icon>
                  </button>
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    }

    @if (!soloLectura()) {
      <form class="mt-4 flex flex-col gap-1" (ngSubmit)="agregarNueva()" aria-label="Agregar unidad">
        <h3 class="m-0 text-base">Agregar unidad</h3>
        <div class="flex flex-wrap items-start gap-2">
          <mat-form-field class="w-full sm:w-28">
            <mat-label>Torre</mat-label>
            <input matInput name="torre" [(ngModel)]="nueva.torre" maxlength="40" />
          </mat-form-field>
          <mat-form-field class="w-full sm:w-28">
            <mat-label>Número</mat-label>
            <input matInput name="numero" [(ngModel)]="nueva.numero" maxlength="40" required />
          </mat-form-field>
          <mat-form-field class="w-full sm:w-44">
            <mat-label>Tipo</mat-label>
            <mat-select name="tipo" [(ngModel)]="nueva.tipo">
              @for (t of listaTipos; track t[0]) {
                <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
              }
            </mat-select>
          </mat-form-field>
          <mat-form-field class="w-full sm:w-44">
            <mat-label>Coeficiente (%)</mat-label>
            <input matInput name="coeficiente" inputmode="decimal" [(ngModel)]="nueva.coeficiente" required />
            <mat-hint>Ej. 1,2500 · 4 decimales</mat-hint>
          </mat-form-field>
        </div>
        <div class="flex flex-wrap gap-2">
          <button mat-stroked-button type="submit">Agregar al borrador</button>
        </div>
      </form>

      <div class="mt-4 flex flex-wrap gap-2">
        <button mat-flat-button type="button" [disabled]="!hayCambios() || ocupado()" (click)="proponer()">
          {{ enOperacion() ? 'Enviar al consejo' : 'Aplicar cambios' }}
        </button>
        <button mat-button type="button" [disabled]="!hayCambios()" (click)="descartar()">Descartar borrador</button>
      </div>

      @if (torres().length > 0) {
        <h2 class="mt-6 text-lg">Torres y bloques</h2>
        <ul class="m-0 list-none p-0">
          @for (t of torres(); track t.nombre) {
            <li class="flex items-center gap-2">
              {{ t.nombre || '(sin torre)' }} · {{ t.unidades }} unidades activas
              <button mat-button type="button" (click)="renombrarTorre(t)">Renombrar</button>
            </li>
          }
        </ul>
      }

      <h3 class="mt-6 text-base">Cargar unidades desde Excel</h3>
      <tc-importacion-unidades [enOperacion]="enOperacion()" (aplicada)="importada($event)" />
    }
  `,
})
export class SeccionCoeficientes {
  protected readonly coeficiente = coeficienteLegible;
  protected readonly exacto = coeficienteExacto;
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud | null>();

  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly api = inject(ConfiguracionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipos = NOMBRE_TIPO_UNIDAD;
  protected readonly listaTipos = Object.entries(NOMBRE_TIPO_UNIDAD) as [TipoUnidad, string][];
  protected readonly aDiezmilesimas = aDiezmilesimas;
  protected readonly unidades = signal<Unidad[]>([]);
  /** Coeficiente y «Activa» son celdas editables: solo se busca y filtra por unidad y tipo. */
  protected readonly tabla = new FiltroTabla<Unidad>(this.unidades, [
    { clave: 'unidad', titulo: 'Unidad', valor: (u) => `${u.torreBloque} ${u.numero}`, filtro: 'texto' },
    { clave: 'tipo', titulo: 'Tipo', valor: (u) => this.tipos[u.tipo] },
  ]);
  protected readonly torres = signal<Torre[]>([]);
  protected readonly borrador = signal<Borrador>(BORRADOR_VACIO);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected nueva: NuevaUnidad = { torre: '', numero: '', tipo: 'APARTAMENTO', coeficiente: '' };

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  private readonly pendientes = computed(
    () =>
      new Set(
        this.configuracion()
          .secciones.flatMap((s) => s.parametros)
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );
  private readonly claveBorrador = computed(() => `tucasa.borrador.coeficientes.${this.sesion.conjuntoActivoId() ?? ''}`);

  protected readonly hayCambios = computed(
    () => Object.keys(this.borrador().unidades).length > 0 || this.borrador().nuevas.length > 0,
  );

  private readonly suma = computed(() => {
    let total = 0;
    for (const u of this.unidades()) {
      if (this.activaDe(u)) total += aDiezmilesimas(this.coeficienteDe(u)) ?? 0;
    }
    for (const n of this.borrador().nuevas) total += aDiezmilesimas(n.coeficiente) ?? 0;
    return total;
  });
  protected readonly sumaTexto = computed(() => coeficienteExacto(this.suma() / 10_000));
  protected readonly sumaCompleta = computed(() => this.suma() === CIEN_POR_CIENTO);
  protected readonly porcentajeBarra = computed(() => Math.min(100, this.suma() / 10_000));

  constructor() {
    effect(() => {
      this.configuracion();
      void this.cargar();
    });
    effect(() => this.borrador.set(leerBorrador(this.claveBorrador())));
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    try {
      // Las torres solo sirven para renombrarlas (y el API las da solo a la administración).
      const [unidades, torres] = await Promise.all([
        this.conjuntoApi.unidades(),
        this.soloLectura() ? Promise.resolve([]) : this.conjuntoApi.torres(),
      ]);
      this.unidades.set(unidades);
      this.torres.set(torres);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected pendiente(unidadId: string, campo: 'coeficiente' | 'activa'): boolean {
    return this.pendientes().has(`unidad.${unidadId}.${campo}`);
  }

  protected bloqueado(unidadId: string, campo: 'coeficiente' | 'activa'): boolean {
    return this.soloLectura() || this.pendiente(unidadId, campo) || this.configuracion().solicitudOperacion !== null;
  }

  protected coeficienteDe(u: Unidad): string {
    return this.borrador().unidades[u.id]?.coeficiente ?? u.coeficiente;
  }

  protected activaDe(u: Unidad): boolean {
    return this.borrador().unidades[u.id]?.activa ?? u.activa;
  }

  private actualizarUnidad(u: Unidad, cambio: CambioUnidad): void {
    const actual = { ...this.borrador().unidades[u.id], ...cambio };
    if (actual.coeficiente !== undefined && aDiezmilesimas(actual.coeficiente) === aDiezmilesimas(u.coeficiente)) {
      delete actual.coeficiente;
    }
    if (actual.activa === u.activa) delete actual.activa;
    const unidades = { ...this.borrador().unidades };
    if (Object.keys(actual).length === 0) delete unidades[u.id];
    else unidades[u.id] = actual;
    this.guardarBorrador({ ...this.borrador(), unidades });
  }

  protected cambiarCoeficiente(u: Unidad, valor: string): void {
    this.actualizarUnidad(u, { coeficiente: valor });
  }

  protected cambiarActiva(u: Unidad, activa: boolean): void {
    this.actualizarUnidad(u, { activa });
  }

  protected agregarNueva(): void {
    const numero = this.nueva.numero.trim();
    if (!numero || aDiezmilesimas(this.nueva.coeficiente) === null) {
      this.error.set('Indica el número y un coeficiente mayor que 0 con máximo 4 decimales.');
      return;
    }
    this.error.set('');
    const torre = this.nueva.torre.trim();
    this.guardarBorrador({
      ...this.borrador(),
      nuevas: [...this.borrador().nuevas, { ...this.nueva, torre, numero }],
    });
    this.nueva = { torre, numero: '', tipo: this.nueva.tipo, coeficiente: '' };
  }

  protected quitarNueva(indice: number): void {
    this.guardarBorrador({ ...this.borrador(), nuevas: this.borrador().nuevas.filter((_, i) => i !== indice) });
  }

  protected descartar(): void {
    this.guardarBorrador(BORRADOR_VACIO);
  }

  private guardarBorrador(borrador: Borrador): void {
    this.borrador.set(borrador);
    try {
      if (borrador === BORRADOR_VACIO) localStorage.removeItem(this.claveBorrador());
      else localStorage.setItem(this.claveBorrador(), JSON.stringify(borrador));
    } catch {
      // Sin almacenamiento: el borrador dura mientras la página esté abierta.
    }
  }

  private cambios(): CambioPropuesto[] | null {
    const cambios: CambioPropuesto[] = [];
    for (const [id, cambio] of Object.entries(this.borrador().unidades)) {
      if (cambio.coeficiente !== undefined) {
        const valor = aDiezmilesimas(cambio.coeficiente);
        if (valor === null) return null;
        cambios.push({ parametro: `unidad.${id}.coeficiente`, valor: formatearCoeficiente(valor) });
      }
      if (cambio.activa !== undefined) cambios.push({ parametro: `unidad.${id}.activa`, valor: cambio.activa });
    }
    for (const n of this.borrador().nuevas) {
      cambios.push({
        parametro: `unidad.nueva.${n.torre}|${n.numero}`,
        valor: { tipo: n.tipo, coeficiente: n.coeficiente.replace(',', '.') },
      });
    }
    return cambios;
  }

  protected async proponer(): Promise<void> {
    const cambios = this.cambios();
    if (cambios === null) {
      this.error.set('Hay coeficientes inválidos en el borrador.');
      return;
    }
    if (this.enOperacion() && !this.sumaCompleta()) {
      this.error.set('En operación la suma de los coeficientes debe quedar en 100 %.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Aplicar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Aplicar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      const solicitud = await this.api.proponer(motivo, cambios);
      this.descartar();
      this.propuesta.emit(solicitud);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async editar(u: Unidad): Promise<void> {
    const ref = this.dialogo.open<DialogoUnidad, Unidad, Unidad>(DialogoUnidad, { data: u, width: '28rem' });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Unidad actualizada.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    }
  }

  protected async renombrarTorre(torre: Torre): Promise<void> {
    const nueva = await pedirTexto(this.dialogo, {
      titulo: `Renombrar ${torre.nombre || '(sin torre)'}`,
      etiqueta: 'Nuevo nombre',
      accion: 'Renombrar',
    });
    if (nueva === null) return;
    try {
      const { unidades } = await this.conjuntoApi.renombrarTorre(torre.nombre, nueva);
      this.avisos.open(`Se actualizaron ${unidades} unidades.`, 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected importada(solicitud: Solicitud | null): void {
    this.propuesta.emit(solicitud);
  }
}

function leerBorrador(clave: string): Borrador {
  try {
    const guardado = localStorage.getItem(clave);
    if (!guardado) return BORRADOR_VACIO;
    const datos = JSON.parse(guardado) as Partial<Borrador>;
    return { unidades: datos.unidades ?? {}, nuevas: datos.nuevas ?? [] };
  } catch {
    return BORRADOR_VACIO;
  }
}
