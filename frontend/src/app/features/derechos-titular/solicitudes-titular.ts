import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { RouterLink } from '@angular/router';
import { type AmbitoAtencion, DerechosTitularApi } from '../../core/api/derechos-titular-api';
import type { DetalleSolicitudTitular, EstadoSolicitudTitular } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_SOLICITUD_TITULAR,
  NOMBRE_TIPO_SOLICITUD_TITULAR,
} from '../../shared/etiquetas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { clasePlazo, textoPlazo } from './plazo';

/**
 * Solicitudes de los titulares (Ley 1581 de 2012) que atiende la administración del conjunto o,
 * con ``ambito: 'plataforma'``, tuCasa. Marca las que están por vencer o ya vencieron.
 */
@Component({
  selector: 'tc-solicitudes-titular',
  imports: [DatePipe, RouterLink, MatFormFieldModule, MatProgressBarModule, MatSelectModule, TABLA_FILTRABLE],
  template: `
    <h1 class="text-2xl">Solicitudes de datos personales</h1>
    <p class="max-w-3xl">
      Consultas, rectificaciones, supresiones y revocaciones que radican los titulares
      {{ ambito() === 'plataforma' ? 'ante tuCasa' : 'ante el conjunto' }}. La ley fija el plazo de
      respuesta en días hábiles.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (enAlerta() > 0) {
      <p class="tc-alerta max-w-3xl" role="status">
        Solicitudes por vencer o vencidas: <strong>{{ enAlerta() }}</strong>. Respóndelas o
        prorrógalas antes del vencimiento.
      </p>
    }

    <section aria-labelledby="listado">
      <div class="flex flex-wrap items-center gap-3">
        <h2 id="listado" class="m-0 flex-1 text-lg">Solicitudes</h2>
        <mat-form-field subscriptSizing="dynamic" class="w-48">
          <mat-label>Estado</mat-label>
          <mat-select [value]="filtroEstado()" (selectionChange)="filtroEstado.set($event.value)">
            <mat-option [value]="null">Todos</mat-option>
            @for (e of listaEstados; track e) {
              <mat-option [value]="e">{{ estados[e] }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
      </div>
      <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar por radicado o titular" />
      <div
        class="tc-tabla-contenedor mt-2"
        role="region"
        aria-label="Solicitudes de los titulares"
        tabindex="0"
      >
        <table class="tc-tabla w-full">
          <thead>
            <tr>
              <th scope="col" tcColumna="radicado" [tabla]="tabla">Radicado</th>
              <th scope="col" tcColumna="titular" [tabla]="tabla">Titular</th>
              @if (ambito() === 'plataforma') {
                <th scope="col" tcColumna="conjunto" [tabla]="tabla">Conjunto</th>
              }
              <th scope="col" tcColumna="radicada" [tabla]="tabla">Radicada</th>
              <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
              <th scope="col" tcColumna="plazo" [tabla]="tabla">Plazo</th>
            </tr>
          </thead>
          <tbody>
            @for (d of tabla.filas(); track d.solicitud.id) {
              <tr>
                <td>
                  <a [routerLink]="[base(), d.solicitud.id]" class="font-mono">{{
                    d.solicitud.radicado
                  }}</a>
                  <br /><span class="text-sm">{{ tipos[d.solicitud.tipo] }}</span>
                </td>
                <td>
                  {{ d.solicitud.titularNombre }}<br /><span class="text-sm">{{
                    d.solicitud.titularEmail
                  }}</span>
                </td>
                @if (ambito() === 'plataforma') {
                  <td>{{ d.solicitud.conjuntoNombre ?? 'Toda la plataforma' }}</td>
                }
                <td>{{ d.solicitud.radicadaEn | date: 'dd/MM/yyyy' }}</td>
                <td>{{ estados[d.solicitud.estado] }}</td>
                <td>
                  @if (textoPlazo(d); as plazo) {
                    <span [class]="clasePlazo(d)">{{ plazo }}</span>
                    <br /><span class="text-sm">{{
                      d.solicitud.venceEl | date: 'dd/MM/yyyy'
                    }}</span>
                  }
                </td>
              </tr>
            } @empty {
              @if (listado().length === 0) {
                <tr>
                  <td [attr.colspan]="ambito() === 'plataforma' ? 6 : 5">Sin solicitudes.</td>
                </tr>
              }
            }
          </tbody>
        </table>
      </div>
    </section>
  `,
})
export class SolicitudesTitular {
  /** De la ruta: quién atiende las solicitudes. */
  readonly ambito = input<AmbitoAtencion>('conjunto');

  private readonly api = inject(DerechosTitularApi);
  private readonly sesion = inject(SesionService);

  protected readonly tipos = NOMBRE_TIPO_SOLICITUD_TITULAR;
  protected readonly estados = NOMBRE_ESTADO_SOLICITUD_TITULAR;
  protected readonly listaEstados = Object.keys(
    NOMBRE_ESTADO_SOLICITUD_TITULAR,
  ) as EstadoSolicitudTitular[];
  protected readonly textoPlazo = textoPlazo;
  protected readonly clasePlazo = clasePlazo;
  protected readonly base = computed(() =>
    this.ambito() === 'plataforma' ? '/plataforma/solicitudes-titular' : '/solicitudes-titular',
  );

  protected readonly filtroEstado = signal<EstadoSolicitudTitular | null>(null);
  protected readonly listado = signal<DetalleSolicitudTitular[]>([]);
  protected readonly tabla = new FiltroTabla<DetalleSolicitudTitular>(
    this.listado,
    [
      { clave: 'radicado', titulo: 'Radicado', valor: (d) => d.solicitud.radicado, filtro: 'texto' },
      { clave: 'titular', titulo: 'Titular', valor: (d) => d.solicitud.titularNombre, filtro: 'texto' },
      {
        clave: 'conjunto',
        titulo: 'Conjunto',
        valor: (d) => d.solicitud.conjuntoNombre ?? 'Toda la plataforma',
      },
      { clave: 'radicada', titulo: 'Radicada', valor: (d) => d.solicitud.radicadaEn, filtro: 'ninguno' },
      { clave: 'estado', titulo: 'Estado', valor: (d) => NOMBRE_ESTADO_SOLICITUD_TITULAR[d.solicitud.estado] },
      { clave: 'plazo', titulo: 'Plazo', valor: (d) => d.solicitud.venceEl, filtro: 'ninguno' },
    ],
    (d) => `${NOMBRE_TIPO_SOLICITUD_TITULAR[d.solicitud.tipo]} ${d.solicitud.titularEmail}`,
  );
  protected readonly enAlerta = computed(() => this.listado().filter((d) => d.porVencer).length);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      const ambito = this.ambito();
      const estado = this.filtroEstado();
      // Las del conjunto dependen del conjunto activo; las de la plataforma, no.
      if (ambito === 'plataforma' || this.sesion.conjuntoActivoId()) {
        untracked(() => void this.cargar(ambito, estado));
      }
    });
  }

  private async cargar(
    ambito: AmbitoAtencion,
    estado: EstadoSolicitudTitular | null,
  ): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.listado.set(await this.api.solicitudes(ambito, estado));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
