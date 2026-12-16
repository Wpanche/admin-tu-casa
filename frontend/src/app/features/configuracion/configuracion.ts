import {
  Component,
  computed,
  effect,
  ElementRef,
  inject,
  input,
  linkedSignal,
  signal,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatSelectModule } from '@angular/material/select';
import { Router, RouterLink } from '@angular/router';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type {
  Configuracion as ConfiguracionVigente,
  Paso,
  PrimerosPasos,
  Solicitud,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { DetalleSolicitud } from './detalle-solicitud';
import { Historial } from './historial';
import { SeccionAdministradores } from './seccion-administradores';
import { SeccionCartera } from './seccion-cartera';
import { SeccionCoeficientes } from './seccion-coeficientes';
import { SeccionGeneral } from './seccion-general';
import { SeccionParqueaderos } from './seccion-parqueaderos';
import { SeccionPorteria } from './seccion-porteria';
import { SeccionConvivencia } from './seccion-convivencia';
import { SeccionRecaudo } from './seccion-recaudo';
import { SeccionZonas } from './seccion-zonas';
import { SeccionAuditoria } from './seccion-auditoria';
import { SeccionContabilidad } from './seccion-contabilidad';
import { SeccionEgresos } from './seccion-egresos';
import { SeccionComercio } from './seccion-comercio';
import { SeccionDomicilios } from './seccion-domicilios';
import { SeccionReglamento } from './seccion-reglamento';
import { SeccionRetencion } from './seccion-retencion';
import { abrirPrimerosPasos, conteoPasos } from './dialogo-primeros-pasos';
import {
  CLAVE_DE_SECCION,
  type ClaveSeccion,
  gruposPara,
  type VistaConfiguracion,
} from './secciones';

/**
 * Configuración del conjunto por secciones agrupadas (menú lateral; en pantallas angostas, una
 * lista desplegable). La administración la edita; el consejo la ve en solo lectura y vota las
 * solicitudes. La sección abierta va en la URL.
 */
@Component({
  selector: 'tc-configuracion',
  imports: [
    MatFormFieldModule,
    MatIconModule,
    MatSelectModule,
    RouterLink,
    MatButtonModule,
    MatProgressBarModule,
    SeccionGeneral,
    SeccionCoeficientes,
    SeccionAdministradores,
    SeccionPorteria,
    SeccionParqueaderos,
    SeccionRecaudo,
    SeccionCartera,
    SeccionZonas,
    SeccionConvivencia,
    SeccionEgresos,
    SeccionAuditoria,
    SeccionContabilidad,
    SeccionComercio,
    SeccionDomicilios,
    SeccionReglamento,
    SeccionRetencion,
    Historial,
    DetalleSolicitud,
  ],
  template: `
    <h1 class="text-2xl">
      {{ vista() === 'consejo' ? 'Consejo de administración' : 'Configuración del conjunto' }}
    </h1>
    @if (cargando() && !configuracion()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (configuracion(); as c) {
      <div class="tc-config-etapa">
        <mat-icon aria-hidden="true">{{
          c.etapa === 'CONFIGURACION_INICIAL' ? 'construction' : 'verified'
        }}</mat-icon>
        <div class="min-w-0 flex-1">
          @if (auditoria()) {
            @if (c.etapa === 'CONFIGURACION_INICIAL') {
              <p class="m-0">
                <strong>Configuración inicial.</strong> Consultas cómo está quedando configurado el
                conjunto. Los datos los define la administración y el consejo los aprueba; tú no
                votas ni cambias nada.
              </p>
            } @else {
              <p class="m-0">
                <strong>En operación.</strong> Consultas la configuración vigente, las solicitudes
                que esperan al consejo y el historial de cambios. Los cambios los propone la
                administración y los aprueba el consejo; tú no votas ni cambias nada.
              </p>
            }
          } @else if (soloLectura()) {
            @if (c.etapa === 'CONFIGURACION_INICIAL' && c.solicitudOperacion) {
              <p class="m-0">
                <strong>Configuración inicial.</strong> La administración ya envió la configuración
                completa; revísala y vota en <strong>Solicitudes</strong>. Con la aprobación de
                todos los consejeros el conjunto pasa a operación.
              </p>
            } @else if (c.etapa === 'CONFIGURACION_INICIAL') {
              <p class="m-0">
                <strong>Configuración inicial.</strong> Aquí consultas cómo está quedando
                configurado el conjunto; los datos los define la administración. Cuando termine, te
                llegará la configuración completa en <strong>Solicitudes</strong>; con la aprobación
                de todos los consejeros el conjunto pasa a operación.
              </p>
            } @else {
              <p class="m-0">
                <strong>En operación.</strong> Aquí consultas la configuración vigente. Cada cambio
                que propone la administración te llega en <strong>Solicitudes</strong> y se aplica
                solo con la aprobación de todos los consejeros; un rechazo lo rechaza y vence a los
                7 días sin respuesta.
              </p>
            }
          } @else if (c.etapa === 'CONFIGURACION_INICIAL') {
            <p class="m-0">
              <strong>Configuración inicial.</strong> Los cambios se aplican de inmediato y quedan
              en el historial. Cuando todo esté listo, la configuración completa se envía al
              consejo; con la aprobación de todos los consejeros el conjunto pasa a operación.
            </p>
          } @else {
            <p class="m-0">
              <strong>En operación.</strong> Cada cambio se envía al consejo y se aplica solo con la
              aprobación de todos los consejeros; un rechazo lo rechaza y vence a los 7 días sin
              respuesta.
            </p>
          }
        </div>
        @if (!soloLectura() && c.etapa === 'CONFIGURACION_INICIAL' && listaPasos(); as p) {
          <button mat-stroked-button type="button" (click)="verPasos(p.pasos)">
            <mat-icon aria-hidden="true">checklist</mat-icon>
            Primeros pasos · {{ conteoPasos(p.pasos) }}
          </button>
        }
        @if (c.etapa === 'CONFIGURACION_INICIAL' && !soloLectura() && !c.solicitudOperacion) {
          <button
            mat-flat-button
            type="button"
            [disabled]="ocupado()"
            (click)="solicitarOperacion()"
          >
            Enviar al consejo para pasar a operación
          </button>
        }
      </div>
      @if (c.solicitudOperacion && vista() === 'consejo' && activa() !== 'solicitudes') {
        <div class="tc-nota mb-4 max-w-4xl">
          <mat-icon aria-hidden="true">how_to_vote</mat-icon>
          <p class="m-0 flex-1">
            La administración envió la configuración completa para pasar a operación y espera tu
            voto.
          </p>
          <button mat-flat-button type="button" (click)="irA('solicitudes')">
            Revisar y votar
          </button>
        </div>
      }
      @if (!soloLectura() && c.solicitudOperacion; as s) {
        <h2 class="text-lg">Solicitud de paso a operación</h2>
        <tc-detalle-solicitud
          class="mb-4 block max-w-4xl"
          [solicitud]="s"
          (actualizada)="recargar()"
        />
      }
      <div id="secciones" class="tc-config">
        <mat-form-field class="tc-config-selector" subscriptSizing="dynamic">
          <mat-label>Sección</mat-label>
          <mat-select [value]="activa()" (valueChange)="irA($event)">
            @for (g of grupos(); track g.titulo) {
              <mat-optgroup [label]="g.titulo">
                @for (s of g.secciones; track s.clave) {
                  <mat-option [value]="s.clave">{{ s.etiqueta }}</mat-option>
                }
              </mat-optgroup>
            }
          </mat-select>
        </mat-form-field>
        <nav class="tc-config-menu" aria-label="Secciones de la configuración">
          @for (g of grupos(); track g.titulo) {
            <p class="tc-config-grupo" [id]="'grupo-' + $index">{{ g.titulo }}</p>
            <ul [attr.aria-labelledby]="'grupo-' + $index">
              @for (s of g.secciones; track s.clave) {
                <li>
                  <a
                    class="tc-config-enlace"
                    [class.tc-config-enlace-activo]="s.clave === activa()"
                    [routerLink]="[]"
                    [queryParams]="{ seccion: s.clave }"
                    [attr.aria-current]="s.clave === activa() ? 'page' : null"
                  >
                    <mat-icon aria-hidden="true">{{ s.icono }}</mat-icon>
                    <span>{{ s.etiqueta }}</span>
                    @if (pendientes().has(s.clave)) {
                      <span class="tc-config-marca" aria-hidden="true"></span>
                      <span class="sr-only">(con solicitudes pendientes)</span>
                    }
                  </a>
                </li>
              }
            </ul>
          }
        </nav>
        <div class="tc-config-panel">
          @if (seccionActiva(); as s) {
            <header class="tc-config-panel-cabecera">
              <h2 #tituloSeccion id="titulo-seccion" class="m-0 text-xl" tabindex="-1">
                {{ s.etiqueta }}
              </h2>
              <p class="tc-secundario m-0">{{ s.descripcion }}</p>
              @if (auditoria()) {
                <p class="tc-solo-consulta">
                  <mat-icon aria-hidden="true">visibility</mat-icon>
                  <span
                    >Solo consulta. Estos datos los cambia la administración con la aprobación del
                    consejo.</span
                  >
                </p>
              } @else if (soloLectura() && s.clave !== 'solicitudes') {
                <p class="tc-solo-consulta">
                  <mat-icon aria-hidden="true">visibility</mat-icon>
                  <span
                    >Solo consulta. Estos datos los cambia la administración; si propone un cambio,
                    te llega en Solicitudes para votarlo.</span
                  >
                </p>
              }
            </header>
          }
          @for (clave of visitadas(); track clave) {
            <div
              role="region"
              [attr.aria-labelledby]="clave === activa() ? 'titulo-seccion' : null"
              [hidden]="clave !== activa()"
            >
              @switch (clave) {
                @case ('solicitudes') {
                  <tc-historial estadoInicial="PENDIENTE" [version]="version()" />
                }
                @case ('general') {
                  <tc-seccion-general
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('coeficientes') {
                  <tc-seccion-coeficientes
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('administradores') {
                  <tc-seccion-administradores
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('reglamento') {
                  <tc-seccion-reglamento
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('porteria') {
                  <tc-seccion-porteria
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('parqueaderos') {
                  <tc-seccion-parqueaderos
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('zonas') {
                  <tc-seccion-zonas
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('convivencia') {
                  <tc-seccion-convivencia
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('comercio') {
                  <tc-seccion-comercio
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('domicilios') {
                  <tc-seccion-domicilios
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('recaudo') {
                  <tc-seccion-recaudo
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('cartera') {
                  <tc-seccion-cartera
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('egresos') {
                  <tc-seccion-egresos
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('contabilidad') {
                  <tc-seccion-contabilidad
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('auditoria') {
                  <tc-seccion-auditoria
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('retencion') {
                  <tc-seccion-retencion
                    [configuracion]="c"
                    [soloLectura]="soloLectura()"
                    (propuesta)="propuesta($event)"
                  />
                }
                @case ('historial') {
                  <tc-historial [version]="version()" />
                }
              }
            </div>
          }
        </div>
      </div>
    }
  `,
  styles: `
    .tc-config-etapa {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem 1rem;
      margin-bottom: 1rem;
      padding: 0.75rem 1rem;
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .tc-config {
      display: grid;
      grid-template-columns: 15rem minmax(0, 1fr);
      gap: 1.5rem;
      align-items: start;
    }
    .tc-config-selector {
      display: none;
    }
    .tc-config-menu {
      position: sticky;
      top: 1rem;
      max-height: calc(100dvh - 6rem);
      overflow-y: auto;
      padding: 0.5rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-surface-container-lowest);
    }
    .tc-config-menu ul {
      list-style: none;
      margin: 0 0 0.5rem;
      padding: 0;
    }
    .tc-config-grupo {
      margin: 0.5rem 0.75rem 0.25rem;
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-config-enlace {
      display: flex;
      align-items: center;
      gap: 0.75rem;
      min-height: 2.5rem;
      padding: 0.25rem 0.75rem;
      border-radius: 999px;
      color: var(--mat-sys-on-surface);
      font: var(--mat-sys-label-large);
      text-decoration: none;
    }
    .tc-config-enlace mat-icon {
      flex-shrink: 0;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-config-enlace:hover {
      background: var(--mat-sys-surface-container-high);
    }
    .tc-config-enlace:focus-visible {
      outline: 3px solid var(--mat-sys-primary);
      outline-offset: -3px;
    }
    .tc-config-enlace-activo {
      background: var(--tc-seleccion);
      color: var(--mat-sys-on-surface);
      font-weight: 600;
    }
    .tc-config-enlace-activo mat-icon {
      color: var(--mat-sys-primary);
    }
    .tc-config-marca {
      width: 0.5rem;
      height: 0.5rem;
      margin-inline-start: auto;
      border-radius: 50%;
      background: var(--mat-sys-tertiary);
    }
    .tc-config-panel {
      min-width: 0;
      padding: 1.25rem 1.5rem 1.5rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-m);
      background: var(--mat-sys-surface-container-lowest);
    }
    .tc-config-panel-cabecera {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      padding-bottom: 0.75rem;
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-config-panel-cabecera h2:focus {
      outline: none;
    }
    .tc-solo-consulta {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      margin: 0.25rem 0 0;
      font: var(--mat-sys-body-medium);
      color: var(--mat-sys-on-surface-variant);
      mat-icon {
        flex: none;
        width: 1.25rem;
        height: 1.25rem;
        font-size: 1.25rem;
      }
    }
    @media (max-width: 959px) {
      .tc-config {
        grid-template-columns: minmax(0, 1fr);
        gap: 0.75rem;
      }
      .tc-config-menu {
        display: none;
      }
      .tc-config-selector {
        display: block;
      }
      .tc-config-panel {
        padding: 1rem;
      }
    }
  `,
})
export class Configuracion {
  /** El consejo y el auditor entran en solo lectura (dato de la ruta). */
  readonly soloLectura = input(false);
  /** El auditor (dato de la ruta): consulta todo, incluidas las solicitudes, sin votar. */
  readonly auditoria = input(false);
  /** Sección abierta (`?seccion=` en la URL), para volver a ella o compartir el enlace. */
  readonly seccion = input<string>();
  /** `?pasos=ver` (enlace del inicio) abre los primeros pasos al cargar. */
  readonly pasos = input<string>();

  private readonly api = inject(ConfiguracionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly router = inject(Router);

  protected readonly configuracion = signal<ConfiguracionVigente | null>(null);
  protected readonly version = signal(0);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly listaPasos = signal<PrimerosPasos | null>(null);

  /** Quién entra: la administración edita, el consejo vota y el auditor solo consulta. */
  protected readonly vista = computed<VistaConfiguracion>(() =>
    this.auditoria() ? 'auditoria' : this.soloLectura() ? 'consejo' : 'administracion',
  );
  protected readonly grupos = computed(() => gruposPara(this.vista()));
  private readonly disponibles = computed(
    () => new Map(this.grupos().flatMap((g) => g.secciones.map((s) => [s.clave, s] as const))),
  );
  /** Sección visible: la de la URL si existe para quien entra; si no, la primera. */
  protected readonly activa = computed<ClaveSeccion>(() => {
    const pedida = this.seccion() as ClaveSeccion | undefined;
    if (pedida && this.disponibles().has(pedida)) return pedida;
    return this.grupos()[0].secciones[0].clave;
  });
  protected readonly seccionActiva = computed(() => this.disponibles().get(this.activa()));
  /**
   * Secciones ya abiertas: siguen montadas (ocultas) para no perder lo que se estaba editando al
   * pasar a otra, y las demás no se cargan hasta abrirlas.
   */
  protected readonly visitadas = linkedSignal<ClaveSeccion, ClaveSeccion[]>({
    source: this.activa,
    computation: (activa, previo) =>
      previo && previo.value.includes(activa) ? previo.value : [...(previo?.value ?? []), activa],
  });
  /** Secciones con cambios esperando al consejo: se marcan en el menú. */
  protected readonly pendientes = computed(
    () =>
      new Set(
        (this.configuracion()?.secciones ?? [])
          .filter((s) => s.parametros.some((p) => p.pendiente))
          .map((s) => CLAVE_DE_SECCION[s.seccion]),
      ),
  );

  private readonly tituloSeccion = viewChild<ElementRef<HTMLElement>>('tituloSeccion');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.recargar();
    });
  }

  protected readonly conteoPasos = conteoPasos;

  protected async verPasos(pasos: Paso[]): Promise<void> {
    const clave = await abrirPrimerosPasos(this.dialogo, pasos);
    if (clave) await this.irAPaso(clave);
  }

  protected irA(clave: ClaveSeccion): void {
    void this.router.navigate([], { queryParams: { seccion: clave } });
  }

  protected async recargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const configuracion = await this.api.configuracion();
      this.configuracion.set(configuracion);
      this.version.update((v) => v + 1);
      const enConfiguracion =
        configuracion.etapa === 'CONFIGURACION_INICIAL' && !this.soloLectura();
      // La lista es una ayuda: si no carga, la configuración sigue disponible.
      const pasos = enConfiguracion ? await this.api.primerosPasos().catch(() => null) : null;
      this.listaPasos.set(pasos);
      if (pasos && this.pasos() === 'ver') {
        await this.router.navigate([], {
          queryParams: { pasos: null },
          queryParamsHandling: 'merge',
          replaceUrl: true,
        });
        void this.verPasos(pasos.pasos);
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Lleva a la sección donde se completa el paso y pone el foco en su título. */
  protected async irAPaso(clave: string): Promise<void> {
    const secciones: Record<string, ClaveSeccion> = {
      UNIDADES: 'coeficientes',
      COEFICIENTES: 'coeficientes',
      RECAUDO: 'recaudo',
    };
    const destino = secciones[clave];
    if (!destino) return;
    await this.router.navigate([], { queryParams: { seccion: destino } });
    const titulo = this.tituloSeccion()?.nativeElement;
    titulo?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    titulo?.focus({ preventScroll: true });
  }

  protected async propuesta(solicitud: Solicitud | null): Promise<void> {
    const mensaje =
      solicitud === null
        ? 'Cambios aplicados.'
        : solicitud.estado === 'PENDIENTE'
          ? 'Solicitud enviada al consejo.'
          : 'Cambios aplicados.';
    this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
    await this.recargar();
  }

  protected async solicitarOperacion(): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Pasar a operación',
      etiqueta: 'Mensaje para el consejo',
      descripcion:
        'Se enviará la configuración completa. Mientras el consejo la revisa no se pueden hacer cambios; ' +
        'puedes cancelar la solicitud para corregir algo.',
      accion: 'Enviar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    try {
      await this.api.solicitarOperacion(motivo);
      this.avisos.open('Configuración enviada al consejo.', 'Cerrar', { duration: 5000 });
      await this.recargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
