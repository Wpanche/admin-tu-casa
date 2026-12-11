import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute } from '@angular/router';
import { ConsejoApi } from '../../core/api/consejo-api';
import type {
  CambioConsejo,
  EleccionConsejo,
  EstadoCambioConsejo,
  VistaConsejo,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { CampoArchivo } from '../../shared/campo-archivo';
import { abrirDescarga } from '../../shared/descargas';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaLocal } from '../../shared/fechas';
import { SELECTOR_FECHA } from '../../shared/selector-fecha';
import { normalizar } from '../../shared/tabla';
import { PersonasCambio } from './personas-cambio';
import { ResultadoEleccion } from './resultado-eleccion';
import { VALIDACION } from '../../shared/validacion';

const NOMBRE_ESTADO: Record<EstadoCambioConsejo, string> = {
  PENDIENTE: 'Por aprobar',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
  CANCELADO: 'Cancelado',
};

const CLASE_ESTADO: Record<EstadoCambioConsejo, string> = {
  PENDIENTE: 'tc-pastilla tc-espera',
  APROBADO: 'tc-pastilla tc-ok',
  RECHAZADO: 'tc-pastilla tc-mal',
  CANCELADO: 'tc-pastilla',
};

/** Un año después de la fecha dada, menos un día (`YYYY-MM-DD`). */
export function finDePeriodo(desde: string): string {
  const [anio, mes, dia] = desde.split('-').map(Number);
  return aFechaLocal(new Date(anio + 1, mes - 1, dia - 1));
}

/**
 * Consejo de administración del conjunto. La administración registra cada cambio que elige la
 * asamblea, con el acta; el consejo vigente lo aprueba por mayoría y tuCasa valida el primero.
 */
@Component({
  selector: 'tc-consejo-administracion',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatAutocompleteModule,
    CampoArchivo,
    SELECTOR_FECHA,
    PersonasCambio,
    ResultadoEleccion,
    VALIDACION,
  ],
  template: `
    <header class="tc-encabezado">
      <div class="tc-encabezado-texto">
        <h1 class="tc-titulo-pagina">Miembros del consejo</h1>
        <p class="tc-lema">
          La asamblea de propietarios elige el consejo de administración (Ley 675, art. 53). Cada
          cambio se registra aquí con el acta.
        </p>
      </div>
    </header>

    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    @if (vista(); as v) {
      @if (v.vencido && v.periodoHasta) {
        <p class="tc-nota tc-nota-atencion" role="note">
          <mat-icon aria-hidden="true">event_busy</mat-icon>
          <span>
            El periodo del consejo venció el {{ v.periodoHasta | date: 'dd/MM/yyyy' }}. El consejo
            actual sigue hasta que se registre el que elija la asamblea.
          </span>
        </p>
      }

      <section class="tc-panel" aria-labelledby="miembros">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>groups</mat-icon></span>
          <h2 id="miembros">Consejo actual</h2>
          @if (v.periodoHasta) {
            <span class="tc-secundario"
              >Periodo hasta {{ v.periodoHasta | date: 'dd/MM/yyyy' }}</span
            >
          }
        </div>
        @if (v.miembros.length === 0) {
          <p class="m-0">El conjunto aún no tiene consejo registrado.</p>
        } @else {
          <ul class="tc-consejeros">
            @for (m of v.miembros; track m.membresiaId) {
              <li>
                <span class="font-medium">{{ m.nombreCompleto }}</span>
                <span class="tc-secundario">desde {{ m.desde | date: 'dd/MM/yyyy' }}</span>
              </li>
            }
          </ul>
        }
      </section>

      @if (v.pendiente; as p) {
        <section class="tc-panel" aria-labelledby="pendiente">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"><mat-icon>how_to_vote</mat-icon></span>
            <h2 id="pendiente">Cambio por aprobar</h2>
            <button mat-stroked-button type="button" (click)="verActa(p)">
              <mat-icon>description</mat-icon> Ver acta
            </button>
          </div>
          <dl class="tc-datos">
            <div>
              <dt>Asamblea</dt>
              <dd>{{ p.fechaAsamblea | date: 'dd/MM/yyyy' }}</dd>
            </div>
            <div>
              <dt>Periodo hasta</dt>
              <dd>{{ p.periodoHasta | date: 'dd/MM/yyyy' }}</dd>
            </div>
          </dl>
          <tc-personas-cambio
            class="mb-4 block"
            [entrantes]="p.entrantes"
            [salientes]="p.salientes"
            id="pendiente"
          />
          @if (p.eleccion) {
            <tc-resultado-eleccion class="mb-3 block" [eleccion]="p.eleccion" />
          }
          @if (p.revisa === 'PLATAFORMA') {
            <p class="tc-nota m-0">
              Es el primer consejo del conjunto: tuCasa lo valida con el acta y te avisa por correo.
            </p>
          } @else {
            <p class="tc-nota mb-3">
              Lo aprueba el consejo actual por mayoría: {{ aFavor(p) }} de
              {{ p.votosNecesarios }} votos a favor necesarios ({{ p.consejerosVigentes }}
              consejeros). Quienes salen también votan.
            </p>
            @if (p.votos.length > 0) {
              <ul class="tc-votos">
                @for (voto of p.votos; track voto.usuarioId) {
                  <li>
                    <span
                      [class]="
                        voto.voto === 'APROBADO' ? 'tc-pastilla tc-ok' : 'tc-pastilla tc-mal'
                      "
                    >
                      {{ voto.voto === 'APROBADO' ? 'A favor' : 'En contra' }}
                    </span>
                    {{ voto.nombreCompleto }}
                    @if (voto.comentario) {
                      <span class="tc-secundario">· {{ voto.comentario }}</span>
                    }
                  </li>
                }
              </ul>
            }
          }
          <div class="tc-acciones mt-3">
            @if (v.puedeVotar && !v.yaVoto) {
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="votar(p, true)">
                Aprobar
              </button>
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="votar(p, false)"
              >
                Rechazar
              </button>
            } @else if (v.yaVoto) {
              <span class="tc-secundario">Ya votaste este cambio.</span>
            }
            @if (esAdmin()) {
              <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar(p)">
                Cancelar cambio
              </button>
            }
          </div>
        </section>
      } @else if (esAdmin()) {
        <section class="tc-panel" aria-labelledby="registrar">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"><mat-icon>edit_note</mat-icon></span>
            <h2 id="registrar">Registrar cambio de consejo</h2>
          </div>
          <p class="tc-nota">
            @if (v.miembros.length === 0) {
              Registra el consejo que eligió la asamblea. Por ser el primero, tuCasa lo valida con
              el acta.
            } @else {
              Registra a quienes eligió la asamblea y a quienes salen. El consejo actual lo aprueba
              por mayoría y, al aprobarse, se aplica solo.
            }
            Los consejeros deben ser propietarios del conjunto. En conjuntos de más de 30 unidades
            el consejo es obligatorio y tiene un número impar de 3 o más miembros.
          </p>
          @if (v.elecciones.length > 0) {
            <div class="tc-elecciones" aria-labelledby="elecciones">
              <h3 id="elecciones">Elecciones en asamblea</h3>
              <ul>
                @for (e of v.elecciones; track e.votacionId) {
                  <li>
                    <span class="min-w-0 flex-1">
                      <span class="font-medium">{{ e.asambleaTitulo }}</span>
                      <span class="tc-secundario">
                        · {{ e.fecha | date: 'dd/MM/yyyy' }} · {{ e.elegidos.length }} de
                        {{ e.puestos }} elegidos</span
                      >
                      @if (e.empatados.length > 0) {
                        <span class="tc-secundario block text-sm"
                          >Hubo empate en el último puesto: agrega a quien eligió la asamblea al
                          desempatar.</span
                        >
                      }
                    </span>
                    @if (eleccionId() === e.votacionId) {
                      <span class="tc-pastilla tc-ok">En uso</span>
                      <button mat-button type="button" (click)="dejarEleccion()">Quitar</button>
                    } @else {
                      <button mat-stroked-button type="button" (click)="usarEleccion(e)">
                        Usar este resultado
                      </button>
                    }
                  </li>
                }
              </ul>
            </div>
          }
          <form [formGroup]="formulario" (ngSubmit)="proponer()" class="flex max-w-2xl flex-col">
            <div class="grid gap-x-4 sm:grid-cols-2">
              <mat-form-field>
                <mat-label>Fecha de la asamblea</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorAsamblea"
                  formControlName="fechaAsamblea"
                  [max]="hoy"
                  (dateChange)="ajustarPeriodo()"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorAsamblea" />
                <mat-datepicker #selectorAsamblea />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Periodo hasta</mat-label>
                <input
                  matInput
                  [matDatepicker]="selectorPeriodo"
                  formControlName="periodoHasta"
                  [min]="manana"
                />
                <mat-datepicker-toggle matIconSuffix [for]="selectorPeriodo" />
                <mat-datepicker #selectorPeriodo />
                <mat-hint>Según el reglamento; suele ser un año.</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>

            @if (v.miembros.length > 0) {
              <fieldset class="tc-grupo">
                <legend>Salen del consejo</legend>
                @for (m of v.miembros; track m.membresiaId) {
                  <mat-checkbox
                    [checked]="salientes().has(m.membresiaId)"
                    (change)="alternarSaliente(m.membresiaId, $event.checked)"
                  >
                    {{ m.nombreCompleto }}
                  </mat-checkbox>
                }
              </fieldset>
            }

            <mat-form-field>
              <mat-label>Entran al consejo</mat-label>
              <mat-icon matIconPrefix aria-hidden="true">search</mat-icon>
              <input
                #campoEntrante
                matInput
                placeholder="Escribe un nombre o una unidad"
                [matAutocomplete]="autoEntrantes"
                (input)="busqueda.set(campoEntrante.value)"
              />
              <mat-autocomplete
                #autoEntrantes="matAutocomplete"
                (optionSelected)="agregarEntrante($event.option.value, campoEntrante)"
              >
                @for (c of opciones(); track c.id) {
                  <mat-option [value]="c.id">
                    {{ c.nombreCompleto }}
                    @if (c.unidad) {
                      <span class="tc-secundario">· {{ c.unidad }}</span>
                    }
                  </mat-option>
                }
                @if (opciones().length === 0 && busqueda().trim()) {
                  <mat-option disabled>Ningún propietario coincide</mat-option>
                }
              </mat-autocomplete>
              <mat-hint>Propietarios activos que no están en el consejo.</mat-hint>
            </mat-form-field>

            <div class="tc-elegidos" aria-live="polite">
              <h3 id="elegidos">Entran ({{ elegidos().length }})</h3>
              @if (elegidos().length === 0) {
                <p class="tc-secundario m-0">Aún no has elegido a nadie.</p>
              } @else {
                <ul aria-labelledby="elegidos">
                  @for (c of elegidos(); track c.id) {
                    <li>
                      <mat-icon aria-hidden="true">person_add</mat-icon>
                      <span class="min-w-0 flex-1">
                        <span class="font-medium">{{ c.nombreCompleto }}</span>
                        @if (c.unidad) {
                          <span class="tc-secundario"> · {{ c.unidad }}</span>
                        }
                      </span>
                      <button
                        mat-icon-button
                        type="button"
                        [attr.aria-label]="'Quitar a ' + c.nombreCompleto"
                        (click)="quitarEntrante(c.id)"
                      >
                        <mat-icon>close</mat-icon>
                      </button>
                    </li>
                  }
                </ul>
              }
            </div>

            <tc-campo-archivo
              etiqueta="Acta de la asamblea (PDF)"
              accept="application/pdf"
              [obligatorio]="true"
              [(archivo)]="acta"
            />

            <p class="mt-3 mb-0" aria-live="polite">
              El consejo queda con <strong>{{ tamanoResultante() }}</strong>
              {{ tamanoResultante() === 1 ? 'miembro' : 'miembros' }}.
            </p>
            @if (eleccionElegida(); as e) {
              <p class="tc-secundario mb-0 mt-1 text-sm">
                Quienes revisen el cambio verán el resultado de la elección de «{{
                  e.asambleaTitulo
                }}».
              </p>
            }
            <div class="mt-3">
              <button mat-flat-button type="submit" [disabled]="!puedeEnviar() || ocupado()">
                {{ v.miembros.length === 0 ? 'Enviar a tuCasa' : 'Enviar al consejo' }}
              </button>
            </div>
          </form>
        </section>
      }

      @if (v.historial.length > 0) {
        <section class="tc-panel" aria-labelledby="historial">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"><mat-icon>history</mat-icon></span>
            <h2 id="historial">Cambios anteriores</h2>
          </div>
          <ul class="tc-historial">
            @for (c of v.historial; track c.id) {
              <li>
                <div class="flex flex-wrap items-center gap-2">
                  <span [class]="claseEstado[c.estado]">{{ nombreEstado[c.estado] }}</span>
                  <span>Asamblea del {{ c.fechaAsamblea | date: 'dd/MM/yyyy' }}</span>
                </div>
                <p class="m-0 text-sm">
                  Entran: {{ personas(c.entrantes) }} · Salen: {{ personas(c.salientes) }}
                </p>
                @if (c.motivoRechazo) {
                  <p class="tc-secundario m-0 text-sm">{{ c.motivoRechazo }}</p>
                }
              </li>
            }
          </ul>
        </section>
      }
    }
  `,
  styles: `
    .tc-consejeros,
    .tc-votos,
    .tc-historial {
      display: grid;
      gap: 0.5rem;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .tc-consejeros li {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 0.25rem 1rem;
      padding-block: 0.5rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-consejeros li:last-child {
      border-bottom: 0;
    }
    .tc-historial li {
      display: grid;
      gap: 0.25rem;
    }
    .tc-datos {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 2rem;
      margin: 0 0 1rem;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font-variant-numeric: tabular-nums;
      }
    }
    .tc-elegidos {
      margin: 0.5rem 0 1rem;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 0.75rem;
      h3 {
        margin: 0 0 0.25rem;
        font: var(--mat-sys-title-small);
      }
      ul {
        margin: 0;
        padding: 0;
        list-style: none;
      }
      li {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        border-bottom: 1px solid var(--mat-sys-outline-variant);
      }
      li:last-child {
        border-bottom: 0;
      }
      li > .mat-icon {
        flex: none;
        color: var(--mat-sys-primary);
      }
    }
    .tc-elecciones {
      margin: 0 0 1rem;
      h3 {
        margin: 0 0 0.25rem;
        font: var(--mat-sys-title-small);
      }
      ul {
        display: grid;
        gap: 0.5rem;
        margin: 0;
        padding: 0;
        list-style: none;
      }
      li {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.5rem 1rem;
        padding: 0.5rem 0.75rem;
        border: 1px solid var(--mat-sys-outline-variant);
        border-radius: 0.75rem;
      }
    }
    .tc-grupo {
      display: flex;
      flex-direction: column;
      margin: 0 0 1rem;
      padding: 0;
      border: 0;
      legend {
        margin-bottom: 0.25rem;
        font: var(--mat-sys-title-small);
      }
    }
  `,
})
export class ConsejoAdministracion {
  private readonly api = inject(ConsejoApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);
  private readonly ruta = inject(ActivatedRoute);
  /** Elección que llega en el enlace desde la asamblea (`?eleccion=`): se usa al cargar. */
  private eleccionDelEnlace = this.ruta.snapshot.queryParamMap.get('eleccion');

  protected readonly hoy = aFechaLocal(new Date());
  protected readonly manana = aFechaLocal(new Date(Date.now() + 86_400_000));
  protected readonly nombreEstado = NOMBRE_ESTADO;
  protected readonly claseEstado = CLASE_ESTADO;

  protected readonly vista = signal<VistaConsejo | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly acta = signal<File | null>(null);
  protected readonly salientes = signal<ReadonlySet<string>>(new Set());
  private readonly entrantes = signal<readonly string[]>([]);
  protected readonly busqueda = signal('');
  /** Elección de la asamblea cuyo resultado se registra. */
  protected readonly eleccionId = signal<string | null>(null);
  protected readonly eleccionElegida = computed(
    () => this.vista()?.elecciones.find((e) => e.votacionId === this.eleccionId()) ?? null,
  );

  /** Candidatos elegidos, en el orden en que se agregaron. */
  protected readonly elegidos = computed(() => {
    const candidatos = this.vista()?.candidatos ?? [];
    return this.entrantes()
      .map((id) => candidatos.find((c) => c.id === id))
      .filter((c) => c !== undefined);
  });

  /** Candidatos sin elegir que coinciden con lo escrito (nombre o unidad, sin tildes). */
  protected readonly opciones = computed(() => {
    const texto = normalizar(this.busqueda());
    const elegidos = new Set(this.entrantes());
    return (this.vista()?.candidatos ?? [])
      .filter((c) => !elegidos.has(c.id))
      .filter((c) => !texto || normalizar(`${c.nombreCompleto} ${c.unidad ?? ''}`).includes(texto))
      .slice(0, 20);
  });

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));

  protected readonly formulario = this.fb.group({
    fechaAsamblea: [this.hoy, Validators.required],
    periodoHasta: [finDePeriodo(this.hoy), Validators.required],
    entrantes: [[] as string[]],
  });

  protected readonly tamanoResultante = computed(
    () => (this.vista()?.miembros.length ?? 0) - this.salientes().size + this.entrantes().length,
  );
  protected readonly puedeEnviar = computed(
    () =>
      !!this.acta() &&
      this.salientes().size + this.entrantes().length > 0 &&
      this.tamanoResultante() > 0,
  );

  constructor() {
    this.formulario.controls.entrantes.valueChanges.subscribe((ids) => this.entrantes.set(ids));
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  protected personas(lista: readonly { nombreCompleto: string }[]): string {
    return lista.map((p) => p.nombreCompleto).join(', ') || 'nadie';
  }

  protected aFavor(cambio: CambioConsejo): number {
    return cambio.votos.filter((v) => v.voto === 'APROBADO').length;
  }

  protected ajustarPeriodo(): void {
    const { fechaAsamblea } = this.formulario.getRawValue();
    if (fechaAsamblea) this.formulario.controls.periodoHasta.setValue(finDePeriodo(fechaAsamblea));
  }

  protected agregarEntrante(id: string, campo: HTMLInputElement): void {
    const actuales = this.formulario.controls.entrantes.value;
    if (!actuales.includes(id)) this.formulario.controls.entrantes.setValue([...actuales, id]);
    campo.value = '';
    this.busqueda.set('');
  }

  protected quitarEntrante(id: string): void {
    this.formulario.controls.entrantes.setValue(
      this.formulario.controls.entrantes.value.filter((e) => e !== id),
    );
  }

  /**
   * Llena el formulario con el resultado de la elección: entran los elegidos que no están en
   * el consejo y salen los consejeros que no quedaron elegidos. La administración puede
   * ajustarlo (por ejemplo, tras un desempate en el salón) antes de enviarlo.
   */
  protected usarEleccion(eleccion: EleccionConsejo): void {
    const vista = this.vista();
    if (!vista) return;
    const elegidos = new Set(eleccion.elegidos.map((p) => p.id));
    const candidatos = new Set(vista.candidatos.map((c) => c.id));
    const fecha = aFechaLocal(new Date(eleccion.fecha));
    this.formulario.patchValue({
      fechaAsamblea: fecha,
      periodoHasta: finDePeriodo(fecha),
      entrantes: eleccion.elegidos.map((p) => p.id).filter((id) => candidatos.has(id)),
    });
    this.salientes.set(
      new Set(vista.miembros.filter((m) => !elegidos.has(m.usuarioId)).map((m) => m.membresiaId)),
    );
    this.eleccionId.set(eleccion.votacionId);
  }

  protected dejarEleccion(): void {
    this.eleccionId.set(null);
  }

  protected alternarSaliente(membresiaId: string, sale: boolean): void {
    this.salientes.update((actual) => {
      const nuevo = new Set(actual);
      if (sale) nuevo.add(membresiaId);
      else nuevo.delete(membresiaId);
      return nuevo;
    });
  }

  protected async proponer(): Promise<void> {
    const acta = this.acta();
    if (!acta || this.formulario.invalid) {
      this.formulario.markAllAsTouched();
      return;
    }
    const { fechaAsamblea, periodoHasta, entrantes } = this.formulario.getRawValue();
    const primero = (this.vista()?.miembros.length ?? 0) === 0;
    await this.ejecutar(async () => {
      await this.api.proponer({
        fechaAsamblea,
        periodoHasta,
        entrantes,
        salientes: [...this.salientes()],
        acta,
        eleccionId: this.eleccionId(),
      });
      this.acta.set(null);
      this.eleccionId.set(null);
      this.salientes.set(new Set());
      this.formulario.reset();
      this.avisos.open(
        primero
          ? 'Cambio enviado a tuCasa. Te avisamos por correo cuando lo valide.'
          : 'Cambio enviado al consejo. Se aplica cuando la mayoría lo apruebe.',
        'Cerrar',
        { duration: 5000 },
      );
      await this.cargar();
    });
  }

  protected async votar(cambio: CambioConsejo, aprueba: boolean): Promise<void> {
    let comentario: string | null = null;
    if (!aprueba) {
      comentario = await pedirTexto(this.dialogo, {
        titulo: 'Rechazar el cambio de consejo',
        etiqueta: 'Motivo',
        descripcion: 'La administración y el consejo verán el motivo.',
        accion: 'Rechazar',
        obligatorio: true,
      });
      if (comentario === null) return;
    }
    await this.ejecutar(async () => {
      const { estado } = await this.api.votar(
        cambio.id,
        aprueba ? 'APROBADO' : 'RECHAZADO',
        comentario,
      );
      const mensajes: Record<EstadoCambioConsejo, string> = {
        PENDIENTE: 'Voto registrado. Faltan votos para decidir.',
        APROBADO: 'Con tu voto se aprobó el cambio: el consejo quedó actualizado.',
        RECHAZADO: 'Con tu voto se rechazó el cambio.',
        CANCELADO: 'El cambio fue cancelado.',
      };
      this.avisos.open(mensajes[estado], 'Cerrar', { duration: 5000 });
      await this.cargar();
    });
  }

  protected async cancelar(cambio: CambioConsejo): Promise<void> {
    const confirmado = await confirmar(this.dialogo, {
      titulo: 'Cancelar el cambio de consejo',
      mensaje: 'El cambio deja de estar por aprobar y los votos registrados se pierden.',
      accion: 'Cancelar cambio',
    });
    if (!confirmado) return;
    await this.ejecutar(async () => {
      await this.api.cancelar(cambio.id);
      this.avisos.open('Cambio cancelado.', 'Cerrar', { duration: 4000 });
      await this.cargar();
    });
  }

  protected async verActa(cambio: CambioConsejo): Promise<void> {
    await this.ejecutar(() => abrirDescarga(async () => (await this.api.acta(cambio.id)).url));
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set(null);
    try {
      const vista = await this.api.consultar();
      this.vista.set(vista);
      const delEnlace = vista.elecciones.find((e) => e.votacionId === this.eleccionDelEnlace);
      this.eleccionDelEnlace = null;
      if (delEnlace && !vista.pendiente) this.usarEleccion(delEnlace);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async ejecutar(accion: () => Promise<void>): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
