import { DatePipe } from '@angular/common';
import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { PlataformaDomiciliosApi } from '../../core/api/domicilios-api';
import type {
  AppConSecreto,
  AppDomicilios,
  AppDomiciliosEntrada,
  EventoDomicilios,
} from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import {
  NOMBRE_DIRECCION_EVENTO,
  NOMBRE_ESTADO_APP,
  NOMBRE_ESTADO_EVENTO,
} from '../domicilios/etiquetas-domicilios';
import { DialogoAppDomicilios } from './domicilios/dialogo-app-domicilios';
import { DialogoSecreto } from './domicilios/dialogo-secreto';

/**
 * SUPER_ADMIN: apps de domicilios que pueden integrarse con tuCasa, su secreto de firma y la
 * bitácora de eventos recibidos y enviados. Cada conjunto decide después cuáles acepta.
 */
@Component({
  selector: 'tc-domicilios-plataforma',
  imports: [
    DatePipe,
    MatButtonModule,
    MatFormFieldModule,
    MatProgressBarModule,
    MatSelectModule,
    Vacio,
    TABLA_FILTRABLE,
  ],
  template: `
    <h1 class="tc-titulo-pagina">Apps de domicilios</h1>
    <p class="tc-secundario mt-2 max-w-3xl">
      Una app registrada puede anunciar pedidos a la portería de los conjuntos que la aceptan, y
      recibe la entrada y la salida del domiciliario. Nunca recibe datos de las unidades ni de los
      residentes.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }

    <section aria-labelledby="titulo-apps" class="flex flex-col gap-3">
      <div class="flex max-w-4xl flex-wrap items-center gap-3">
        <h2 id="titulo-apps" class="m-0 flex-1 text-lg">Apps</h2>
        <button mat-flat-button type="button" [disabled]="ocupado()" (click)="registrar()">
          Registrar app
        </button>
      </div>
      @if (apps().length === 0) {
        <tc-vacio icono="delivery_dining">Aún no hay apps de domicilios registradas.</tc-vacio>
      } @else {
        <ul class="m-0 flex max-w-4xl list-none flex-col gap-2 p-0">
          @for (a of apps(); track a.id) {
            <li class="tc-tarjeta flex flex-wrap items-center gap-3">
              <div class="flex min-w-0 flex-1 flex-col">
                <span class="font-medium">{{ a.nombre }}</span>
                <span class="tc-secundario truncate text-sm">{{ a.urlEventos }}</span>
                <span class="tc-secundario text-sm">Secreto …{{ a.secretoPista }}</span>
              </div>
              <span class="tc-pastilla" [class.tc-ok]="a.estado === 'ACTIVO'">
                {{ estadoApp[a.estado] }}
              </span>
              <div class="flex flex-wrap gap-1">
                <button mat-button type="button" [disabled]="ocupado()" (click)="editar(a)">
                  Editar
                </button>
                @if (a.estado === 'ACTIVO') {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="suspender(a)">
                    Suspender
                  </button>
                } @else {
                  <button mat-button type="button" [disabled]="ocupado()" (click)="activar(a)">
                    Activar
                  </button>
                }
                <button mat-button type="button" [disabled]="ocupado()" (click)="rotar(a)">
                  Nuevo secreto
                </button>
              </div>
            </li>
          }
        </ul>
      }
    </section>

    <section aria-labelledby="titulo-eventos" class="mt-6 flex flex-col gap-3">
      <div class="flex max-w-4xl flex-wrap items-center gap-x-3">
        <h2 id="titulo-eventos" class="m-0 flex-1 text-lg">Eventos</h2>
        <mat-form-field class="min-w-56" subscriptSizing="dynamic">
          <mat-label>App</mat-label>
          <mat-select [value]="filtro()" (selectionChange)="filtrar($event.value)">
            <mat-option [value]="null">Todas</mat-option>
            @for (a of apps(); track a.id) {
              <mat-option [value]="a.id">{{ a.nombre }}</mat-option>
            }
          </mat-select>
        </mat-form-field>
      </div>
      @if (eventos().length === 0) {
        <tc-vacio icono="sync_alt">No hay eventos.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar evento por app, tipo o error" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Eventos de domicilios" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="fecha" [tabla]="tabla">Fecha</th>
                <th scope="col" tcColumna="app" [tabla]="tabla">App</th>
                <th scope="col" tcColumna="direccion" [tabla]="tabla">Dirección</th>
                <th scope="col" tcColumna="tipo" [tabla]="tabla">Tipo</th>
                <th scope="col" tcColumna="estado" [tabla]="tabla">Estado</th>
                <th scope="col" tcColumna="intentos" [tabla]="tabla">Intentos</th>
                <th scope="col" tcColumna="error" [tabla]="tabla">Error</th>
              </tr>
            </thead>
            <tbody>
              @for (e of tabla.filas(); track e.id) {
                <tr>
                  <td>{{ e.creadoEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                  <td>{{ e.appNombre }}</td>
                  <td>{{ direccion[e.direccion] }}</td>
                  <td class="font-mono text-sm">{{ e.tipo }}</td>
                  <td>
                    <span
                      class="tc-pastilla"
                      [class.tc-ok]="e.estado === 'PROCESADO' || e.estado === 'ENVIADO'"
                    >
                      {{ estadoEvento[e.estado] }}
                    </span>
                  </td>
                  <td>{{ e.intentos }}</td>
                  <td class="text-sm">{{ e.error ?? '—' }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
})
export class DomiciliosPlataforma implements OnInit {
  private readonly api = inject(PlataformaDomiciliosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly aviso = inject(MatSnackBar);

  protected readonly estadoApp = NOMBRE_ESTADO_APP;
  protected readonly estadoEvento = NOMBRE_ESTADO_EVENTO;
  protected readonly direccion = NOMBRE_DIRECCION_EVENTO;

  protected readonly apps = signal<AppDomicilios[]>([]);
  protected readonly eventos = signal<EventoDomicilios[]>([]);
  protected readonly tabla = new FiltroTabla<EventoDomicilios>(this.eventos, [
    { clave: 'fecha', titulo: 'Fecha', valor: (e) => e.creadoEn, filtro: 'ninguno' },
    { clave: 'app', titulo: 'App', valor: (e) => e.appNombre },
    { clave: 'direccion', titulo: 'Dirección', valor: (e) => NOMBRE_DIRECCION_EVENTO[e.direccion] },
    { clave: 'tipo', titulo: 'Tipo', valor: (e) => e.tipo },
    { clave: 'estado', titulo: 'Estado', valor: (e) => NOMBRE_ESTADO_EVENTO[e.estado] },
    { clave: 'intentos', titulo: 'Intentos', valor: (e) => e.intentos, filtro: 'ninguno' },
    { clave: 'error', titulo: 'Error', valor: (e) => e.error ?? '—', filtro: 'texto' },
  ]);
  protected readonly filtro = signal<string | null>(null);
  protected readonly cargando = signal(true);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  ngOnInit(): void {
    void this.cargar();
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [apps, eventos] = await Promise.all([this.api.apps(), this.api.eventos(this.filtro())]);
      this.apps.set(apps);
      this.eventos.set(eventos);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async filtrar(appId: string | null): Promise<void> {
    this.filtro.set(appId);
    try {
      this.eventos.set(await this.api.eventos(appId));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private pedirDatos(app: AppDomicilios | null): Promise<AppDomiciliosEntrada | undefined> {
    return firstValueFrom(
      this.dialogo
        .open<DialogoAppDomicilios, AppDomicilios | null, AppDomiciliosEntrada>(
          DialogoAppDomicilios,
          { data: app, width: '32rem' },
        )
        .afterClosed(),
    );
  }

  private mostrarSecreto(resultado: AppConSecreto): void {
    this.dialogo.open(DialogoSecreto, { data: resultado, width: '32rem', disableClose: true });
  }

  private async hacer<T>(accion: () => Promise<T>, mensaje: string): Promise<T | null> {
    this.ocupado.set(true);
    try {
      const resultado = await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 5000 });
      return resultado;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return null;
    } finally {
      this.ocupado.set(false);
      void this.cargar();
    }
  }

  protected async registrar(): Promise<void> {
    const datos = await this.pedirDatos(null);
    if (!datos) return;
    const resultado = await this.hacer(() => this.api.crear(datos), 'App registrada.');
    if (resultado) this.mostrarSecreto(resultado);
  }

  protected async editar(app: AppDomicilios): Promise<void> {
    const datos = await this.pedirDatos(app);
    if (datos) await this.hacer(() => this.api.actualizar(app.id, datos), 'App actualizada.');
  }

  protected async suspender(app: AppDomicilios): Promise<void> {
    await this.hacer(() => this.api.suspender(app.id), `${app.nombre} quedó suspendida.`);
  }

  protected async activar(app: AppDomicilios): Promise<void> {
    await this.hacer(() => this.api.activar(app.id), `${app.nombre} quedó activa.`);
  }

  protected async rotar(app: AppDomicilios): Promise<void> {
    const resultado = await this.hacer(
      () => this.api.rotarSecreto(app.id),
      'Secreto nuevo generado. El anterior dejó de servir.',
    );
    if (resultado) this.mostrarSecreto(resultado);
  }
}
