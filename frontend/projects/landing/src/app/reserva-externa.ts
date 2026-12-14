import { DatePipe } from '@angular/common';
import { MarcaConjunto } from './marca-conjunto';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  input,
  OnInit,
  signal,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import {
  AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  ValidationErrors,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { MarcaVersion } from '../../../../src/app/core/version/marca-version';
import { aFechaLocal } from '../../../../src/app/shared/fechas';
import { pesos } from '../../../../src/app/shared/formato';
import { VALIDACION } from '../../../../src/app/shared/validacion';
import { CONFIGURACION_LANDING } from './configuracion';
import { colorDelNavegador, HOST_TEMA_CONJUNTO } from './tema-conjunto';
import { mensajeDeError, noExiste, PublicoApi } from './publico-api';
import type {
  FranjaOcupadaExterna,
  OfertaExterna,
  RecursoExterno,
  TipoDocumentoExterno,
  VitrinaPublica,
} from './tipos';

const DOCUMENTOS: readonly { valor: TipoDocumentoExterno; texto: string }[] = [
  { valor: 'CC', texto: 'Cédula de ciudadanía' },
  { valor: 'CE', texto: 'Cédula de extranjería' },
  { valor: 'PASAPORTE', texto: 'Pasaporte' },
  { valor: 'PPT', texto: 'Permiso por protección temporal' },
  { valor: 'NIT', texto: 'NIT (empresa)' },
];

/** Máxima anticipación con que se reserva una celda (el servidor valida lo mismo). */
const MAX_ANTICIPACION_CELDA = 90;

/** Placa colombiana o similar: de 3 a 8 letras o números, con o sin espacio o guion. */
const PATRON_PLACA = /^[A-Za-z0-9 -]{3,10}$/;

function sumarDias(fecha: string, dias: number): string {
  const [anio, mes, dia] = fecha.split('-').map(Number);
  return aFechaLocal(new Date(anio, mes - 1, dia + dias));
}

/** La hora de fin va después de la de inicio. */
function horasEnOrden(grupo: AbstractControl): ValidationErrors | null {
  const inicio = grupo.get('horaInicio')?.value as string;
  const fin = grupo.get('horaFin')?.value as string;
  return inicio && fin && fin <= inicio ? { horasInvalidas: true } : null;
}

/**
 * Reserva de zonas comunes y celdas de visitantes para quien no vive en el conjunto
 * («/c/<dirección>/reservas»). La administración revisa la solicitud; si la aprueba, la persona
 * paga con el enlace que le llega por correo (Wompi o llave Bre-B).
 */
@Component({
  selector: 'tc-reserva-externa',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: HOST_TEMA_CONJUNTO,
  imports: [
    MarcaConjunto,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MarcaVersion,
    RouterLink,
    VALIDACION,
  ],
  template: `
    <a class="tc-saltar" href="#contenido-reserva">Saltar al contenido</a>
    <header class="tc-re-barra">
      <div class="tc-re-ancho flex items-center justify-between gap-3">
        <a class="tc-re-marca min-w-0" [routerLink]="['/c', direccion()]">
          <tc-marca-conjunto [vitrina]="vitrina()" [direccion]="direccion()" />
        </a>
        <a mat-button class="shrink-0" [routerLink]="['/c', direccion()]" aria-label="Volver al conjunto">
          <mat-icon aria-hidden="true">arrow_back</mat-icon>
          Volver
        </a>
      </div>
    </header>

    <main id="contenido-reserva" tabindex="-1" class="tc-re-ancho outline-none">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
      } @else if (inexistente()) {
        <h1 class="tc-re-titulo">Esta página no está disponible</h1>
        <p>El conjunto no tiene una página pública con esta dirección o la retiró.</p>
        <a mat-flat-button routerLink="/">Conoce tuCasa</a>
      } @else if (creada(); as enlace) {
        <div class="tc-tarjeta tc-re-exito">
          <span class="tc-icono-grupo tc-grupo-hogar" aria-hidden="true">
            <mat-icon>check_circle</mat-icon>
          </span>
          <h1 class="tc-re-titulo">Recibimos tu solicitud</h1>
          <p class="tc-re-texto" role="status">
            La administración de {{ vitrina()?.nombre }} la revisará y te escribirá al correo que
            registraste. Si la aprueba, desde ese mismo enlace pagas para confirmarla.
          </p>
          <div class="flex flex-wrap gap-2">
            <a mat-flat-button [href]="enlace">Ver mi reserva</a>
            <a mat-stroked-button [routerLink]="['/c', direccion()]"
              >Volver a la página del conjunto</a
            >
          </div>
        </div>
      } @else if (sinOferta()) {
        <h1 class="tc-re-titulo">Reservas para visitantes</h1>
        <p class="tc-re-texto">
          {{ vitrina()?.nombre }} no ofrece por ahora sus espacios a personas que no viven en el
          conjunto.
        </p>
        <a mat-stroked-button [routerLink]="['/c', direccion()]">Volver a la página del conjunto</a>
      } @else if (oferta(); as o) {
        <h1 class="tc-re-titulo">
          Reserva en {{ o.zonas.length ? 'zonas comunes' : ''
          }}{{ o.zonas.length && o.celdas.length ? ' y ' : ''
          }}{{ o.celdas.length ? 'parqueaderos' : '' }}
        </h1>
        <p class="tc-re-texto">
          Elige el espacio y la fecha. La administración revisa cada solicitud; si la aprueba, te
          enviamos el enlace para pagar
          {{ o.wompi ? 'con Wompi' : '' }}{{ o.wompi && o.breb ? ' o ' : ''
          }}{{ o.breb ? 'con transferencia a la llave Bre-B' : '' }}.
        </p>
        <form
          [formGroup]="formulario"
          (ngSubmit)="enviar()"
          class="tc-re-formulario"
          aria-label="Solicitud de reserva"
        >
          <fieldset class="tc-re-grupo">
            <legend>Qué quieres reservar</legend>
            <mat-form-field>
              <mat-label>Espacio</mat-label>
              <mat-select formControlName="recurso">
                @for (z of o.zonas; track z.id) {
                  <mat-option [value]="'ZONA:' + z.id">
                    {{ z.nombre }} · {{ z.valor ? pesos(z.valor) : 'sin costo' }}
                  </mat-option>
                }
                @for (c of o.celdas; track c.id) {
                  <mat-option [value]="'PARQUEADERO:' + c.id">
                    Parqueadero {{ c.codigo }} ({{ c.zona }}) ·
                    {{ o.valorDiaCelda ? pesos(o.valorDiaCelda) + ' por día' : 'sin costo' }}
                  </mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            @if (zona(); as z) {
              <p class="tc-re-nota">
                Abre de {{ z.horarioApertura.slice(0, 5) }} a {{ z.horarioCierre.slice(0, 5) }},
                hasta {{ z.maxHoras }} {{ z.maxHoras === 1 ? 'hora' : 'horas' }} por reserva y
                {{ z.capacidad }} personas.
                @if (z.descripcion) {
                  {{ z.descripcion }}
                }
              </p>
            }
            <div class="tc-re-fila">
              <mat-form-field>
                <mat-label>{{ esCelda() ? 'Desde el día' : 'Fecha' }}</mat-label>
                <input
                  matInput
                  type="date"
                  formControlName="fecha"
                  [min]="fechaMinima()"
                  [max]="fechaMaxima()"
                />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              @if (esCelda()) {
                <mat-form-field>
                  <mat-label>Días</mat-label>
                  <input
                    matInput
                    type="number"
                    formControlName="dias"
                    min="1"
                    [max]="o.maxDiasCelda"
                  />
                  <mat-hint>De 1 a {{ o.maxDiasCelda }} días seguidos</mat-hint>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field>
                  <mat-label>Placa del vehículo</mat-label>
                  <input
                    matInput
                    formControlName="placa"
                    maxlength="10"
                    autocapitalize="characters"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              } @else {
                <mat-form-field>
                  <mat-label>Desde</mat-label>
                  <input
                    matInput
                    type="time"
                    formControlName="horaInicio"
                    [min]="zona()?.horarioApertura ?? ''"
                    [max]="zona()?.horarioCierre ?? ''"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field>
                  <mat-label>Hasta</mat-label>
                  <input
                    matInput
                    type="time"
                    formControlName="horaFin"
                    [min]="zona()?.horarioApertura ?? ''"
                    [max]="zona()?.horarioCierre ?? ''"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
                <mat-form-field>
                  <mat-label>Personas</mat-label>
                  <input
                    matInput
                    type="number"
                    formControlName="asistentes"
                    min="1"
                    [max]="zona()?.capacidad ?? 1"
                  />
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
            </div>
            @if (formulario.hasError('horasInvalidas')) {
              <p class="tc-error m-0" role="alert">La hora final va después de la inicial.</p>
            }
            @if (ocupadas(); as franjas) {
              <div class="tc-re-ocupacion" aria-live="polite">
                @if (franjas.length) {
                  <p class="m-0 font-medium">Ya reservado en esas fechas:</p>
                  <ul>
                    @for (f of franjas; track f.desde) {
                      <li>
                        {{ f.desde | date: 'EEEE d MMM, HH:mm' }} a
                        {{ f.hasta | date: (mismoDia(f) ? 'HH:mm' : 'EEEE d MMM, HH:mm') }}
                      </li>
                    }
                  </ul>
                } @else {
                  <p class="m-0">Libre en esas fechas.</p>
                }
              </div>
            }
            @if (valor() !== null) {
              <p class="tc-re-valor">
                Valor: <strong>{{ valor() ? pesos(valor()!) : 'sin costo' }}</strong>
              </p>
            }
          </fieldset>

          <fieldset class="tc-re-grupo">
            <legend>Tus datos</legend>
            <mat-form-field>
              <mat-label>Nombre completo o razón social</mat-label>
              <input matInput formControlName="nombre" maxlength="120" autocomplete="name" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div class="tc-re-fila">
              <mat-form-field>
                <mat-label>Tipo de documento</mat-label>
                <mat-select formControlName="tipoDocumento">
                  @for (d of documentos; track d.valor) {
                    <mat-option [value]="d.valor">{{ d.texto }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Número de documento</mat-label>
                <input matInput formControlName="documento" maxlength="20" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <div class="tc-re-fila">
              <mat-form-field>
                <mat-label>Correo</mat-label>
                <input
                  matInput
                  type="email"
                  formControlName="correo"
                  maxlength="254"
                  autocomplete="email"
                />
                <mat-hint>Aquí te llega el enlace de tu reserva</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Teléfono</mat-label>
                <input
                  matInput
                  type="tel"
                  formControlName="telefono"
                  maxlength="20"
                  autocomplete="tel"
                />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-form-field>
              <mat-label>Para qué es la reserva (opcional)</mat-label>
              <textarea
                matInput
                formControlName="observaciones"
                rows="3"
                maxlength="1000"
              ></textarea>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </fieldset>

          <mat-checkbox formControlName="aceptaReglamento">
            Acepto el reglamento de uso de {{ vitrina()?.nombre }} y respondo por los daños que se
            causen durante la reserva.
          </mat-checkbox>
          <mat-checkbox formControlName="autorizaDatos">
            Autorizo a {{ vitrina()?.nombre }} a tratar estos datos para gestionar la reserva, el
            pago, la factura y el ingreso por portería.
          </mat-checkbox>
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          <div class="flex justify-end">
            <button
              mat-flat-button
              type="submit"
              [disabled]="
                enviando() ||
                !formulario.controls.aceptaReglamento.value ||
                !formulario.controls.autorizaDatos.value
              "
            >
              Enviar solicitud
            </button>
          </div>
        </form>
      } @else if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </main>

    <footer class="tc-re-pie">
      <div class="tc-re-ancho flex flex-wrap items-center justify-between gap-2">
        <span>Página publicada por la administración del conjunto.</span>
        <a routerLink="/">Hecha con tuCasa</a>
      </div>
    </footer>
    <tc-marca-version />
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      min-height: 100dvh;
      background: var(--mat-sys-surface-container-low);
      color: var(--mat-sys-on-surface);
    }
    .tc-re-ancho {
      width: min(48rem, 100% - 2rem);
      margin-inline: auto;
    }
    main {
      flex: 1;
      padding-block: clamp(1.75rem, 1.25rem + 2.5vw, 3.25rem);
    }
    .tc-re-barra {
      position: sticky;
      top: 0;
      z-index: 3;
      padding-block: 0.625rem;
      background: color-mix(in oklab, var(--mat-sys-surface) 88%, transparent);
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-re-marca {
      display: inline-flex;
      align-items: center;
      gap: 0.625rem;
      min-height: 2.75rem;
      font: var(--mat-sys-title-large);
      font-weight: 700;
      color: var(--mat-sys-on-surface);
      text-decoration: none;
      overflow-wrap: anywhere;
    }
    .tc-re-titulo {
      margin: 0 0 0.75rem;
      font: var(--mat-sys-headline-medium);
      font-weight: 700;
      letter-spacing: -0.015em;
      text-wrap: balance;
      overflow-wrap: anywhere;
    }
    .tc-re-texto {
      max-width: 65ch;
      margin: 0 0 1.5rem;
      color: var(--mat-sys-on-surface-variant);
      text-wrap: pretty;
    }
    .tc-re-exito {
      display: grid;
      justify-items: start;
      gap: 0.75rem;
      padding: 1.75rem;
      border-radius: var(--tc-radio-l);
      .tc-re-titulo,
      .tc-re-texto {
        margin-bottom: 0;
      }
    }
    .tc-re-formulario {
      display: flex;
      flex-direction: column;
      gap: 0.5rem;
    }
    .tc-re-grupo {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      min-width: 0;
      margin: 0 0 1rem;
      padding: 1.375rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--tc-radio-l);
      background: var(--mat-sys-surface-container-lowest);
      box-shadow: var(--tc-sombra-1);
      legend {
        padding-inline: 0.5rem;
        font: var(--mat-sys-title-medium);
        font-weight: 700;
      }
    }
    .tc-re-fila {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
      gap: 0 0.75rem;
    }
    .tc-re-nota {
      margin: 0 0 0.75rem;
      color: var(--mat-sys-on-surface-variant);
      text-wrap: pretty;
    }
    .tc-re-ocupacion {
      padding: 0.75rem 1rem;
      border-radius: var(--mat-sys-corner-small);
      background: var(--mat-sys-surface-container);
      ul {
        margin: 0.25rem 0 0;
        padding-inline-start: 1.25rem;
      }
    }
    .tc-re-valor {
      margin: 0.75rem 0 0;
      font-variant-numeric: tabular-nums;
    }
    .tc-re-pie {
      padding-block: 1.5rem 2.5rem;
      border-top: 1px solid var(--mat-sys-outline-variant);
      color: var(--mat-sys-on-surface-variant);
      a {
        color: var(--mat-sys-primary);
      }
    }
  `,
})
export class ReservaExternaPagina implements OnInit {
  private readonly api = inject(PublicoApi);
  private readonly titulo = inject(Title);
  private readonly pintarNavegador = colorDelNavegador();
  private readonly portal = inject(CONFIGURACION_LANDING).portalUrl;

  /** Dirección web del conjunto (parámetro de la ruta). */
  readonly direccion = input.required<string>();

  protected readonly pesos = pesos;
  protected readonly documentos = DOCUMENTOS;
  protected readonly vitrina = signal<VitrinaPublica | null>(null);
  protected readonly oferta = signal<OfertaExterna | null>(null);
  protected readonly cargando = signal(true);
  protected readonly inexistente = signal(false);
  protected readonly enviando = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly ocupadas = signal<FranjaOcupadaExterna[] | null>(null);
  /** Enlace a la página de la reserva en el portal, cuando la solicitud se creó. */
  protected readonly creada = signal<string | null>(null);

  protected readonly formulario = inject(NonNullableFormBuilder).group(
    {
      recurso: ['', Validators.required],
      fecha: ['', Validators.required],
      horaInicio: [''],
      horaFin: [''],
      asistentes: [1, [Validators.min(1)]],
      dias: [1, [Validators.min(1)]],
      placa: ['', [Validators.pattern(PATRON_PLACA)]],
      nombre: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(120)]],
      tipoDocumento: ['CC' as TipoDocumentoExterno, Validators.required],
      documento: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(20)]],
      correo: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
      telefono: ['', [Validators.required, Validators.minLength(7), Validators.maxLength(20)]],
      observaciones: ['', Validators.maxLength(1000)],
      aceptaReglamento: [false, Validators.requiredTrue],
      autorizaDatos: [false, Validators.requiredTrue],
    },
    { validators: horasEnOrden },
  );

  private readonly valores = toSignal(this.formulario.valueChanges, {
    initialValue: this.formulario.getRawValue(),
  });

  /** «ZONA:<id>» o «PARQUEADERO:<id>» → recurso e id. */
  private readonly eleccion = computed(() => {
    const [recurso, id] = (this.valores().recurso ?? '').split(':');
    return recurso && id ? { recurso: recurso as RecursoExterno, id } : null;
  });
  protected readonly esCelda = computed(() => this.eleccion()?.recurso === 'PARQUEADERO');
  protected readonly zona = computed(() => {
    const e = this.eleccion();
    return e?.recurso === 'ZONA' ? (this.oferta()?.zonas.find((z) => z.id === e.id) ?? null) : null;
  });
  protected readonly sinOferta = computed(() => {
    const o = this.oferta();
    return o !== null && o.zonas.length === 0 && o.celdas.length === 0;
  });
  protected readonly fechaMinima = computed(() =>
    sumarDias(aFechaLocal(new Date()), this.esCelda() ? 1 : 0),
  );
  protected readonly fechaMaxima = computed(() =>
    sumarDias(
      aFechaLocal(new Date()),
      this.esCelda() ? MAX_ANTICIPACION_CELDA : (this.zona()?.anticipacionDias ?? 0),
    ),
  );
  /** Lo que costaría la reserva elegida (``null`` sin elegir). */
  protected readonly valor = computed(() => {
    const o = this.oferta();
    const e = this.eleccion();
    if (!o || !e) return null;
    if (e.recurso === 'ZONA') return this.zona()?.valor ?? null;
    return o.valorDiaCelda * Math.max(1, Number(this.valores().dias) || 1);
  });

  async ngOnInit(): Promise<void> {
    try {
      const [v, o] = await Promise.all([
        this.api.conjunto(this.direccion()),
        this.api.ofertaExterna(this.direccion()),
      ]);
      this.vitrina.set(v);
      this.pintarNavegador(v.colorPrincipal);
      this.oferta.set(o);
      this.titulo.setTitle(`Reservas · ${v.nombre}`);
    } catch (e) {
      if (noExiste(e)) this.inexistente.set(true);
      else this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
    this.formulario.controls.recurso.valueChanges.subscribe((v) => this.ajustarCampos(v));
    this.formulario.valueChanges.subscribe(() => void this.consultarOcupacion());
  }

  /** Las validaciones dependen de si se reserva una zona (horas) o una celda (días y placa). */
  private ajustarCampos(eleccion: string): void {
    // Se calcula con el valor recibido: el formulario aún no emite el cambio del selector.
    const [recurso, id] = eleccion.split(':');
    const celda = recurso === 'PARQUEADERO';
    const capacidad = this.oferta()?.zonas.find((z) => z.id === id)?.capacidad ?? 1;
    const c = this.formulario.controls;
    c.horaInicio.setValidators(celda ? [] : [Validators.required]);
    c.horaFin.setValidators(celda ? [] : [Validators.required]);
    c.asistentes.setValidators(
      celda ? [] : [Validators.required, Validators.min(1), Validators.max(capacidad)],
    );
    c.dias.setValidators(
      celda
        ? [Validators.required, Validators.min(1), Validators.max(this.oferta()?.maxDiasCelda ?? 1)]
        : [],
    );
    c.placa.setValidators(celda ? [Validators.required, Validators.pattern(PATRON_PLACA)] : []);
    for (const control of [c.horaInicio, c.horaFin, c.asistentes, c.dias, c.placa]) {
      control.updateValueAndValidity({ emitEvent: false });
    }
  }

  private consulta = '';

  /** Muestra lo ya reservado del espacio elegido en las fechas elegidas. */
  private async consultarOcupacion(): Promise<void> {
    const e = this.eleccion();
    const fecha = this.formulario.controls.fecha.value;
    if (!e || !fecha) {
      this.ocupadas.set(null);
      return;
    }
    const dias = e.recurso === 'PARQUEADERO' ? Math.max(1, Number(this.valores().dias) || 1) : 1;
    const hasta = sumarDias(fecha, dias - 1);
    const clave = `${e.recurso}:${e.id}:${fecha}:${hasta}`;
    if (clave === this.consulta) return;
    this.consulta = clave;
    try {
      const franjas = await this.api.ocupacionExterna(
        this.direccion(),
        e.recurso,
        e.id,
        fecha,
        hasta,
      );
      if (this.consulta === clave) this.ocupadas.set(franjas);
    } catch {
      if (this.consulta === clave) this.ocupadas.set(null);
    }
  }

  protected mismoDia(f: FranjaOcupadaExterna): boolean {
    return f.desde.slice(0, 10) === f.hasta.slice(0, 10);
  }

  protected async enviar(): Promise<void> {
    const e = this.eleccion();
    if (this.formulario.invalid || !e) {
      this.formulario.markAllAsTouched();
      return;
    }
    const v = this.formulario.getRawValue();
    const zona = e.recurso === 'ZONA';
    this.enviando.set(true);
    this.error.set(null);
    try {
      const creada = await this.api.solicitarReserva(this.direccion(), {
        recurso: e.recurso,
        recursoId: e.id,
        fecha: v.fecha,
        horaInicio: zona ? v.horaInicio : null,
        horaFin: zona ? v.horaFin : null,
        asistentes: zona ? Number(v.asistentes) : null,
        dias: zona ? null : Number(v.dias),
        placa: zona ? null : v.placa.trim(),
        nombre: v.nombre.trim(),
        tipoDocumento: v.tipoDocumento,
        documento: v.documento.trim(),
        correo: v.correo.trim(),
        telefono: v.telefono.trim(),
        observaciones: v.observaciones.trim() || null,
        aceptaReglamento: v.aceptaReglamento,
        autorizaDatos: v.autorizaDatos,
      });
      this.creada.set(`${this.portal}/reserva-externa/${encodeURIComponent(creada.token)}`);
    } catch (err) {
      this.error.set(mensajeDeError(err));
    } finally {
      this.enviando.set(false);
    }
  }
}
