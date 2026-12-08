import { Component, effect, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type {
  Configuracion as ConfiguracionVigente,
  PrimerosPasos,
  Solicitud,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { ListaPasos } from '../../shared/primeros-pasos/lista-pasos';
import { TEXTOS_CONJUNTO_ADMIN } from '../../shared/primeros-pasos/textos';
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

/**
 * Configuración del conjunto por pestañas. La administración la edita; el consejo la ve
 * en solo lectura y vota las solicitudes.
 */
@Component({
  selector: 'tc-configuracion',
  imports: [
    MatTabsModule,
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
    ListaPasos,
  ],
  template: `
    <h1 class="text-2xl">
      {{ soloLectura() ? 'Consejo de administración' : 'Configuración del conjunto' }}
    </h1>
    @if (cargando() && !configuracion()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (configuracion(); as c) {
      <div class="tc-aviso mb-4 max-w-3xl">
        @if (c.etapa === 'CONFIGURACION_INICIAL') {
          <p class="m-0">
            <strong>Configuración inicial.</strong> Los cambios se aplican de inmediato y quedan en
            el historial. Cuando todo esté listo, la configuración completa se envía al consejo; con
            la aprobación de todos los consejeros el conjunto pasa a operación.
          </p>
          @if (!soloLectura() && !c.solicitudOperacion) {
            <button
              mat-flat-button
              type="button"
              class="mt-2"
              [disabled]="ocupado()"
              (click)="solicitarOperacion()"
            >
              Enviar al consejo para pasar a operación
            </button>
          }
        } @else {
          <p class="m-0">
            <strong>En operación.</strong> Cada cambio se envía al consejo y se aplica solo con la
            aprobación de todos los consejeros; un rechazo lo rechaza y vence a los 7 días sin
            respuesta.
          </p>
        }
      </div>
      @if (!soloLectura() && c.etapa === 'CONFIGURACION_INICIAL' && pasos(); as p) {
        <section class="mb-6 max-w-3xl" aria-labelledby="primeros-pasos">
          <h2 id="primeros-pasos" class="text-lg">Primeros pasos</h2>
          <tc-lista-pasos
            [pasos]="p.pasos"
            [textos]="textosPasos"
            quienPuede="ADMINISTRADOR"
            (ir)="irAPaso($event)"
          />
        </section>
      }
      @if (c.solicitudOperacion; as s) {
        <h2 class="text-lg">Solicitud de paso a operación</h2>
        <tc-detalle-solicitud
          class="mb-4 block max-w-4xl"
          [solicitud]="s"
          (actualizada)="recargar()"
        />
      }
      <mat-tab-group id="secciones" mat-stretch-tabs="false" [(selectedIndex)]="pestana">
        @if (soloLectura()) {
          <mat-tab label="Solicitudes">
            <tc-historial estadoInicial="PENDIENTE" [version]="version()" />
          </mat-tab>
        }
        <mat-tab label="Datos generales">
          <tc-seccion-general
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Unidades y coeficientes">
          <tc-seccion-coeficientes
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Administradores">
          <tc-seccion-administradores
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Portería">
          <tc-seccion-porteria
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Parqueaderos">
          <tc-seccion-parqueaderos
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Recaudo">
          <tc-seccion-recaudo
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Cartera">
          <tc-seccion-cartera
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Zonas comunes">
          <tc-seccion-zonas
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Convivencia">
          <tc-seccion-convivencia
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Reglamento">
          <ng-template matTabContent>
            <tc-seccion-reglamento
              [configuracion]="c"
              [soloLectura]="soloLectura()"
              (propuesta)="propuesta($event)"
            />
          </ng-template>
        </mat-tab>
        <mat-tab label="Egresos">
          <tc-seccion-egresos
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Auditoría y control">
          <tc-seccion-auditoria
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Contabilidad">
          <tc-seccion-contabilidad
            [configuracion]="c"
            [soloLectura]="soloLectura()"
            (propuesta)="propuesta($event)"
          />
        </mat-tab>
        <mat-tab label="Comercio vecinal">
          <ng-template matTabContent>
            <tc-seccion-comercio
              [configuracion]="c"
              [soloLectura]="soloLectura()"
              (propuesta)="propuesta($event)"
            />
          </ng-template>
        </mat-tab>
        <mat-tab label="Domicilios">
          <ng-template matTabContent>
            <tc-seccion-domicilios
              [configuracion]="c"
              [soloLectura]="soloLectura()"
              (propuesta)="propuesta($event)"
            />
          </ng-template>
        </mat-tab>
        <mat-tab label="Retención de datos">
          <ng-template matTabContent>
            <tc-seccion-retencion
              [configuracion]="c"
              [soloLectura]="soloLectura()"
              (propuesta)="propuesta($event)"
            />
          </ng-template>
        </mat-tab>
        @if (!soloLectura()) {
          <mat-tab label="Historial">
            <tc-historial [version]="version()" />
          </mat-tab>
        }
      </mat-tab-group>
    }
  `,
})
export class Configuracion {
  /** El consejo entra en solo lectura (dato de la ruta). */
  readonly soloLectura = input(false);

  private readonly api = inject(ConfiguracionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly configuracion = signal<ConfiguracionVigente | null>(null);
  protected readonly version = signal(0);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly pasos = signal<PrimerosPasos | null>(null);
  protected readonly textosPasos = TEXTOS_CONJUNTO_ADMIN;
  /** Pestaña visible; los primeros pasos la cambian para llevar a la sección que falta. */
  protected readonly pestana = signal(0);

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.recargar();
    });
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
      this.pasos.set(enConfiguracion ? await this.api.primerosPasos().catch(() => null) : null);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  /** Lleva a la pestaña donde se completa el paso (el orden es el de las pestañas). */
  protected irAPaso(clave: string): void {
    const pestanas: Record<string, number> = { UNIDADES: 1, COEFICIENTES: 1, RECAUDO: 5 };
    if (pestanas[clave] === undefined) return;
    this.pestana.set(pestanas[clave]);
    document.getElementById('secciones')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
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
