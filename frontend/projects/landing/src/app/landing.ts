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
import { enlaceWhatsapp, whatsappLegible } from '../../../../src/app/shared/whatsapp';
import { CONFIGURACION_LANDING } from './configuracion';
import { MODULOS } from './modulos';
import { mensajeDeError, PublicoApi } from './publico-api';
import type { Cotizacion, PlanPublico, TarifaPublica } from './tipos';

/** Espera antes de cotizar mientras la persona escribe la cantidad de viviendas. */
const ESPERA_COTIZACION_MS = 350;

/** Cantidades frecuentes de viviendas para probar la calculadora con un clic. */
const ATAJOS_VIVIENDAS = [40, 100, 200, 400] as const;

interface RolConjunto {
  readonly icono: string;
  readonly titulo: string;
  readonly resumen: string;
  readonly grupo: string;
}

const ROLES_CONJUNTO: readonly RolConjunto[] = [
  {
    icono: 'apartment',
    titulo: 'Administración',
    resumen:
      'Cartera, presupuesto, egresos, mantenimientos, facturación electrónica y vitrina pública en un solo flujo.',
    grupo: 'tc-grupo-administracion',
  },
  {
    icono: 'gavel',
    titulo: 'Consejo y control',
    resumen:
      'Aprobaciones trazables, auditoría por turnos, licitaciones selladas e informes claros para la copropiedad.',
    grupo: 'tc-grupo-control',
  },
  {
    icono: 'shield_person',
    titulo: 'Portería y vigilancia',
    resumen:
      'Registro ágil de visitantes, códigos QR, domicilios, correspondencia, minuta y mapa de parqueaderos en vivo.',
    grupo: 'tc-grupo-operacion',
  },
  {
    icono: 'home',
    titulo: 'Residentes y propietarios',
    resumen:
      'Autorizaciones desde el celular, estado de cuenta, reservas de zonas comunes, comunicados y voto en asamblea.',
    grupo: 'tc-grupo-hogar',
  },
];

/**
 * Página de venta de tuCasa (app aparte del portal, para el dominio principal). Los precios, el
 * descuento anual, los días de prueba y el contacto salen de la tarifa vigente y de los datos de
 * tuCasa que registra el súper administrador; si aún no hay tarifa publicada, la página no muestra
 * precios.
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
    <header class="tc-pub-barra">
      <div class="tc-pub-ancho flex items-center justify-between gap-3">
        <a href="#contenido-landing" class="tc-landing-marca">
          <span class="tc-landing-insignia" aria-hidden="true">
            <mat-icon>home_work</mat-icon>
          </span>
          <span>tuCasa</span>
        </a>
        <nav aria-label="Secciones" class="flex items-center gap-1">
          <a mat-button href="#roles" class="tc-solo-ancho">Para tu equipo</a>
          <a mat-button href="#modulos" class="tc-solo-ancho">Módulos</a>
          <a mat-button href="#planes" class="tc-solo-ancho">Planes</a>
          <a mat-flat-button [href]="portalUrl">Ingresar</a>
        </nav>
      </div>
    </header>

    <main id="contenido-landing" tabindex="-1" class="outline-none">
      <section class="tc-landing-heroe" aria-labelledby="titulo-landing">
        <div class="tc-pub-ancho tc-landing-heroe-rejilla">
          <div>
            <p class="tc-heroe-etiqueta">
              <mat-icon aria-hidden="true">domain</mat-icon>
              Propiedad horizontal · Colombia
            </p>
            <h1 id="titulo-landing" class="tc-landing-titulo">
              La administración de tu conjunto, clara para todos
            </h1>
            <p class="tc-landing-lema tc-heroe-lema">
              Portería, parqueaderos, cartera, asambleas y transparencia en un solo portal para la
              administración, el consejo, la portería y cada residente.
            </p>
            <div class="flex flex-wrap gap-3">
              <a mat-flat-button class="tc-cta-claro" href="#planes">
                <mat-icon aria-hidden="true">calculate</mat-icon>
                Calcula tu tarifa
              </a>
              @if (contacto()?.urlDemo; as demo) {
                <a mat-stroked-button class="tc-cta-borde" [href]="demo" target="_blank" rel="noopener">
                  <mat-icon aria-hidden="true">event</mat-icon>
                  Agenda una demostración
                </a>
              } @else if (contacto()) {
                <a mat-stroked-button class="tc-cta-borde" [href]="enlaceCorreo()"
                  >Solicita una demostración</a
                >
              }
              @if (enlaceWhatsapp(); as whatsapp) {
                <a mat-stroked-button class="tc-cta-borde" [href]="whatsapp" target="_blank" rel="noopener">
                  <mat-icon aria-hidden="true">chat</mat-icon>
                  Escríbenos por WhatsApp
                </a>
              }
            </div>
            <ul class="tc-landing-sellos" aria-label="Garantías de la plataforma">
              <li><mat-icon aria-hidden="true">gavel</mat-icon> Ley 675 de 2001</li>
              <li><mat-icon aria-hidden="true">verified_user</mat-icon> Habeas Data y MFA</li>
              <li><mat-icon aria-hidden="true">devices</mat-icon> Web y app instalable</li>
            </ul>
            @if (resumen(); as r) {
              <div class="tc-landing-cifras">
                <dl class="contents">
                  <div>
                    <dt>Conjuntos</dt>
                    <dd>{{ cifra(r.conjuntosActivos) }}</dd>
                  </div>
                  <div>
                    <dt>Viviendas</dt>
                    <dd>{{ cifra(r.viviendasGestionadas) }}</dd>
                  </div>
                </dl>
                <p>ya se administran con tuCasa</p>
              </div>
            }
          </div>

          <aside class="tc-heroe-escaparate" aria-hidden="true">
            <img
              src="img/arquitectura-tucasa.jpg"
              alt=""
              class="tc-heroe-foto"
              width="1400"
              height="788"
              fetchpriority="high"
            />
            <div class="tc-heroe-tarjeta-flotante">
              <div class="flex items-center justify-between gap-2 pb-2">
                <span class="text-xs font-semibold uppercase tracking-wider text-[#9de0b9]"
                  >Operación en vivo</span
                >
                <span class="tc-estado-vivo">Al día</span>
              </div>
              <div class="grid gap-2">
                <div class="tc-vivo-item">
                  <mat-icon>qr_code_2</mat-icon>
                  <span>Visitante autorizado desde el celular</span>
                </div>
                <div class="tc-vivo-item">
                  <mat-icon>how_to_vote</mat-icon>
                  <span>Quórum y votaciones por coeficiente</span>
                </div>
                <div class="tc-vivo-item">
                  <mat-icon>account_balance_wallet</mat-icon>
                  <span>Cartera, Bre-B y transparencia mensual</span>
                </div>
              </div>
            </div>
          </aside>
        </div>
      </section>

      <section id="roles" class="tc-landing-seccion tc-landing-roles-sec" aria-labelledby="titulo-roles">
        <div class="tc-pub-ancho">
          <p class="tc-eyebrow">Un portal, cada vista a su medida</p>
          <h2 id="titulo-roles" class="tc-landing-subtitulo">
            Cada persona ve exactamente lo que necesita
          </h2>
          <ul class="tc-landing-roles">
            @for (r of roles; track r.titulo) {
              <li class="tc-tarjeta tc-landing-rol">
                <span class="tc-icono-grupo" [class]="r.grupo" aria-hidden="true">
                  <mat-icon>{{ r.icono }}</mat-icon>
                </span>
                <h3 class="m-0">{{ r.titulo }}</h3>
                <p class="tc-secundario m-0">{{ r.resumen }}</p>
              </li>
            }
          </ul>
        </div>
      </section>

      <section id="modulos" class="tc-landing-seccion" aria-labelledby="titulo-modulos">
        <div class="tc-pub-ancho">
          <p class="tc-eyebrow">Plataforma integral</p>
          <h2 id="titulo-modulos" class="tc-landing-subtitulo">Todo lo que el conjunto necesita</h2>
          <p class="tc-landing-lema">
            Sin integraciones improvisadas ni hojas de cálculo dispersas: desde la entrada en
            portería hasta la rendición de cuentas ante propietarios.
          </p>
          <ul class="tc-landing-modulos">
            @for (m of modulos; track m.titulo) {
              <li class="tc-tarjeta tc-landing-modulo">
                <span class="tc-icono-grupo" [class]="'tc-grupo-' + m.grupo" aria-hidden="true">
                  <mat-icon>{{ m.icono }}</mat-icon>
                </span>
                <h3 class="m-0">{{ m.titulo }}</h3>
                <p class="tc-secundario m-0">{{ m.descripcion }}</p>
              </li>
            }
          </ul>
        </div>
      </section>

      <section
        id="planes"
        class="tc-landing-seccion tc-pub-alterna"
        aria-labelledby="titulo-planes"
      >
        <div class="tc-pub-ancho">
          <p class="tc-eyebrow">Tarifa transparente</p>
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
                <div class="mb-3 flex items-center justify-between gap-2">
                  <h3 class="m-0">Valor por vivienda al mes</h3>
                  <span class="tc-pastilla tc-ok">Todo incluido</span>
                </div>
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
                        <td class="tc-num font-semibold">{{ pesos(t.valorPorVivienda) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
                <ul class="tc-landing-condiciones">
                  @if (p.valorMinimoMensual > 0) {
                    <li>
                      <mat-icon aria-hidden="true">check_circle</mat-icon>
                      <span>Valor mínimo mensual: {{ pesos(p.valorMinimoMensual) }}.</span>
                    </li>
                  }
                  @if (descuentoAnual(p) > 0) {
                    <li>
                      <mat-icon aria-hidden="true">check_circle</mat-icon>
                      <span>Pago anual con {{ porcentaje(descuentoAnual(p)) }} de descuento.</span>
                    </li>
                  }
                  @if (p.diasPrueba > 0) {
                    <li>
                      <mat-icon aria-hidden="true">check_circle</mat-icon>
                      <span>{{ p.diasPrueba }} días de prueba sin costo.</span>
                    </li>
                  }
                  <li>
                    <mat-icon aria-hidden="true">check_circle</mat-icon>
                    <span>
                      Las viviendas llenan los rangos en orden: agregar una nunca baja la factura.
                    </span>
                  </li>
                </ul>
              </div>

              <div class="tc-tarjeta tc-landing-calc" aria-live="polite">
                <h3 class="mb-3 mt-0">Calcula el valor para tu conjunto</h3>
                <div class="tc-landing-atajos" role="group" aria-label="Tamaños de referencia">
                  @for (n of atajosViviendas; track n) {
                    <button
                      type="button"
                      class="tc-chip-atajo"
                      [class.tc-activo]="viviendas() === n"
                      (click)="elegirAtajo(n)"
                    >
                      {{ n }} viv.
                    </button>
                  }
                </div>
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
                      <dd class="tc-landing-total-principal">{{ pesos(c.mensual.valorTotal) }}</dd>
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
                  <details class="tc-landing-detalle">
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
                    <a mat-flat-button class="mt-4 w-full" [href]="enlaceCorreo()">
                      Quiero esta tarifa
                    </a>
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
        <section class="tc-landing-seccion tc-landing-contacto-banda" aria-labelledby="titulo-contacto">
          <div class="tc-pub-ancho">
            <h2 id="titulo-contacto" class="tc-landing-subtitulo">Hablemos de tu conjunto</h2>
            <p class="tc-landing-lema">
              Te mostramos el portal con la información de tu conjunto y te acompañamos en la
              configuración inicial.
            </p>
            <div class="flex flex-wrap gap-3">
              <a mat-flat-button class="tc-cta-claro" [href]="enlaceCorreo()">
                <mat-icon aria-hidden="true">mail</mat-icon> {{ c.email }}
              </a>
              @if (c.telefono; as telefono) {
                <a mat-stroked-button class="tc-cta-borde" [href]="'tel:' + telefono">
                  <mat-icon aria-hidden="true">call</mat-icon> {{ telefono }}
                </a>
              }
              @if (enlaceWhatsapp(); as whatsapp) {
                <a mat-stroked-button class="tc-cta-borde" [href]="whatsapp" target="_blank" rel="noopener">
                  <mat-icon aria-hidden="true">chat</mat-icon> WhatsApp {{ whatsappLegible(c.whatsapp) }}
                </a>
              }
              @if (c.urlDemo; as demo) {
                <a mat-stroked-button class="tc-cta-borde" [href]="demo" target="_blank" rel="noopener">
                  <mat-icon aria-hidden="true">event</mat-icon> Agenda una demostración
                </a>
              }
            </div>
          </div>
        </section>
      }
    </main>

    <footer class="tc-pub-pie">
      <div class="tc-pub-ancho flex flex-wrap items-center justify-between gap-4">
        <div class="flex items-center gap-2.5">
          <span class="tc-landing-insignia tc-chica" aria-hidden="true">
            <mat-icon>home_work</mat-icon>
          </span>
          <span>
            @if (contacto(); as c) {
              {{ c.nombre }} · {{ c.ciudad }}
            } @else {
              tuCasa
            }
          </span>
        </div>
        <div class="flex flex-wrap items-center gap-5">
          <a href="#modulos">Módulos</a>
          <a href="#planes">Planes</a>
          <a [href]="portalUrl">Ingresar al portal</a>
        </div>
      </div>
    </footer>
    <tc-marca-version />
  `,
  styles: `
    :host { display: block; min-height: 100dvh; background: var(--mat-sys-surface); color: var(--mat-sys-on-surface); }
    .tc-landing-marca { display: inline-flex; align-items: center; gap: 0.625rem; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: 1.35rem; font-weight: 600; color: var(--mat-sys-on-surface); text-decoration: none; }
    .tc-landing-insignia {
      display: grid; place-items: center; width: 2.25rem; height: 2.25rem; border-radius: 10px;
      background: var(--mat-sys-primary); color: var(--mat-sys-on-primary);
      &.tc-chica { width: 1.85rem; height: 1.85rem; border-radius: 8px; mat-icon { font-size: 1.1rem; width: 1.1rem; height: 1.1rem; } }
    }
    .tc-landing-heroe {
      padding-block: clamp(3rem, 2.2rem + 5vw, 5.75rem);
      color: #f7f5ef;
      background:
        radial-gradient(50rem 28rem at 8% 0%, rgba(127, 211, 162, 0.2), transparent 62%),
        radial-gradient(40rem 28rem at 92% 100%, rgba(230, 179, 125, 0.2), transparent 58%),
        linear-gradient(135deg, #0d2217 0%, #143323 55%, #0e2519 100%);
    }
    .tc-landing-heroe-rejilla { display: grid; gap: 2.5rem; align-items: center; @media (min-width: 960px) { grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr); } }
    .tc-heroe-etiqueta {
      display: inline-flex; align-items: center; gap: 0.4rem; margin: 0 0 1rem; padding: 0.3rem 0.85rem;
      border: 1px solid rgba(127, 211, 162, 0.32); border-radius: 999px; background: rgba(127, 211, 162, 0.12);
      color: #a9e6c3; font: var(--mat-sys-label-large); font-weight: 600;
      mat-icon { width: 1rem; height: 1rem; font-size: 1rem; }
    }
    .tc-landing-titulo { margin: 0 0 1.125rem; max-width: 18ch; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: clamp(2.25rem, 1.5rem + 2.8vw, 3.65rem); font-weight: 600; line-height: 1.05; letter-spacing: -0.025em; text-wrap: balance; color: #ffffff; }
    .tc-landing-lema { max-width: 56ch; margin: 0 0 1.75rem; font: var(--mat-sys-body-large); color: var(--mat-sys-on-surface-variant); text-wrap: pretty; }
    .tc-heroe-lema { color: #d5e6dc; }
    .tc-landing-sellos {
      display: flex; flex-wrap: wrap; gap: 0.75rem 1.5rem; margin: 2rem 0 0; padding: 1.25rem 0 0; list-style: none;
      border-top: 1px solid rgba(255, 255, 255, 0.14); color: #cde2d6; font: var(--mat-sys-body-medium);
      li { display: inline-flex; align-items: center; gap: 0.4rem; }
      mat-icon { width: 1.125rem; height: 1.125rem; font-size: 1.125rem; color: #7fd3a2; }
    }
    .tc-heroe-escaparate {
      position: relative; display: grid; gap: 0.875rem;
    }
    .tc-heroe-foto {
      display: block; width: 100%; height: auto; aspect-ratio: 16 / 10; object-fit: cover;
      border-radius: 22px; border: 1px solid rgba(255, 255, 255, 0.18); box-shadow: 0 28px 56px -16px rgba(0, 0, 0, 0.55);
    }
    .tc-heroe-tarjeta-flotante {
      padding: 1rem 1.125rem; border-radius: 16px; border: 1px solid rgba(255, 255, 255, 0.16);
      background: rgba(11, 28, 19, 0.88); backdrop-filter: blur(12px); color: #f4f7f5; box-shadow: 0 20px 40px -12px rgba(0, 0, 0, 0.5);
      @media (min-width: 640px) { margin: -3.25rem 1rem 0; }
    }
    .tc-estado-vivo { padding: 0.125rem 0.6rem; border-radius: 999px; background: rgba(127, 211, 162, 0.2); color: #9de0b9; font-size: 0.75rem; font-weight: 700; }
    .tc-vivo-item {
      display: flex; align-items: center; gap: 0.6rem; font-size: 0.875rem; color: #e4efe8;
      mat-icon { width: 1.1rem; height: 1.1rem; font-size: 1.1rem; color: #e6b37d; flex: none; }
    }
    .tc-landing-seccion { padding-block: clamp(2.75rem, 1.9rem + 3.4vw, 5rem); }
    .tc-landing-roles-sec { border-bottom: 1px solid var(--mat-sys-outline-variant); }
    .tc-landing-subtitulo { margin: 0 0 1rem; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: clamp(1.65rem, 1.3rem + 1.3vw, 2.35rem); font-weight: 600; line-height: 1.15; letter-spacing: -0.02em; text-wrap: balance; }
    .tc-landing-roles, .tc-landing-modulos { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 15.5rem), 1fr)); gap: 1rem; }
    .tc-landing-rol, .tc-landing-modulo {
      display: grid; align-content: start; gap: 0.625rem; padding: 1.5rem; border-radius: var(--tc-radio-l);
      h3 { font: var(--mat-sys-title-medium); font-weight: 700; }
      &:hover { border-color: color-mix(in oklab, var(--mat-sys-primary) 42%, var(--mat-sys-outline-variant)); box-shadow: var(--tc-sombra-2); }
    }
    .tc-landing-precios {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: 1.25rem; align-items: start;
      > .tc-tarjeta { padding: 1.5rem; border-radius: var(--tc-radio-l); }
      h3 { font: var(--mat-sys-title-medium); font-weight: 700; }
    }
    .tc-landing-calc { border-top: 4px solid var(--mat-sys-primary); }
    .tc-landing-atajos { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 1rem; }
    .tc-chip-atajo {
      padding: 0.35rem 0.75rem; border: 1px solid var(--mat-sys-outline-variant); border-radius: 999px;
      background: var(--mat-sys-surface-container-low); color: var(--mat-sys-on-surface); font: var(--mat-sys-label-large); cursor: pointer;
      &:hover { border-color: var(--mat-sys-primary); }
      &.tc-activo { border-color: var(--mat-sys-primary); background: var(--mat-sys-primary); color: var(--mat-sys-on-primary); }
      &:focus-visible { outline: 3px solid var(--mat-sys-primary); outline-offset: 2px; }
    }
    .tc-landing-condiciones {
      margin: 1.25rem 0 0; padding: 0; list-style: none; display: grid; gap: 0.5rem; color: var(--mat-sys-on-surface-variant);
      li { display: flex; align-items: flex-start; gap: 0.5rem; }
      mat-icon { flex: none; width: 1.125rem; height: 1.125rem; margin-top: 0.15rem; font-size: 1.125rem; color: var(--mat-sys-primary); }
    }
    .tc-landing-total {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(8.5rem, 1fr)); gap: 0.875rem; margin: 0.75rem 0 1rem;
      padding: 1rem; border-radius: var(--tc-radio-m); background: var(--mat-sys-surface-container-low);
      dt { font: var(--mat-sys-label-medium); color: var(--mat-sys-on-surface-variant); }
      dd { margin: 0.125rem 0 0; font: var(--mat-sys-title-large); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
    }
    .tc-landing-total-principal { color: var(--mat-sys-primary); }
    .tc-landing-detalle { padding: 0.75rem 1rem; border: 1px solid var(--mat-sys-outline-variant); border-radius: var(--tc-radio-m); background: var(--mat-sys-surface); }
    .tc-landing-pasos {
      list-style: none; margin: 0.5rem 0 0; padding: 0;
      li { display: flex; justify-content: space-between; gap: 1rem; padding-block: 0.35rem; border-bottom: 1px solid var(--mat-sys-outline-variant); &:last-child { border-bottom: 0; } }
    }
    summary { cursor: pointer; font-weight: 600; color: var(--mat-sys-primary); }
    .tc-landing-contacto-banda {
      background: linear-gradient(125deg, #102b1d 0%, #173d29 60%, #0d2117 100%); color: #f4f8f5;
      .tc-landing-lema { color: #d6eadc; }
    }
    .tc-cta-claro { --mat-button-filled-container-color: #ffffff; --mat-button-filled-label-text-color: #0e281a; }
    .tc-cta-borde { --mat-button-outlined-label-text-color: #f4f8f5; --mat-button-outlined-outline-color: rgba(244, 248, 245, 0.55); }
    @media (max-width: 599px) { .tc-solo-ancho { display: none; } }
  `,
})
export class Landing implements OnInit {
  private readonly api = inject(PublicoApi);
  protected readonly portalUrl = inject(CONFIGURACION_LANDING).portalUrl;

  protected readonly modulos = MODULOS;
  protected readonly roles = ROLES_CONJUNTO;
  protected readonly atajosViviendas = ATAJOS_VIVIENDAS;
  protected readonly pesos = pesos;
  protected readonly maxViviendas = 100_000;

  protected readonly cargando = signal(true);
  protected readonly error = signal('');
  private readonly datos = signal<TarifaPublica | null>(null);
  protected readonly plan = computed(() => this.datos()?.plan ?? null);
  protected readonly contacto = computed(() => this.datos()?.contacto ?? null);
  /** Cifras públicas de tuCasa; el API solo las envía si el súper administrador lo permite. */
  protected readonly resumen = computed(() => this.datos()?.resumenPlataforma ?? null);
  protected readonly whatsappLegible = whatsappLegible;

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

  /** Chat de WhatsApp con tuCasa; si ya cotizó, el mensaje lleva la cantidad de viviendas. */
  protected readonly enlaceWhatsapp = computed(() => {
    const cot = this.cotizacion();
    return enlaceWhatsapp(
      this.contacto()?.whatsapp,
      cot
        ? `Hola, quiero conocer tuCasa para mi conjunto de ${cot.viviendas} viviendas.`
        : 'Hola, quiero conocer tuCasa para mi conjunto.',
    );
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

  protected cifra(valor: number): string {
    return valor.toLocaleString('es-CO');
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

  protected elegirAtajo(cantidad: number): void {
    this.viviendas.set(cantidad);
    clearTimeout(this.espera);
    this.errorCotizacion.set('');
    void this.cotizar(cantidad);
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
