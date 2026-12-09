import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  OnInit,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MarcaVersion } from '../../../../src/app/core/version/marca-version';
import { pesos, porcentaje } from '../../../../src/app/shared/formato';
import { CONFIGURACION_LANDING } from './configuracion';
import { MODULOS } from './modulos';
import { mensajeDeError, PublicoApi } from './publico-api';
import type { Cotizacion, PlanPublico, TarifaPublica } from './tipos';

/** Espera antes de cotizar mientras la persona escribe la cantidad de viviendas. */
const ESPERA_COTIZACION_MS = 350;

/**
 * Página de venta de tuCasa (app aparte del portal, para el dominio principal). Los precios, el descuento anual, los días de prueba y el contacto
 * salen de la tarifa vigente y de los datos de tuCasa que registra el súper administrador; si
 * aún no hay tarifa publicada, la página no muestra precios.
 */
@Component({
  selector: 'tc-pagina-venta',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    FormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MarcaVersion,
  ],
  template: `
    <a class="tc-saltar" href="#contenido-landing">Saltar al contenido</a>
    <header class="tc-landing-barra">
      <div class="tc-landing-ancho flex items-center justify-between gap-3">
        <span class="tc-landing-marca"
          ><mat-icon aria-hidden="true">home_work</mat-icon> tuCasa</span
        >
        <nav aria-label="Secciones" class="flex items-center gap-1">
          <a mat-button href="#modulos" class="tc-solo-ancho">Módulos</a>
          <a mat-button href="#planes" class="tc-solo-ancho">Planes</a>
          <a mat-flat-button [href]="portalUrl">Ingresar</a>
        </nav>
      </div>
    </header>

    <main id="contenido-landing" tabindex="-1" class="outline-none">
      <section class="tc-landing-heroe" aria-labelledby="titulo-landing">
        <div class="tc-landing-ancho">
          <h1 id="titulo-landing" class="tc-landing-titulo">
            La administración de tu conjunto, clara para todos
          </h1>
          <p class="tc-landing-lema">
            Portería, parqueaderos, cartera, asambleas y transparencia en un solo portal para la
            administración, el consejo, la portería y cada residente.
          </p>
          <div class="flex flex-wrap gap-3">
            <a mat-flat-button href="#planes">Calcula tu tarifa</a>
            @if (contacto(); as c) {
              <a mat-stroked-button [href]="enlaceCorreo()">Solicita una demostración</a>
            }
          </div>
        </div>
      </section>

      <section id="modulos" class="tc-landing-seccion" aria-labelledby="titulo-modulos">
        <div class="tc-landing-ancho">
          <h2 id="titulo-modulos" class="tc-landing-subtitulo">Todo lo que el conjunto necesita</h2>
          <ul class="tc-landing-modulos">
            @for (m of modulos; track m.titulo) {
              <li class="tc-tarjeta tc-landing-modulo">
                <mat-icon class="tc-landing-icono" aria-hidden="true">{{ m.icono }}</mat-icon>
                <h3 class="m-0">{{ m.titulo }}</h3>
                <p class="tc-secundario m-0">{{ m.descripcion }}</p>
              </li>
            }
          </ul>
        </div>
      </section>

      <section
        id="planes"
        class="tc-landing-seccion tc-landing-planes"
        aria-labelledby="titulo-planes"
      >
        <div class="tc-landing-ancho">
          <h2 id="titulo-planes" class="tc-landing-subtitulo">Un solo plan, todos los módulos</h2>
          @if (cargando()) {
            <mat-progress-bar mode="indeterminate" aria-label="Cargando la tarifa" />
          } @else if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          } @else if (plan(); as p) {
            <p class="tc-landing-lema">
              Pagas por vivienda (apartamentos y casas; locales y parqueaderos no cuentan). Entre
              más viviendas, menor el valor de cada una.
            </p>
            <div class="tc-landing-precios">
              <div class="tc-tarjeta">
                <h3 class="mt-0">Valor por vivienda al mes</h3>
                <table class="tc-tabla w-full">
                  <caption class="sr-only">
                    Valor por vivienda según la cantidad de viviendas
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Viviendas</th>
                      <th scope="col" class="tc-num">Por vivienda</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (t of p.tramos; track t.viviendasDesde) {
                      <tr>
                        <td>{{ rango(t.viviendasDesde, t.viviendasHasta) }}</td>
                        <td class="tc-num">{{ pesos(t.valorPorVivienda) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
                <ul class="tc-landing-condiciones">
                  @if (p.valorMinimoMensual > 0) {
                    <li>Valor mínimo mensual: {{ pesos(p.valorMinimoMensual) }}.</li>
                  }
                  @if (descuentoAnual(p) > 0) {
                    <li>Pago anual con {{ porcentaje(descuentoAnual(p)) }} de descuento.</li>
                  }
                  @if (p.diasPrueba > 0) {
                    <li>{{ p.diasPrueba }} días de prueba sin costo.</li>
                  }
                  <li>
                    Las viviendas llenan los rangos en orden: agregar una nunca baja la factura.
                  </li>
                </ul>
              </div>

              <div class="tc-tarjeta" aria-live="polite">
                <h3 class="mt-0">Calcula el valor para tu conjunto</h3>
                <mat-form-field class="w-full">
                  <mat-label>Cantidad de viviendas</mat-label>
                  <input
                    matInput
                    type="number"
                    inputmode="numeric"
                    min="1"
                    [max]="maxViviendas"
                    [ngModel]="viviendas()"
                    (ngModelChange)="cambiarViviendas($event)"
                  />
                  <mat-hint>Apartamentos y casas del conjunto</mat-hint>
                </mat-form-field>
                @if (cotizando()) {
                  <mat-progress-bar mode="indeterminate" aria-label="Calculando" />
                }
                @if (cotizacion(); as c) {
                  <dl class="tc-landing-total">
                    <div>
                      <dt>Mensual</dt>
                      <dd>{{ pesos(c.mensual.valorTotal) }}</dd>
                    </div>
                    <div>
                      <dt>Anual</dt>
                      <dd>{{ pesos(c.anual.valorTotal) }}</dd>
                    </div>
                    <div>
                      <dt>Por vivienda al mes</dt>
                      <dd>{{ pesos(c.mensual.valorTotal / c.viviendas) }}</dd>
                    </div>
                  </dl>
                  <details>
                    <summary>Cómo se calcula</summary>
                    <ul class="tc-landing-pasos">
                      @for (paso of c.mensual.pasos; track $index) {
                        <li>
                          <span>{{ paso.concepto }}</span>
                          <span class="tc-num">{{ pesos(paso.valor) }}</span>
                        </li>
                      }
                    </ul>
                  </details>
                  @if (contacto()) {
                    <a mat-flat-button class="mt-3" [href]="enlaceCorreo()">Quiero esta tarifa</a>
                  }
                } @else if (errorCotizacion()) {
                  <p class="tc-error" role="alert">{{ errorCotizacion() }}</p>
                }
              </div>
            </div>
          } @else {
            <p class="tc-aviso">
              Estamos preparando los planes. Escríbenos y te enviamos una propuesta para tu
              conjunto.
            </p>
          }
        </div>
      </section>

      @if (contacto(); as c) {
        <section class="tc-landing-seccion" aria-labelledby="titulo-contacto">
          <div class="tc-landing-ancho tc-landing-contacto">
            <h2 id="titulo-contacto" class="tc-landing-subtitulo">Hablemos de tu conjunto</h2>
            <p class="tc-landing-lema">
              Te mostramos el portal con la información de tu conjunto y te acompañamos en la
              configuración inicial.
            </p>
            <div class="flex flex-wrap gap-3">
              <a mat-flat-button [href]="enlaceCorreo()">
                <mat-icon aria-hidden="true">mail</mat-icon> {{ c.email }}
              </a>
              @if (c.telefono; as telefono) {
                <a mat-stroked-button [href]="'tel:' + telefono">
                  <mat-icon aria-hidden="true">call</mat-icon> {{ telefono }}
                </a>
              }
            </div>
          </div>
        </section>
      }
    </main>

    <footer class="tc-landing-pie">
      <div class="tc-landing-ancho flex flex-wrap items-center justify-between gap-2">
        <span>
          @if (contacto(); as c) {
            {{ c.nombre }} · {{ c.ciudad }}
          } @else {
            tuCasa
          }
        </span>
        <a [href]="portalUrl">Ingresar al portal</a>
      </div>
    </footer>
    <tc-marca-version />
  `,
  styles: `
    :host {
      display: block;
      min-height: 100dvh;
      background: var(--mat-sys-surface);
      color: var(--mat-sys-on-surface);
    }
    .tc-landing-ancho {
      width: min(72rem, 100% - 2rem);
      margin-inline: auto;
    }
    .tc-landing-barra {
      position: sticky;
      top: 0;
      z-index: 2;
      padding-block: 0.5rem;
      background: color-mix(in srgb, var(--mat-sys-surface) 88%, transparent);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-landing-marca {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      font: var(--mat-sys-title-large);
      color: var(--mat-sys-primary);
    }
    .tc-landing-heroe {
      padding-block: clamp(2.5rem, 2rem + 5vw, 6rem);
      background:
        radial-gradient(
          60rem 30rem at 10% -10%,
          color-mix(in oklab, var(--mat-sys-primary) 16%, transparent),
          transparent
        ),
        var(--mat-sys-surface-container-low);
    }
    .tc-landing-titulo {
      margin: 0 0 1rem;
      max-width: 24ch;
      font: var(--mat-sys-display-small);
      font-size: clamp(2rem, 1.4rem + 2.6vw, 3.25rem);
      line-height: 1.1;
      text-wrap: balance;
    }
    .tc-landing-lema {
      max-width: 60ch;
      margin: 0 0 1.5rem;
      font: var(--mat-sys-body-large);
      color: var(--mat-sys-on-surface-variant);
      text-wrap: pretty;
    }
    .tc-landing-seccion {
      padding-block: clamp(2rem, 1.5rem + 3vw, 4rem);
    }
    .tc-landing-planes {
      background: var(--mat-sys-surface-container-low);
    }
    .tc-landing-subtitulo {
      margin: 0 0 1.25rem;
      font: var(--mat-sys-headline-medium);
      text-wrap: balance;
    }
    .tc-landing-modulos {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 15rem), 1fr));
      gap: 1rem;
    }
    .tc-landing-modulo {
      display: grid;
      align-content: start;
      gap: 0.5rem;
      padding: 1.25rem;
      h3 {
        font: var(--mat-sys-title-medium);
      }
    }
    .tc-landing-icono {
      color: var(--mat-sys-primary);
    }
    .tc-landing-precios {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr));
      gap: 1rem;
      align-items: start;
      > .tc-tarjeta {
        padding: 1.25rem;
      }
      h3 {
        font: var(--mat-sys-title-medium);
      }
    }
    .tc-landing-condiciones {
      margin: 1rem 0 0;
      padding-inline-start: 1.25rem;
      display: grid;
      gap: 0.25rem;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-landing-total {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr));
      gap: 0.75rem;
      margin: 0.5rem 0 1rem;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font: var(--mat-sys-title-large);
        /* Cada cifra debajo de su etiqueta, alineada al mismo borde. */
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
      }
    }
    .tc-landing-pasos {
      list-style: none;
      margin: 0.5rem 0 0;
      padding: 0;
      li {
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        padding-block: 0.25rem;
        border-bottom: 1px solid var(--mat-sys-outline-variant);
      }
    }
    summary {
      cursor: pointer;
      color: var(--mat-sys-primary);
    }
    .tc-landing-pie {
      padding-block: 1.5rem 2.5rem;
      border-top: 1px solid var(--mat-sys-outline-variant);
      color: var(--mat-sys-on-surface-variant);
      a {
        color: var(--mat-sys-primary);
      }
    }
    @media (max-width: 599px) {
      .tc-solo-ancho {
        display: none;
      }
    }
  `,
})
export class Landing implements OnInit {
  private readonly api = inject(PublicoApi);
  protected readonly portalUrl = inject(CONFIGURACION_LANDING).portalUrl;

  protected readonly modulos = MODULOS;
  protected readonly pesos = pesos;
  protected readonly maxViviendas = 100_000;

  protected readonly cargando = signal(true);
  protected readonly error = signal('');
  private readonly datos = signal<TarifaPublica | null>(null);
  protected readonly plan = computed(() => this.datos()?.plan ?? null);
  protected readonly contacto = computed(() => this.datos()?.contacto ?? null);

  protected readonly viviendas = signal<number | null>(null);
  protected readonly cotizacion = signal<Cotizacion | null>(null);
  protected readonly cotizando = signal(false);
  protected readonly errorCotizacion = signal('');
  private espera: ReturnType<typeof setTimeout> | undefined;
  private consulta = 0;

  /** Correo a tuCasa con la cotización, si la persona ya calculó una. */
  protected readonly enlaceCorreo = computed(() => {
    const c = this.contacto();
    if (!c) return '';
    const cot = this.cotizacion();
    const asunto = 'Quiero tuCasa para mi conjunto';
    const cuerpo = cot
      ? `Hola, mi conjunto tiene ${cot.viviendas} viviendas. La calculadora me dio ` +
        `${pesos(cot.mensual.valorTotal)} al mes o ${pesos(cot.anual.valorTotal)} al año. ` +
        'Quiero una demostración.'
      : 'Hola, quiero una demostración del portal para mi conjunto.';
    return `mailto:${c.email}?subject=${encodeURIComponent(asunto)}&body=${encodeURIComponent(cuerpo)}`;
  });

  async ngOnInit(): Promise<void> {
    try {
      this.datos.set(await this.api.tarifa());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected rango(desde: number, hasta: number | null | undefined): string {
    return hasta ? `${desde} a ${hasta}` : `${desde} en adelante`;
  }

  protected descuentoAnual(p: PlanPublico): number {
    return Number(p.descuentoPagoAnualPct);
  }

  protected porcentaje(valor: number): string {
    return porcentaje(valor, 2);
  }

  protected cambiarViviendas(valor: number | null): void {
    this.viviendas.set(valor);
    clearTimeout(this.espera);
    this.errorCotizacion.set('');
    const cantidad = Number(valor);
    if (!Number.isInteger(cantidad) || cantidad < 1 || cantidad > this.maxViviendas) {
      this.cotizacion.set(null);
      if (valor !== null && String(valor) !== '') {
        this.errorCotizacion.set(
          `Escribe un número entero de 1 a ${pesos(this.maxViviendas).slice(1)}.`,
        );
      }
      return;
    }
    this.espera = setTimeout(() => void this.cotizar(cantidad), ESPERA_COTIZACION_MS);
  }

  private async cotizar(viviendas: number): Promise<void> {
    const consulta = ++this.consulta;
    this.cotizando.set(true);
    try {
      const resultado = await this.api.cotizar(viviendas);
      if (consulta === this.consulta) this.cotizacion.set(resultado);
    } catch (error) {
      if (consulta === this.consulta) {
        this.cotizacion.set(null);
        this.errorCotizacion.set(mensajeDeError(error));
      }
    } finally {
      if (consulta === this.consulta) this.cotizando.set(false);
    }
  }
}
