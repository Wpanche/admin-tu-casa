import { DatePipe } from '@angular/common';
import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  effect,
  ElementRef,
  inject,
  Injector,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { DomiciliosApi } from '../../core/api/domicilios-api';
import { PorteriaApi } from '../../core/api/porteria-api';
import type {
  Acceso,
  DomicilioEsperado,
  FichaUnidad as Ficha,
  ResultadoBusqueda,
  Trasteo,
  VisitaPorteria,
} from '../../core/api/tipos';
import { ErrorApi } from '../../core/api/tipos';
import { TrasteosApi } from '../../core/api/trasteos-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ESTADO_TRASTEO,
  NOMBRE_TIPO_ACCESO,
  NOMBRE_TIPO_TRASTEO,
} from '../../shared/etiquetas';
import { descripcionDomicilio } from '../domicilios/etiquetas-domicilios';
import { AccionesPorteria } from './acciones-porteria';
import { AvisoPrivacidad } from './aviso-privacidad';
import { DialogoEscaner } from './dialogo-escaner';
import { DialogoIngresoDomicilio } from './dialogo-ingreso-domicilio';
import { FichaUnidad } from './ficha-unidad';
import { MatTooltipModule } from '@angular/material/tooltip';

type Modo = 'UNIDAD' | 'CODIGO' | 'DOCUMENTO';

/** Un lector físico de QR "teclea" el UUID de la autorización y luego Enter. */
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ESPERA_BUSQUEDA_MS = 250;
const REFRESCO_MS = 30_000;

/** Pantalla de portería (pensada para tableta): búsqueda, validación de visitas y accesos abiertos. */
@Component({
  selector: 'tc-porteria',
  imports: [
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    AvisoPrivacidad,
    FichaUnidad,
    MatTooltipModule,
  ],
  providers: [AccionesPorteria],
  styles: `
    /* Texto de 1,5 rem en el campo de búsqueda: la fila entera sube a 64 px. */
    .tc-fila-busqueda {
      --mat-form-field-container-height: 64px;
    }
  `,
  template: `
    <div class="flex flex-wrap items-center gap-2">
      <h1 class="m-0 flex-1 text-2xl">Portería</h1>
      <a mat-button routerLink="/parqueaderos/mapa"
        ><mat-icon>local_parking</mat-icon> Parqueaderos</a
      >
      <a mat-button routerLink="/correspondencia"
        ><mat-icon>inventory_2</mat-icon> Correspondencia</a
      >
      <a mat-button routerLink="/porteria/minuta"><mat-icon>menu_book</mat-icon> Minuta</a>
    </div>
    <tc-aviso-privacidad class="my-3 block" />

    <section aria-label="Buscar" class="flex flex-col gap-2">
      <mat-button-toggle-group
        class="max-w-full self-start overflow-x-auto"
        [value]="modo()"
        (change)="cambiarModo($event.value)"
        aria-label="Buscar por"
      >
        <mat-button-toggle value="UNIDAD">Unidad o placa</mat-button-toggle>
        <mat-button-toggle value="CODIGO">Código</mat-button-toggle>
        <mat-button-toggle value="DOCUMENTO">Documento</mat-button-toggle>
      </mat-button-toggle-group>
      <!-- Campo más alto (texto grande para leer de lejos); el botón toma la misma altura. -->
      <div class="tc-fila-busqueda flex flex-wrap gap-2">
        <mat-form-field class="min-w-64 flex-1" subscriptSizing="dynamic">
          <mat-label>{{ etiquetas[modo()] }}</mat-label>
          <input
            #entrada
            matInput
            class="!text-2xl"
            autocomplete="off"
            autocapitalize="characters"
            [ngModel]="texto()"
            (ngModelChange)="escribir($event)"
            (keydown.enter)="confirmar()"
          />
          <mat-hint>El lector de QR también escribe aquí.</mat-hint>
        </mat-form-field>
        <button mat-flat-button type="button" (click)="escanear()">
          <mat-icon>qr_code_scanner</mat-icon> Escanear QR
        </button>
      </div>
    </section>
    @if (buscando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" class="mt-2" />
    }
    <p class="sr-only" role="status">{{ resumenBusqueda() }}</p>
    @if (error()) {
      <p class="tc-error text-lg" role="alert">{{ error() }}</p>
    }

    @if (resultados().length > 0) {
      <ul class="mt-3 flex list-none flex-wrap gap-2 p-0" aria-label="Unidades encontradas">
        @for (r of resultados(); track r.unidad.id) {
          <li>
            <button
              mat-stroked-button
              type="button"
              class="!h-14 !text-lg"
              (click)="abrirFicha(r.unidad.id)"
            >
              {{ r.unidad.torreBloque }} {{ r.unidad.numero }}
              @if (r.placas.length > 0) {
                <span class="font-mono text-sm">· {{ r.placas.join(', ') }}</span>
              }
            </button>
          </li>
        }
      </ul>
    }

    @if (visitasDocumento().length > 0) {
      <ul class="mt-3 list-none p-0" aria-label="Visitas con ese documento">
        @for (v of visitasDocumento(); track v.id) {
          <li class="flex items-center gap-2 py-1">
            <span class="flex-1">{{ v.nombreVisitante }} → {{ v.unidadEtiqueta }}</span>
            <button mat-flat-button type="button" (click)="validar(v)">Validar</button>
          </li>
        }
      </ul>
    }

    @if (ficha(); as f) {
      <section
        #seccionFicha
        tabindex="-1"
        class="relative mt-4 rounded-lg border border-solid p-4 outline-none"
        [attr.aria-label]="'Ficha de ' + f.unidad.torreBloque + ' ' + f.unidad.numero"
      >
        <button
          mat-icon-button
          type="button"
          class="!absolute right-2 top-2"
          aria-label="Cerrar ficha" matTooltip="Cerrar ficha"
          (click)="cerrarFicha()"
        >
          <mat-icon>close</mat-icon>
        </button>
        <tc-ficha-unidad [ficha]="f" (cambio)="recargarFicha()" />
      </section>
    }

    @if (domicilios().length > 0) {
      <section class="mt-6" aria-labelledby="domicilios-esperados">
        <h2 id="domicilios-esperados" class="tc-titulo-seccion">
          Domicilios esperados <span class="tc-secundario">({{ domicilios().length }})</span>
        </h2>
        <ul class="m-0 list-none p-0">
          @for (d of domicilios(); track d.id) {
            <li class="flex flex-wrap items-center gap-2 border-0 border-b border-solid py-2">
              <span class="min-w-48 flex-1">
                <strong>{{ descripcionDomicilio(d) }}</strong> → {{ d.unidadEtiqueta }}
                @if (d.domiciliarioNombre) {
                  <span class="ml-1">· {{ d.domiciliarioNombre }}</span>
                }
                @if (d.placa) {
                  <span class="ml-1 font-mono">· {{ d.placa }}</span>
                }
                <span class="tc-secundario ml-1">
                  @if (d.llegadaEstimada) {
                    llega el {{ d.llegadaEstimada | date: 'd MMM, HH:mm' }} · vigente hasta las
                    {{ d.venceEn | date: 'HH:mm' }}
                  } @else {
                    franja del {{ d.desde | date: 'd MMM, HH:mm' }} al
                    {{ d.venceEn | date: 'd MMM, HH:mm' }}
                  }
                </span>
              </span>
              <button
                mat-flat-button
                type="button"
                [attr.aria-label]="'Registrar ingreso de ' + descripcionDomicilio(d) + ' para ' + d.unidadEtiqueta"
                (click)="ingresoDomicilio(d)"
              >
                Ingreso
              </button>
            </li>
          }
        </ul>
      </section>
    }

    <div class="mt-6 grid gap-6 lg:grid-cols-2">
      <section aria-labelledby="dentro">
        <h2 id="dentro" class="tc-titulo-seccion">
          Dentro del conjunto <span class="tc-secundario">({{ abiertos().length }})</span>
        </h2>
        @if (errorListas()) {
          <p class="tc-error" role="alert">{{ errorListas() }}</p>
        }
        <ul class="m-0 list-none p-0">
          @for (a of abiertos(); track a.id) {
            <li class="flex flex-wrap items-center gap-2 border-0 border-b border-solid py-2">
              <span class="min-w-48 flex-1">
                <strong>{{ a.nombrePersona ?? 'Sin nombre' }}</strong> · {{ tiposAcceso[a.tipo] }} →
                {{ a.unidadEtiqueta }}
                @if (a.placa) {
                  <span class="ml-1 font-mono">· {{ a.placa }}</span>
                }
                <span class="tc-secundario ml-1">desde {{ a.horaEntrada | date: 'HH:mm' }}</span>
              </span>
              @if (a.tipo === 'VISITANTE' && a.placa) {
                <button
                  mat-stroked-button
                  type="button"
                  [attr.aria-label]="'Asignar parqueadero a ' + (a.nombrePersona ?? a.placa)"
                  (click)="acciones.asignarParqueadero(a)"
                >
                  Parqueadero
                </button>
              }
              <button
                mat-stroked-button
                type="button"
                [disabled]="saliendo().has(a.id)"
                [attr.aria-label]="
                  'Registrar salida de ' + (a.nombrePersona ?? a.placa ?? a.unidadEtiqueta)
                "
                (click)="salida(a)"
              >
                Salida
              </button>
            </li>
          } @empty {
            <li>No hay ingresos abiertos.</li>
          }
        </ul>
      </section>
      <section aria-labelledby="trasteos-hoy">
        <h2 id="trasteos-hoy" class="tc-titulo-seccion">
          Trasteos de hoy <span class="tc-secundario">({{ trasteos().length }})</span>
        </h2>
        <ul class="m-0 list-none p-0">
          @for (t of trasteos(); track t.id) {
            <li class="py-1">
              <a [routerLink]="['/trasteos']" class="underline">{{ t.unidadEtiqueta }}</a>
              · {{ tiposTrasteo[t.tipo] }} {{ t.horaInicio.slice(0, 5) }}–{{
                t.horaFin.slice(0, 5)
              }}
              · <span class="font-mono">{{ t.placaVehiculo }}</span> ·
              {{ estadosTrasteo[t.estado] }}
            </li>
          } @empty {
            <li>No hay trasteos programados.</li>
          }
        </ul>
      </section>
    </div>
  `,
})
export class Porteria {
  private readonly api = inject(PorteriaApi);
  private readonly domiciliosApi = inject(DomiciliosApi);
  private readonly trasteosApi = inject(TrasteosApi);
  private readonly dialogo = inject(MatDialog);
  private readonly sesion = inject(SesionService);
  protected readonly acciones = inject(AccionesPorteria);
  private readonly router = inject(Router);
  private readonly entrada = viewChild.required<ElementRef<HTMLInputElement>>('entrada');

  protected readonly etiquetas: Record<Modo, string> = {
    UNIDAD: 'Torre y apartamento, o placa',
    CODIGO: 'Código corto de la visita',
    DOCUMENTO: 'Documento del visitante',
  };
  protected readonly tiposAcceso = NOMBRE_TIPO_ACCESO;
  protected readonly tiposTrasteo = NOMBRE_TIPO_TRASTEO;
  protected readonly estadosTrasteo = NOMBRE_ESTADO_TRASTEO;
  protected readonly descripcionDomicilio = descripcionDomicilio;
  /** Domicilios anunciados por las apps o por los residentes, aún sin entrar. */
  protected readonly domicilios = signal<DomicilioEsperado[]>([]);
  protected readonly modo = signal<Modo>('UNIDAD');
  protected readonly texto = signal('');
  protected readonly resultados = signal<ResultadoBusqueda[]>([]);
  protected readonly visitasDocumento = signal<VisitaPorteria[]>([]);
  protected readonly ficha = signal<Ficha | null>(null);
  protected readonly abiertos = signal<Acceso[]>([]);
  protected readonly trasteos = signal<Trasteo[]>([]);
  protected readonly buscando = signal(false);
  /** Accesos con la salida en curso: solo se bloquea el botón de esa fila. */
  protected readonly saliendo = signal<ReadonlySet<string>>(new Set());
  protected readonly error = signal('');
  protected readonly errorListas = signal('');
  private readonly seccionFicha = viewChild<ElementRef<HTMLElement>>('seccionFicha');
  private readonly injector = inject(Injector);
  /** Resumen para el lector de pantalla; la región se mantiene montada para que se anuncie. */
  protected readonly resumenBusqueda = computed(() => {
    if (this.buscando()) return 'Buscando…';
    const unidades = this.resultados().length;
    if (unidades > 0) {
      return unidades === 1 ? '1 unidad encontrada.' : `${unidades} unidades encontradas.`;
    }
    const visitas = this.visitasDocumento().length;
    if (visitas > 0) {
      return visitas === 1
        ? '1 visita con ese documento.'
        : `${visitas} visitas con ese documento.`;
    }
    return '';
  });
  private espera: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    // El guarda (o el lector de QR) escribe de inmediato, sin tocar antes el campo de búsqueda.
    afterNextRender(() => this.enfocar());
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.refrescar());
    });
    const refresco = setInterval(() => void this.refrescar(), REFRESCO_MS);
    inject(DestroyRef).onDestroy(() => {
      clearInterval(refresco);
      if (this.espera !== null) clearTimeout(this.espera);
    });
  }

  private enfocar(): void {
    queueMicrotask(() => this.entrada().nativeElement.focus());
  }

  protected cambiarModo(modo: Modo): void {
    this.modo.set(modo);
    this.limpiar();
    this.enfocar();
  }

  private limpiar(): void {
    this.texto.set('');
    this.resultados.set([]);
    this.visitasDocumento.set([]);
    this.error.set('');
  }

  /** Búsqueda instantánea de unidad o placa mientras se escribe. */
  protected escribir(valor: string): void {
    this.texto.set(valor);
    if (this.espera !== null) clearTimeout(this.espera);
    const limpio = valor.trim();
    if (this.modo() !== 'UNIDAD' || UUID.test(limpio) || limpio.length === 0) {
      if (limpio.length === 0) this.resultados.set([]);
      return;
    }
    this.espera = setTimeout(() => void this.buscarUnidad(limpio), ESPERA_BUSQUEDA_MS);
  }

  protected async confirmar(): Promise<void> {
    const valor = this.texto().trim();
    if (!valor) return;
    if (this.espera !== null) clearTimeout(this.espera);
    if (UUID.test(valor) || this.modo() === 'CODIGO') await this.porCodigo(valor);
    else if (this.modo() === 'DOCUMENTO') await this.porDocumento(valor);
    else await this.buscarUnidad(valor, true);
  }

  protected async escanear(): Promise<void> {
    const valor = await firstValueFrom(
      this.dialogo
        .open<DialogoEscaner, unknown, string>(DialogoEscaner, { width: '100%', maxWidth: '520px' })
        .afterClosed(),
    );
    if (valor) await this.porCodigo(valor);
    this.enfocar();
  }

  private async buscarUnidad(q: string, abrirUnica = false): Promise<void> {
    await this.ejecutarBusqueda(async () => {
      const resultados = await this.api.buscar(q);
      if (this.texto().trim() !== q) return;
      this.resultados.set(resultados);
      if (resultados.length === 0) this.error.set('No se encontró ninguna unidad ni placa.');
      if (abrirUnica && resultados.length === 1) await this.abrirFicha(resultados[0].unidad.id);
    });
  }

  private async porCodigo(valor: string): Promise<void> {
    await this.ejecutarBusqueda(async () => {
      try {
        const { visita, metodo } = await this.api.porCodigo(valor);
        this.texto.set('');
        if (await this.acciones.abrirVisita(visita, metodo)) await this.refrescar();
      } catch (error) {
        if (error instanceof ErrorApi && error.estado === 404) {
          this.error.set(
            'Código no válido. Verifica con el visitante o busca por documento o unidad.',
          );
        } else throw error;
      }
    });
    this.enfocar();
  }

  private async porDocumento(documento: string): Promise<void> {
    // Sin resultados viejos a la vista: si la búsqueda falla (p. ej. por el límite de búsquedas
    // sin resultado), solo queda el mensaje.
    this.visitasDocumento.set([]);
    await this.ejecutarBusqueda(async () => {
      const visitas = await this.api.visitasPorDocumento(
        documento.replace(/[.\-\s]/g, '').toUpperCase(),
      );
      this.visitasDocumento.set(visitas);
      if (visitas.length === 0) this.error.set('No hay visitas vigentes con ese documento.');
    });
  }

  protected async validar(visita: VisitaPorteria): Promise<void> {
    if (await this.acciones.abrirVisita(visita, 'DOCUMENTO')) {
      this.limpiar();
      await this.refrescar();
    }
  }

  protected async abrirFicha(unidadId: string): Promise<void> {
    await this.ejecutarBusqueda(async () => {
      this.ficha.set(await this.api.ficha(unidadId));
      afterNextRender(() => this.seccionFicha()?.nativeElement.focus(), {
        injector: this.injector,
      });
    });
  }

  protected cerrarFicha(): void {
    this.ficha.set(null);
    this.enfocar();
  }

  protected async recargarFicha(): Promise<void> {
    const actual = this.ficha();
    if (actual) await this.abrirFicha(actual.unidad.id);
    await this.refrescar();
  }

  protected async salida(acceso: Acceso): Promise<void> {
    this.saliendo.update((s) => new Set(s).add(acceso.id));
    try {
      await this.api.registrarSalida(acceso.id);
      this.acciones.aviso('Salida registrada.');
      await this.refrescar();
    } catch (error) {
      if (error instanceof ErrorApi && error.codigo === 'PARQUEADERO_OCUPADO') {
        // El vehículo sigue en el parqueadero: la salida se registra (y se cobra) desde el mapa.
        this.acciones.aviso(error.message);
        await this.router.navigate(['/parqueaderos/mapa']);
      } else {
        this.acciones.error(error);
      }
    } finally {
      this.saliendo.update((s) => {
        const resto = new Set(s);
        resto.delete(acceso.id);
        return resto;
      });
    }
  }

  /** Un toque en «Ingreso», la casilla de la cédula y «Registrar ingreso»: 3 clics. */
  protected async ingresoDomicilio(domicilio: DomicilioEsperado): Promise<void> {
    const registrado = await firstValueFrom(
      this.dialogo
        .open<DialogoIngresoDomicilio, DomicilioEsperado, DomicilioEsperado>(
          DialogoIngresoDomicilio,
          { data: domicilio, width: '100%', maxWidth: '480px' },
        )
        .afterClosed(),
    );
    if (registrado) {
      this.acciones.aviso('Ingreso registrado.');
      await this.refrescar();
    }
    this.enfocar();
  }

  private async refrescar(): Promise<void> {
    try {
      const [abiertos, trasteos, domicilios] = await Promise.all([
        this.api.accesos({ abiertos: true }),
        this.trasteosApi.delDia(),
        this.domiciliosApi.esperados(),
      ]);
      this.abiertos.set(abiertos);
      this.trasteos.set(trasteos);
      this.domicilios.set(domicilios.filter((d) => d.estado === 'ESPERADO'));
      this.errorListas.set('');
    } catch (error) {
      this.errorListas.set(mensajeDeError(error));
    }
  }

  private async ejecutarBusqueda(accion: () => Promise<void>): Promise<void> {
    this.buscando.set(true);
    this.error.set('');
    try {
      await accion();
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.buscando.set(false);
    }
  }
}
