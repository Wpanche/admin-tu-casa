import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { AsambleasApi } from '../../core/api/asambleas-api';
import type {
  DetalleAsamblea,
  MiUnidadAsamblea,
  PostulacionConsejo,
  VotacionAsamblea,
} from '../../core/api/tipos';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { NOMBRE_ESTADO_VOTACION, formatearPeso, proporcion } from './etiquetas-asambleas';

const CLASE_ESTADO: Record<VotacionAsamblea['estado'], string> = {
  PREPARADA: 'tc-info',
  ABIERTA: 'tc-espera',
  CERRADA: 'tc-ok',
};

/** Puestos que se proponen al preparar la elección: impar, de 3 a 7, sin pasar de los postulantes. */
export function puestosSugeridos(postulantes: number): number {
  const tope = Math.min(Math.max(postulantes, 1), 7);
  return tope >= 3 && tope % 2 === 0 ? tope - 1 : tope;
}

/**
 * Elección del consejo de administración en la asamblea (Ley 675, art. 53). La
 * administración anuncia que la asamblea elige consejo; los propietarios se postulan (o la
 * mesa los postula) hasta que se prepara la elección. En la reunión, cada unidad presente
 * marca hasta tantos postulantes como puestos y quedan elegidos los de más votos. El
 * resultado se lleva a «Miembros del consejo» para registrar el cambio con el acta.
 */
@Component({
  selector: 'tc-panel-eleccion-consejo',
  imports: [
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    @let d = detalle();
    @let a = d.asamblea;
    @if (!a.eligeConsejo) {
      <p class="tc-nota">
        <mat-icon aria-hidden="true">groups</mat-icon>
        <span>
          Si esta asamblea elige el consejo de administración, abre las postulaciones: los
          propietarios se postulan desde la app y en la reunión cada unidad vota.
        </span>
      </p>
      <button mat-flat-button type="button" [disabled]="ocupado()" (click)="anunciar()">
        Elegir consejo en esta asamblea
      </button>
    } @else {
      <p class="tc-nota">
        <mat-icon aria-hidden="true">groups</mat-icon>
        <span>
          Esta asamblea elige el consejo de administración. Se postulan propietarios del conjunto
          hasta que la administración prepara la elección; en la reunión cada unidad presente marca
          hasta tantos postulantes como puestos y quedan elegidos los de más votos.
        </span>
      </p>

      <section class="mt-4" aria-labelledby="titulo-postulantes">
        <h3 id="titulo-postulantes" class="tc-titulo-seccion">
          Postulantes ({{ d.postulaciones.length }})
        </h3>
        @if (d.postulaciones.length === 0) {
          <p class="tc-secundario m-0">Aún no se ha postulado nadie.</p>
        } @else {
          <ul class="tc-postulantes">
            @for (p of d.postulaciones; track p.id) {
              <li>
                <mat-icon aria-hidden="true">person</mat-icon>
                <span class="min-w-0 flex-1">
                  <span class="font-medium">{{ p.nombreCompleto }}</span>
                  @if (p.id === d.miPostulacionId) {
                    <span class="tc-pastilla tc-info ml-2">Tú</span>
                  }
                  @if (p.porLaMesa) {
                    <span class="tc-secundario text-sm"> · la registró la mesa</span>
                  }
                  @if (p.presentacion) {
                    <span class="tc-secundario block text-sm">{{ p.presentacion }}</span>
                  }
                </span>
                @if (abiertas() && (p.id === d.miPostulacionId || esAdmin())) {
                  <button
                    mat-button
                    type="button"
                    [disabled]="ocupado()"
                    [attr.aria-label]="
                      p.id === d.miPostulacionId
                        ? 'Retirar mi postulación'
                        : 'Retirar la postulación de ' + p.nombreCompleto
                    "
                    (click)="retirar(p)"
                  >
                    Retirar
                  </button>
                }
              </li>
            }
          </ul>
        }

        @if (d.puedePostularse) {
          <form
            class="mt-3 flex max-w-2xl flex-col"
            [formGroup]="postulacion"
            (ngSubmit)="postularme()"
          >
            <mat-form-field>
              <mat-label>Preséntate (opcional)</mat-label>
              <textarea matInput formControlName="presentacion" rows="2" maxlength="500"></textarea>
              <mat-hint>Los propietarios lo ven junto a tu nombre.</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div>
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Postularme al consejo
              </button>
            </div>
          </form>
        }

        @if (esAdmin() && abiertas()) {
          <div class="mt-4 grid max-w-3xl gap-x-6 gap-y-2 md:grid-cols-2">
            <form [formGroup]="mesa" (ngSubmit)="postular()" aria-label="Postular un propietario">
              <mat-form-field class="w-full">
                <mat-label>Postular a un propietario</mat-label>
                <mat-select formControlName="usuarioId">
                  @for (e of d.elegibles; track e.id) {
                    <mat-option [value]="e.id">
                      {{ e.nombreCompleto }}{{ e.unidad ? ' · ' + e.unidad : '' }}
                    </mat-option>
                  }
                </mat-select>
                <mat-hint>Quien se postula en el salón o se lo pide a la administración.</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-stroked-button type="submit" [disabled]="ocupado()">Postular</button>
            </form>
            <form
              [formGroup]="preparacion"
              (ngSubmit)="preparar()"
              aria-label="Preparar la elección"
            >
              <mat-form-field class="w-full">
                <mat-label>Puestos del consejo</mat-label>
                <input matInput type="number" formControlName="puestos" min="1" max="15" />
                <mat-hint
                  >Número impar de 3 o más si el conjunto tiene más de 30 unidades.</mat-hint
                >
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button
                mat-flat-button
                type="submit"
                [disabled]="ocupado() || d.postulaciones.length === 0"
              >
                Preparar la elección
              </button>
            </form>
          </div>
        }
      </section>

      @if (eleccion(); as v) {
        <section class="tc-tarjeta mt-4" aria-labelledby="titulo-eleccion">
          <div class="flex flex-wrap items-baseline gap-x-3">
            <h3 id="titulo-eleccion" class="m-0 flex-1 text-base font-medium">
              {{ v.enunciado }}
            </h3>
            <span class="tc-pastilla" [class]="claseEstado[v.estado]">{{ estados[v.estado] }}</span>
          </div>
          <p class="tc-secundario m-0 text-sm">
            Cada unidad marca hasta {{ puestos(v) }} postulantes. Quedan elegidos los de más votos.
          </p>

          @if (v.estado !== 'PREPARADA') {
            <ul class="tc-conteo" [attr.aria-label]="'Conteo de ' + v.enunciado">
              @for (c of v.conteo; track $index) {
                <li>
                  <div class="flex flex-wrap items-baseline gap-x-2 text-sm">
                    <span class="flex-1">
                      {{ c.opcion }}
                      @if (v.estado === 'CERRADA' && esElegido(v, $index)) {
                        <span class="tc-pastilla tc-ok ml-1">Elegido</span>
                      }
                      @if (v.estado === 'CERRADA' && esEmpatado(v, $index)) {
                        <span class="tc-pastilla tc-espera ml-1">Empate</span>
                      }
                    </span>
                    <span class="tc-num"
                      >{{ peso(c.peso) }} · {{ c.unidades }}
                      {{ c.unidades === 1 ? 'unidad' : 'unidades' }}</span
                    >
                  </div>
                  <div class="tc-barra-voto" aria-hidden="true">
                    <span [style.width.%]="ancho(v, c.peso)"></span>
                  </div>
                </li>
              }
            </ul>
            <p class="m-0 mt-2 text-sm" role="status">
              {{ v.votosEmitidos }}
              {{ v.votosEmitidos === 1 ? 'unidad votó' : 'unidades votaron' }}.
              @if (v.estado === 'CERRADA') {
                @if (v.sinQuorumAlCierre) {
                  <strong>No se eligió consejo: no había quórum al cerrar la votación.</strong>
                } @else {
                  <strong
                    >Elegidos: {{ nombres(v, v.eleccion?.elegidos ?? []) || 'nadie' }}.</strong
                  >
                  @if ((v.eleccion?.empatados ?? []).length > 0) {
                    Empataron en el último puesto {{ nombres(v, v.eleccion?.empatados ?? []) }}: la
                    asamblea desempata y lo deja en el acta.
                  }
                }
              }
            </p>
          }

          @if (v.estado === 'ABIERTA') {
            @let pendientes = porVotar(v);
            @if (pendientes.length > 0) {
              @if (confirmando()) {
                <div
                  class="tc-aviso mt-3 flex flex-wrap items-center gap-2"
                  role="group"
                  aria-label="Confirmar el voto de la elección"
                >
                  <span class="flex-1 text-sm"
                    >Vas a votar por {{ nombres(v, marcadasOrdenadas()) }} con
                    {{ etiquetas(pendientes) }}. El voto no se cambia.</span
                  >
                  <button
                    mat-button
                    type="button"
                    [disabled]="ocupado()"
                    (click)="confirmando.set(false)"
                  >
                    Volver
                  </button>
                  <button
                    mat-flat-button
                    type="button"
                    [disabled]="ocupado()"
                    (click)="votar(v, pendientes)"
                  >
                    Confirmar voto
                  </button>
                </div>
              } @else {
                <fieldset class="tc-papeleta">
                  <legend>
                    Tu voto ({{ etiquetas(pendientes) }}): marca hasta {{ puestos(v) }} ({{
                      marcadas().size
                    }}
                    de {{ puestos(v) }})
                  </legend>
                  @for (o of v.opciones; track $index) {
                    <mat-checkbox
                      [checked]="marcadas().has($index)"
                      [disabled]="!marcadas().has($index) && marcadas().size >= puestos(v)"
                      (change)="marcar($index, $event.checked)"
                    >
                      {{ o }}
                    </mat-checkbox>
                  }
                </fieldset>
                <button
                  mat-flat-button
                  type="button"
                  class="mt-2"
                  [disabled]="ocupado() || marcadas().size === 0"
                  (click)="confirmando.set(true)"
                >
                  Votar
                </button>
              }
            } @else if (votadas(v).length > 0) {
              <p class="tc-aviso m-0 mt-3 text-sm">
                Votaste por {{ nombres(v, misOpciones(v)) }}. El voto no se cambia.
              </p>
            }
          }

          @if (esAdmin()) {
            <div class="mt-3 flex flex-wrap justify-end gap-2">
              @if (v.estado === 'PREPARADA' && a.estado === 'EN_CURSO') {
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="abrir(v)">
                  Abrir la elección
                </button>
              }
              @if (v.estado === 'ABIERTA') {
                <button mat-flat-button type="button" [disabled]="ocupado()" (click)="cerrar(v)">
                  Cerrar la elección
                </button>
              }
              @if (v.estado === 'CERRADA' && !v.sinQuorumAlCierre) {
                <a
                  mat-stroked-button
                  routerLink="/consejo-administracion"
                  [queryParams]="{ eleccion: v.id }"
                  >Registrar el cambio de consejo</a
                >
              }
            </div>
            @if (v.estado === 'ABIERTA' && sinVoto(v).length > 0) {
              <form
                class="mt-2 flex flex-wrap gap-x-3"
                [formGroup]="votoMesa"
                (ngSubmit)="registrarVotoMesa(v)"
                aria-label="Voto de la mesa en la elección"
              >
                <mat-form-field class="min-w-40 flex-1">
                  <mat-label>Unidad presente</mat-label>
                  <mat-select formControlName="unidadId">
                    @for (u of sinVoto(v); track u.unidadId) {
                      <mat-option [value]="u.unidadId">{{ u.unidad }}</mat-option>
                    }
                  </mat-select>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field class="min-w-56 flex-[2]">
                  <mat-label>Postulantes marcados</mat-label>
                  <mat-select formControlName="opciones" multiple>
                    @for (o of v.opciones; track $index) {
                      <mat-option [value]="$index">{{ o }}</mat-option>
                    }
                  </mat-select>
                  <mat-hint>Hasta {{ puestos(v) }}</mat-hint>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <button mat-stroked-button type="submit" [disabled]="ocupado()">
                  Registrar voto
                </button>
              </form>
            }
          }
        </section>
      }
    }
  `,
  styles: `
    .tc-postulantes,
    .tc-conteo {
      display: grid;
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-conteo {
      margin-top: 0.75rem;
    }
    .tc-postulantes li {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      padding-block: 0.25rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-postulantes li:last-child {
      border-bottom: 0;
    }
    .tc-postulantes li > .mat-icon {
      flex: none;
      color: var(--mat-sys-primary);
    }
    .tc-papeleta {
      display: flex;
      flex-direction: column;
      margin: 0.75rem 0 0;
      padding: 0;
      border: 0;
      legend {
        margin-bottom: 0.25rem;
        font: var(--mat-sys-title-small);
      }
    }
    .tc-barra-voto {
      height: 0.5rem;
      margin-top: 0.25rem;
      border-radius: 999px;
      background: var(--mat-sys-surface-container-highest);
      overflow: hidden;
    }
    .tc-barra-voto > span {
      display: block;
      height: 100%;
      border-radius: inherit;
      background: var(--mat-sys-primary);
    }
  `,
})
export class PanelEleccionConsejo {
  readonly detalle = input.required<DetalleAsamblea>();
  readonly esAdmin = input(false);
  readonly cambio = output<void>();

  private readonly api = inject(AsambleasApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly claseEstado = CLASE_ESTADO;
  protected readonly estados = NOMBRE_ESTADO_VOTACION;
  protected readonly ocupado = signal(false);
  /** Postulantes que marcó el usuario en la papeleta (índices de opción). */
  protected readonly marcadas = signal<ReadonlySet<number>>(new Set());
  protected readonly marcadasOrdenadas = computed(() => [...this.marcadas()].sort((x, y) => x - y));
  protected readonly confirmando = signal(false);

  protected readonly eleccion = computed(
    () => this.detalle().votaciones.find((v) => v.tipo === 'ELECCION_CONSEJO') ?? null,
  );
  /** Se reciben postulaciones hasta que se prepara la elección. */
  protected readonly abiertas = computed(() => {
    const d = this.detalle();
    return (
      d.asamblea.eligeConsejo &&
      (d.asamblea.estado === 'CONVOCADA' || d.asamblea.estado === 'EN_CURSO') &&
      this.eleccion() === null
    );
  });
  private readonly misPresentes = computed(() =>
    this.detalle().misUnidades.filter((m) => m.presente && !m.poderOtorgadoId),
  );

  protected readonly postulacion = this.fb.group({
    presentacion: ['', Validators.maxLength(500)],
  });
  protected readonly mesa = this.fb.group({ usuarioId: ['', Validators.required] });
  protected readonly preparacion = this.fb.group({
    puestos: [5, [Validators.required, Validators.min(1), Validators.max(15)]],
  });
  protected readonly votoMesa = this.fb.group({
    unidadId: ['', Validators.required],
    opciones: [[] as number[], Validators.required],
  });

  constructor() {
    // Mientras la administración no toque el campo, propone puestos según los postulantes.
    effect(() => {
      const postulantes = this.detalle().postulaciones.length;
      if (this.preparacion.pristine) {
        this.preparacion.controls.puestos.setValue(puestosSugeridos(postulantes));
      }
    });
  }

  protected puestos(v: VotacionAsamblea): number {
    return v.eleccion?.puestos ?? 1;
  }

  protected peso(valor: number): string {
    return formatearPeso(valor, this.detalle().asamblea.sistemaVotacion);
  }

  /** La barra compara cada postulante con el más votado. */
  protected ancho(v: VotacionAsamblea, valor: number): number {
    return proporcion(valor, Math.max(...v.conteo.map((c) => c.peso), 0));
  }

  protected esElegido(v: VotacionAsamblea, opcion: number): boolean {
    return v.eleccion?.elegidos.includes(opcion) ?? false;
  }

  protected esEmpatado(v: VotacionAsamblea, opcion: number): boolean {
    return v.eleccion?.empatados.includes(opcion) ?? false;
  }

  protected nombres(v: VotacionAsamblea, opciones: readonly number[]): string {
    return opciones.map((o) => v.opciones[o]).join(', ');
  }

  protected etiquetas(unidades: readonly MiUnidadAsamblea[]): string {
    return unidades.map((m) => m.unidad).join(', ');
  }

  protected porVotar(v: VotacionAsamblea): MiUnidadAsamblea[] {
    return this.misPresentes().filter((m) => v.misOpciones[m.unidadId] === undefined);
  }

  protected votadas(v: VotacionAsamblea): MiUnidadAsamblea[] {
    return this.detalle().misUnidades.filter((m) => v.misOpciones[m.unidadId] !== undefined);
  }

  /** Postulantes que marcaron mis unidades (sin repetir). */
  protected misOpciones(v: VotacionAsamblea): number[] {
    const todas = this.votadas(v).flatMap((m) => v.misOpciones[m.unidadId] ?? []);
    return [...new Set(todas)].sort((x, y) => x - y);
  }

  /** Unidades que registró la mesa en el salón y aún no votan. */
  protected sinVoto(v: VotacionAsamblea): { unidadId: string; unidad: string }[] {
    const votaron = new Set(
      this.detalle()
        .votos.filter((x) => x.votacionId === v.id)
        .map((x) => x.unidadId),
    );
    return this.detalle()
      .asistencias.filter(
        (a) => a.retiroEn === null && a.origen === 'MESA' && !votaron.has(a.unidadId),
      )
      .map((a) => ({ unidadId: a.unidadId, unidad: a.unidad }));
  }

  protected marcar(opcion: number, marcada: boolean): void {
    this.marcadas.update((actual) => {
      const nuevo = new Set(actual);
      if (marcada) nuevo.add(opcion);
      else nuevo.delete(opcion);
      return nuevo;
    });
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

  private get asambleaId(): string {
    return this.detalle().asamblea.id;
  }

  protected anunciar(): Promise<boolean> {
    return this.ejecutar(
      () => this.api.anunciarEleccion(this.asambleaId),
      'Postulaciones al consejo abiertas',
    );
  }

  protected async postularme(): Promise<void> {
    if (this.postulacion.invalid) return;
    const presentacion = this.postulacion.getRawValue().presentacion.trim() || null;
    const listo = await this.ejecutar(
      () => this.api.postularme(this.asambleaId, presentacion),
      'Te postulaste al consejo',
    );
    if (listo) this.postulacion.reset();
  }

  protected async postular(): Promise<void> {
    if (this.mesa.invalid) return;
    const listo = await this.ejecutar(
      () => this.api.postular(this.asambleaId, this.mesa.getRawValue().usuarioId),
      'Postulación registrada',
    );
    if (listo) this.mesa.reset();
  }

  protected async retirar(p: PostulacionConsejo): Promise<void> {
    const propia = p.id === this.detalle().miPostulacionId;
    const confirmado = await confirmar(this.dialogo, {
      titulo: propia ? 'Retirar mi postulación' : 'Retirar la postulación',
      mensaje: propia
        ? 'Dejas de aparecer entre los postulantes. Puedes volver a postularte mientras no se prepare la elección.'
        : `${p.nombreCompleto} deja de aparecer entre los postulantes.`,
      accion: 'Retirar',
    });
    if (!confirmado) return;
    await this.ejecutar(
      () => this.api.retirarPostulacion(this.asambleaId, p.id),
      'Postulación retirada',
    );
  }

  protected async preparar(): Promise<void> {
    if (this.preparacion.invalid) return;
    const { puestos } = this.preparacion.getRawValue();
    const confirmado = await confirmar(this.dialogo, {
      titulo: 'Preparar la elección',
      mensaje: `Se cierran las postulaciones con ${this.detalle().postulaciones.length} postulantes para ${puestos} ${puestos === 1 ? 'puesto' : 'puestos'}. La elección se abre en la reunión.`,
      accion: 'Preparar',
    });
    if (!confirmado) return;
    await this.ejecutar(
      () => this.api.prepararEleccion(this.asambleaId, puestos),
      'Elección preparada',
    );
  }

  protected abrir(v: VotacionAsamblea): Promise<boolean> {
    return this.ejecutar(() => this.api.abrirVotacion(this.asambleaId, v.id), 'Elección abierta');
  }

  protected cerrar(v: VotacionAsamblea): Promise<boolean> {
    return this.ejecutar(() => this.api.cerrarVotacion(this.asambleaId, v.id), 'Elección cerrada');
  }

  protected async votar(v: VotacionAsamblea, unidades: readonly MiUnidadAsamblea[]): Promise<void> {
    const listo = await this.ejecutar(
      () =>
        this.api.votarEleccion(
          this.asambleaId,
          v.id,
          this.marcadasOrdenadas(),
          unidades.map((m) => m.unidadId),
        ),
      'Voto registrado',
    );
    if (listo) {
      this.marcadas.set(new Set());
      this.confirmando.set(false);
    }
  }

  protected async registrarVotoMesa(v: VotacionAsamblea): Promise<void> {
    if (this.votoMesa.invalid) return;
    const { unidadId, opciones } = this.votoMesa.getRawValue();
    const listo = await this.ejecutar(
      () => this.api.registrarVotoEleccionMesa(this.asambleaId, v.id, unidadId, opciones),
      'Voto de la mesa registrado',
    );
    if (listo) this.votoMesa.reset({ unidadId: '', opciones: [] });
  }
}
