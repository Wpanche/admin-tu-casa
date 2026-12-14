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
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { MarcaVersion } from '../../../../src/app/core/version/marca-version';
import { pesos } from '../../../../src/app/shared/formato';
import { iconoServicio } from './iconos-servicio';
import { colorDelNavegador, HOST_TEMA_CONJUNTO } from './tema-conjunto';
import { mensajeDeError, noExiste, PublicoApi } from './publico-api';
import type {
  AnuncioPublico,
  EstadoLicitacionPublica,
  OfertaExterna,
  TipoContrato,
  VitrinaPublica,
} from './tipos';

const ESTADOS_LICITACION: Record<EstadoLicitacionPublica, string> = {
  ABIERTA: 'Recibe propuestas',
  EN_EVALUACION: 'En evaluación',
  ADJUDICADA: 'Adjudicada',
  DESIERTA: 'Desierta',
};

const TIPOS_UNIDAD: Record<AnuncioPublico['tipoUnidad'], string> = {
  APARTAMENTO: 'Apartamento',
  CASA: 'Casa',
  LOCAL: 'Local',
  PARQUEADERO: 'Parqueadero',
};

const CONTRATOS: Record<TipoContrato, string> = {
  TERMINO_INDEFINIDO: 'Término indefinido',
  TERMINO_FIJO: 'Término fijo',
  OBRA_LABOR: 'Obra o labor',
  PRESTACION_SERVICIOS: 'Prestación de servicios',
  MEDIO_TIEMPO: 'Medio tiempo',
};

/**
 * Página pública de un conjunto («/c/<dirección>»): lo que la administración publicó desde el
 * portal. Si la página no existe o se retiró, se dice sin más detalle.
 */
@Component({
  selector: 'tc-pagina-conjunto',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: HOST_TEMA_CONJUNTO,
  imports: [
    MarcaConjunto,
    DatePipe,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MarcaVersion,
    RouterLink,
  ],
  template: `
    <a class="tc-saltar" href="#contenido-conjunto">Saltar al contenido</a>
    <header class="tc-pc-barra">
      <div class="tc-pc-ancho flex items-center justify-between gap-3">
        <span class="tc-pc-marca">
          <tc-marca-conjunto [vitrina]="vitrina()" [direccion]="direccion()" />
        </span>
        @if (vitrina(); as v) {
          <nav class="flex flex-wrap justify-end" aria-label="Secciones">
            @if (ofreceReservas()) {
              <a mat-button [routerLink]="['/c', direccion(), 'reservas']">Reservas</a>
            }
            @if (v.anuncios.length) {
              <a mat-button href="#arriendos">Arriendos y ventas</a>
            }
            @if (v.licitaciones.length) {
              <a mat-button href="#licitaciones">Licitaciones</a>
            }
            @if (v.vacantes.length) {
              <a mat-button href="#empleos">Empleos</a>
            }
            @if (v.documentos.length) {
              <a mat-button href="#documentos">Documentos</a>
            }
            <a mat-button [routerLink]="['/c', direccion(), 'proveedores']">Proveedores</a>
          </nav>
        }
      </div>
    </header>

    <main id="contenido-conjunto" tabindex="-1" class="outline-none">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando la página del conjunto" />
      } @else if (inexistente()) {
        <section class="tc-pc-seccion">
          <div class="tc-pc-ancho">
            <h1 class="tc-pc-titulo">Esta página no está disponible</h1>
            <p class="tc-pc-lema">
              El conjunto no tiene una página pública con esta dirección o la retiró.
            </p>
            <a mat-flat-button routerLink="/">Conoce tuCasa</a>
          </div>
        </section>
      } @else if (error()) {
        <section class="tc-pc-seccion">
          <div class="tc-pc-ancho">
            <p class="tc-error" role="alert">{{ error() }}</p>
          </div>
        </section>
      } @else if (vitrina(); as v) {
        <section
          class="tc-pc-heroe"
          [class.tc-pc-con-portada]="!!v.bannerVersion"
          [style.--tc-portada]="
            v.bannerVersion ? 'url(' + api.urlBanner(direccion(), v.bannerVersion) + ')' : null
          "
          aria-labelledby="titulo-conjunto"
        >
          <div class="tc-pc-ancho">
            @if (v.logoVersion) {
              <img
                class="tc-pc-logo"
                [src]="api.urlLogo(direccion(), v.logoVersion)"
                [alt]="'Logo de ' + v.nombre"
              />
            }
            <h1 id="titulo-conjunto" class="tc-pc-titulo">{{ v.nombre }}</h1>
            <p class="tc-pc-ubicacion">
              <mat-icon aria-hidden="true">location_on</mat-icon>
              <span>
                @if (v.direccion) {
                  {{ v.direccion }} ·
                }
                {{ v.ciudad }}
              </span>
              @if (v.direccion) {
                <a [href]="enlaceMapa()" target="_blank" rel="noopener">Ver en el mapa</a>
              }
            </p>
            <p class="tc-pc-lema">{{ v.descripcion }}</p>
          </div>
        </section>

        @if (v.fotos.length) {
          <section class="tc-pc-seccion" aria-labelledby="titulo-fotos">
            <div class="tc-pc-ancho">
              <h2 id="titulo-fotos" class="tc-pc-subtitulo">Fotos</h2>
              <ul class="tc-pc-fotos">
                @for (f of v.fotos; track f.id) {
                  <li>
                    <figure class="m-0">
                      <img
                        [src]="urlFoto(f.id)"
                        [alt]="f.descripcion"
                        loading="lazy"
                        decoding="async"
                        width="400"
                        height="300"
                      />
                      <figcaption>{{ f.descripcion }}</figcaption>
                    </figure>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.servicios.length) {
          <section class="tc-pc-seccion tc-pc-alterna" aria-labelledby="titulo-servicios">
            <div class="tc-pc-ancho">
              <h2 id="titulo-servicios" class="tc-pc-subtitulo">Lo que ofrece el conjunto</h2>
              <ul class="tc-pc-servicios">
                @for (s of v.servicios; track s) {
                  <li>
                    <span class="tc-pc-icono-servicio" aria-hidden="true">
                      <mat-icon>{{ icono(s) }}</mat-icon>
                    </span>
                    <span>{{ s }}</span>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.sector) {
          <section id="sector" class="tc-pc-seccion" aria-labelledby="titulo-sector">
            <div class="tc-pc-ancho grid items-start gap-x-12 gap-y-6 md:grid-cols-2">
              <div>
                <h2 id="titulo-sector" class="tc-pc-subtitulo">Ubicación y sector</h2>
                <p class="m-0 max-w-[65ch] whitespace-pre-line leading-relaxed [text-wrap:pretty]">
                  {{ v.sector }}
                </p>
              </div>
              <div
                class="tc-pc-tarjeta grid justify-items-start gap-3 p-5 [overflow-wrap:anywhere]"
              >
                <mat-icon aria-hidden="true" class="tc-pc-primario">location_on</mat-icon>
                <p class="m-0">
                  @if (v.direccion) {
                    <strong>{{ v.direccion }}</strong><br />
                  }
                  {{ v.ciudad }}
                </p>
                @if (v.direccion) {
                  <a mat-stroked-button [href]="enlaceMapa()" target="_blank" rel="noopener">
                    <mat-icon aria-hidden="true">map</mat-icon> Abrir el mapa
                  </a>
                }
              </div>
            </div>
          </section>
        }

        @if (oferta(); as o) {
          @if (o.zonas.length || o.celdas.length) {
            <section class="tc-pc-seccion" aria-labelledby="titulo-reservas">
              <div class="tc-pc-ancho tc-pc-llamado">
                <div>
                  <h2 id="titulo-reservas" class="tc-pc-subtitulo mb-2">
                    Reserva nuestros espacios
                  </h2>
                  <p class="tc-pc-texto">
                    Aunque no vivas aquí, puedes pedir
                    {{ nombresOferta(o.zonas.length, o.celdas.length) }}. La administración revisa
                    la solicitud y pagas en línea para confirmarla.
                  </p>
                  @if (o.zonas.length) {
                    <ul class="tc-pc-ofrecidos">
                      @for (z of o.zonas; track z.id) {
                        <li>{{ z.nombre }} · {{ z.valor ? pesos(z.valor) : 'sin costo' }}</li>
                      }
                    </ul>
                  }
                </div>
                <a mat-flat-button [routerLink]="['/c', direccion(), 'reservas']">
                  Ver disponibilidad y reservar
                </a>
              </div>
            </section>
          }
        }

        @if (v.anuncios.length) {
          <section id="arriendos" class="tc-pc-seccion" aria-labelledby="titulo-arriendos">
            <div class="tc-pc-ancho">
              <h2 id="titulo-arriendos" class="tc-pc-subtitulo">Arriendos y ventas</h2>
              <p class="tc-pc-texto mb-5">
                Unidades que sus propietarios ofrecen. La administración revisó cada anuncio; el
                trato se hace directamente con el contacto publicado.
              </p>
              <ul class="tc-pc-anuncios">
                @for (a of v.anuncios; track a.id) {
                  <li class="tc-tarjeta">
                    @if (a.fotos.length) {
                      <ul class="tc-pc-galeria" [attr.aria-label]="'Fotos de ' + a.titulo">
                        @for (f of a.fotos; track f.id) {
                          <li>
                            <img
                              [src]="urlFotoAnuncio(a.id, f.id)"
                              [alt]="f.descripcion"
                              loading="lazy"
                              decoding="async"
                              width="400"
                              height="300"
                            />
                          </li>
                        }
                      </ul>
                    }
                    <div class="tc-pc-anuncio-cuerpo">
                      <div class="flex flex-wrap items-start justify-between gap-2">
                        <h3 class="m-0 min-w-0 flex-1">{{ a.titulo }}</h3>
                        <span class="tc-pc-estado" [attr.data-tipo]="a.tipo">{{
                          a.tipo === 'ARRIENDO' ? 'Arriendo' : 'Venta'
                        }}</span>
                      </div>
                      <p class="tc-pc-precio">
                        {{ pesos(a.precio) }}
                        @if (a.tipo === 'ARRIENDO') {
                          <span>al mes</span>
                        }
                      </p>
                      <p class="tc-pc-caracteristicas">{{ caracteristicas(a) }}</p>
                      <p class="tc-pc-texto">{{ a.descripcion }}</p>
                      <div class="flex flex-wrap items-center gap-2">
                        <span class="tc-pc-contacto">{{ a.contactoNombre }}</span>
                        @if (a.telefono; as telefono) {
                          <a mat-stroked-button [href]="'tel:' + telefono">
                            <mat-icon aria-hidden="true">call</mat-icon> {{ telefono }}
                          </a>
                        }
                        @if (a.correo; as correo) {
                          <a mat-stroked-button [href]="'mailto:' + correo">
                            <mat-icon aria-hidden="true">mail</mat-icon> Escribir
                          </a>
                        }
                      </div>
                    </div>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.vacantes.length) {
          <section id="empleos" class="tc-pc-seccion" aria-labelledby="titulo-empleos">
            <div class="tc-pc-ancho">
              <h2 id="titulo-empleos" class="tc-pc-subtitulo">Trabaja con nosotros</h2>
              <ul class="tc-pc-vacantes">
                @for (vac of v.vacantes; track vac.id) {
                  <li class="tc-tarjeta">
                    <h3 class="m-0">{{ vac.cargo }}</h3>
                    <dl class="tc-pc-datos">
                      <div>
                        <dt>Contrato</dt>
                        <dd>{{ contrato(vac.tipoContrato) }}</dd>
                      </div>
                      @if (vac.salario) {
                        <div>
                          <dt>Salario</dt>
                          <dd>{{ pesos(vac.salario) }}</dd>
                        </div>
                      }
                      <div>
                        <dt>Recibimos hojas de vida hasta</dt>
                        <dd>{{ vac.cierra | date: 'longDate' }}</dd>
                      </div>
                    </dl>
                    <p class="tc-pc-texto">{{ vac.descripcion }}</p>
                    <p class="tc-pc-texto">
                      <strong>Cómo postularse:</strong> {{ vac.comoPostular }}
                    </p>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.licitaciones.length) {
          <section
            id="licitaciones"
            class="tc-pc-seccion tc-pc-alterna"
            aria-labelledby="titulo-licitaciones"
          >
            <div class="tc-pc-ancho">
              <h2 id="titulo-licitaciones" class="tc-pc-subtitulo">Licitaciones</h2>
              <p class="tc-pc-texto mb-5">
                El conjunto contrata por licitación: invita a proveedores registrados, las
                propuestas llegan selladas hasta el cierre y aquí se publica el resultado.
              </p>
              <ul class="tc-pc-vacantes">
                @for (l of v.licitaciones; track l.id) {
                  <li class="tc-tarjeta">
                    <div class="flex flex-wrap items-start justify-between gap-2">
                      <h3 class="m-0 min-w-0 flex-1">{{ l.titulo }}</h3>
                      <span class="tc-pc-estado" [attr.data-estado]="l.estado">{{
                        estadoLicitacion(l.estado)
                      }}</span>
                    </div>
                    <dl class="tc-pc-datos">
                      <div>
                        <dt>Categoría</dt>
                        <dd>{{ l.categoria }}</dd>
                      </div>
                      <div>
                        <dt>{{ l.estado === 'ABIERTA' ? 'Recibe propuestas hasta' : 'Cerró' }}</dt>
                        <dd>
                          {{ l.cierraEn | date: 'longDate' }}, {{ l.cierraEn | date: 'shortTime' }}
                        </dd>
                      </div>
                      @if (l.adjudicadaA) {
                        <div>
                          <dt>Adjudicada a</dt>
                          <dd>{{ l.adjudicadaA }}</dd>
                        </div>
                      }
                      @if (l.valorAdjudicado) {
                        <div>
                          <dt>Valor</dt>
                          <dd>
                            {{ pesos(l.valorAdjudicado) }}
                            @if (l.propuestasRecibidas) {
                              · {{ l.propuestasRecibidas }}
                              {{ l.propuestasRecibidas === 1 ? 'propuesta' : 'propuestas' }}
                            }
                          </dd>
                        </div>
                      }
                    </dl>
                    <p class="tc-pc-texto">{{ l.descripcion }}</p>
                    @if (l.motivoDesierta) {
                      <p class="tc-pc-texto"><strong>Desierta:</strong> {{ l.motivoDesierta }}</p>
                    }
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        <section class="tc-pc-seccion" aria-labelledby="titulo-proveedores">
          <div class="tc-pc-ancho tc-pc-llamado">
            <div>
              <h2 id="titulo-proveedores" class="tc-pc-subtitulo mb-2">¿Eres proveedor?</h2>
              <p class="tc-pc-texto">
                Regístrate con tu RUT. Si la administración aprueba el registro, puede invitarte a
                sus licitaciones.
              </p>
            </div>
            <a mat-flat-button [routerLink]="['/c', direccion(), 'proveedores']">
              Registrarme como proveedor
            </a>
          </div>
        </section>

        @if (v.documentos.length) {
          <section id="documentos" class="tc-pc-seccion" aria-labelledby="titulo-documentos">
            <div class="tc-pc-ancho">
              <h2 id="titulo-documentos" class="tc-pc-subtitulo">Documentos del conjunto</h2>
              <ul
                class="tc-pc-documentos m-0 grid list-none gap-3 p-0 sm:grid-cols-2 lg:grid-cols-3"
              >
                @for (d of v.documentos; track d.id) {
                  <li>
                    <a
                      class="flex min-h-14 items-center gap-3 px-4 py-3 [overflow-wrap:anywhere]"
                      [href]="urlDocumento(d.id)"
                      target="_blank"
                      rel="noopener"
                    >
                      <mat-icon aria-hidden="true" class="tc-pc-primario shrink-0"
                        >description</mat-icon
                      >
                      <span class="flex-1">{{ d.titulo }}</span>
                      <mat-icon aria-hidden="true" class="tc-secundario shrink-0"
                        >open_in_new</mat-icon
                      >
                    </a>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.correoContacto || v.telefonoContacto || v.horarioAtencion.length) {
          <section class="tc-pc-seccion tc-pc-alterna" aria-labelledby="titulo-contacto">
            <div class="tc-pc-ancho">
              <h2 id="titulo-contacto" class="tc-pc-subtitulo">Contacto de la administración</h2>
              @if (v.horarioAtencion.length) {
                <div class="mb-5">
                  <h3 class="tc-pc-h3 mb-2 mt-0 flex items-center gap-2">
                    <mat-icon aria-hidden="true">schedule</mat-icon> Horario de atención
                  </h3>
                  <ul class="m-0 ps-8 leading-relaxed">
                    @for (h of v.horarioAtencion; track h) {
                      <li>{{ h }}</li>
                    }
                  </ul>
                </div>
              }
              <div class="flex flex-wrap gap-3">
                @if (v.correoContacto; as correo) {
                  <a mat-flat-button [href]="'mailto:' + correo">
                    <mat-icon aria-hidden="true">mail</mat-icon> {{ correo }}
                  </a>
                }
                @if (v.telefonoContacto; as telefono) {
                  <a mat-stroked-button [href]="'tel:' + telefono">
                    <mat-icon aria-hidden="true">call</mat-icon> {{ telefono }}
                  </a>
                }
              </div>
            </div>
          </section>
        }
      }
    </main>

    <footer class="tc-pc-pie">
      <div class="tc-pc-ancho flex flex-wrap items-center justify-between gap-2">
        <span>Página publicada por la administración del conjunto.</span>
        <a routerLink="/">Hecha con tuCasa</a>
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
    .tc-pc-ancho {
      width: min(72rem, 100% - 2rem);
      margin-inline: auto;
    }
    .tc-pc-barra {
      position: sticky;
      top: 0;
      z-index: 2;
      padding-block: 0.5rem;
      background: color-mix(in srgb, var(--mat-sys-surface) 88%, transparent);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-pc-marca {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      min-width: 0;
      font: var(--mat-sys-title-large);
      color: var(--mat-sys-primary);
      overflow-wrap: anywhere;
    }
    .tc-pc-heroe {
      padding-block: clamp(2rem, 1.5rem + 4vw, 5rem);
      background:
        radial-gradient(
          60rem 30rem at 10% -10%,
          color-mix(in oklab, var(--mat-sys-primary) 16%, transparent),
          transparent
        ),
        var(--mat-sys-surface-container-low);
    }
    .tc-pc-logo {
      display: block;
      max-height: 6rem;
      max-width: min(16rem, 60%);
      margin-bottom: 1rem;
      object-fit: contain;
    }
    .tc-pc-titulo {
      margin: 0 0 0.75rem;
      font: var(--mat-sys-display-small);
      font-size: clamp(1.75rem, 1.3rem + 2.2vw, 3rem);
      line-height: 1.1;
      text-wrap: balance;
      overflow-wrap: anywhere;
    }
    .tc-pc-ubicacion {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.25rem 0.75rem;
      margin: 0 0 1rem;
      color: var(--mat-sys-on-surface-variant);
      a {
        color: var(--mat-sys-primary);
      }
    }
    .tc-pc-lema,
    .tc-pc-texto {
      max-width: 65ch;
      margin: 0;
      white-space: pre-line;
      text-wrap: pretty;
    }
    .tc-pc-lema {
      font: var(--mat-sys-body-large);
    }
    .tc-pc-con-portada {
      display: grid;
      align-content: end;
      min-height: clamp(18rem, 12rem + 22vw, 32rem);
      color: #fff;
      background:
        linear-gradient(to top, #000c, #0006 55%, #0002),
        var(--tc-portada) center / cover;
      .tc-pc-ubicacion,
      .tc-pc-ubicacion a {
        color: inherit;
      }
      .tc-pc-titulo {
        color: inherit;
        text-shadow: 0 1px 8px #0008;
      }
    }
    .tc-pc-seccion {
      padding-block: clamp(1.75rem, 1.25rem + 2.5vw, 3.5rem);
    }
    .tc-pc-alterna {
      background: var(--mat-sys-surface-container-low);
    }
    .tc-pc-subtitulo {
      margin: 0 0 1.25rem;
      font: var(--mat-sys-headline-small);
    }
    .tc-pc-fotos {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 16rem), 1fr));
      gap: 1rem;
      img {
        display: block;
        width: 100%;
        height: auto;
        aspect-ratio: 4 / 3;
        object-fit: cover;
        border-radius: var(--mat-sys-corner-medium);
        background: var(--mat-sys-surface-container);
      }
      figcaption {
        margin-top: 0.375rem;
        color: var(--mat-sys-on-surface-variant);
      }
    }
    .tc-pc-servicios {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 11rem), 1fr));
      gap: 1rem;
      li {
        display: grid;
        justify-items: center;
        align-content: start;
        gap: 0.625rem;
        padding: 1.25rem 0.75rem;
        text-align: center;
        text-wrap: balance;
        border-radius: var(--mat-sys-corner-large);
        background: var(--mat-sys-surface);
        overflow-wrap: anywhere;
      }
    }
    .tc-pc-icono-servicio {
      display: grid;
      place-items: center;
      width: 3.25rem;
      height: 3.25rem;
      border-radius: 50%;
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
      mat-icon {
        width: 1.75rem;
        height: 1.75rem;
        font-size: 1.75rem;
      }
    }
    .tc-pc-documentos a {
      color: inherit;
      text-decoration: none;
      &:hover {
        background: var(--mat-sys-surface-container);
      }
    }
    .tc-pc-tarjeta,
    .tc-pc-documentos a {
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-large);
    }
    .tc-pc-primario {
      color: var(--mat-sys-primary);
    }
    .tc-pc-h3 {
      font: var(--mat-sys-title-medium);
    }
    .tc-pc-vacantes {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
      gap: 1rem;
      > li {
        display: grid;
        align-content: start;
        gap: 0.75rem;
        padding: 1.25rem;
      }
      h3 {
        font: var(--mat-sys-title-medium);
      }
    }
    .tc-pc-datos {
      display: grid;
      gap: 0.5rem;
      margin: 0;
      dt {
        font: var(--mat-sys-label-medium);
        color: var(--mat-sys-on-surface-variant);
      }
      dd {
        margin: 0;
        font-variant-numeric: tabular-nums;
      }
    }
    .tc-pc-estado {
      flex: none;
      padding: 0.125rem 0.625rem;
      border-radius: 999px;
      font: var(--mat-sys-label-medium);
      background: var(--mat-sys-surface-container-high);
      &[data-estado='ABIERTA'] {
        background: var(--mat-sys-primary-container);
        color: var(--mat-sys-on-primary-container);
      }
      &[data-estado='ADJUDICADA'] {
        background: var(--mat-sys-tertiary-container);
        color: var(--mat-sys-on-tertiary-container);
      }
    }
    .tc-pc-anuncios {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
      gap: 1rem;
      > li {
        display: grid;
        align-content: start;
        overflow: hidden;
        padding: 0;
      }
      h3 {
        font: var(--mat-sys-title-medium);
        overflow-wrap: anywhere;
      }
    }
    .tc-pc-galeria {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      grid-auto-flow: column;
      grid-auto-columns: 100%;
      overflow-x: auto;
      scroll-snap-type: x mandatory;
      overscroll-behavior-x: contain;
      li {
        scroll-snap-align: start;
      }
      img {
        display: block;
        width: 100%;
        height: auto;
        aspect-ratio: 4 / 3;
        object-fit: cover;
        background: var(--mat-sys-surface-container);
      }
    }
    .tc-pc-anuncio-cuerpo {
      display: grid;
      gap: 0.75rem;
      padding: 1.25rem;
      min-width: 0;
    }
    .tc-pc-precio {
      margin: 0;
      font: var(--mat-sys-title-large);
      font-variant-numeric: tabular-nums;
      span {
        font: var(--mat-sys-body-medium);
        color: var(--mat-sys-on-surface-variant);
      }
    }
    .tc-pc-caracteristicas,
    .tc-pc-contacto {
      margin: 0;
      color: var(--mat-sys-on-surface-variant);
    }
    .tc-pc-estado[data-tipo='ARRIENDO'] {
      background: var(--mat-sys-primary-container);
      color: var(--mat-sys-on-primary-container);
    }
    .tc-pc-estado[data-tipo='VENTA'] {
      background: var(--mat-sys-tertiary-container);
      color: var(--mat-sys-on-tertiary-container);
    }
    .tc-pc-ofrecidos {
      margin: 0.5rem 0 0;
      padding-inline-start: 1.25rem;
      font-variant-numeric: tabular-nums;
    }
    .tc-pc-llamado {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 1rem 2rem;
    }
    .tc-pc-pie {
      padding-block: 1.5rem 2.5rem;
      border-top: 1px solid var(--mat-sys-outline-variant);
      color: var(--mat-sys-on-surface-variant);
      a {
        color: var(--mat-sys-primary);
      }
    }
  `,
})
export class PaginaConjunto implements OnInit {
  protected readonly api = inject(PublicoApi);
  private readonly titulo = inject(Title);
  private readonly pintarNavegador = colorDelNavegador();

  /** Dirección web del conjunto (parámetro de la ruta). */
  readonly direccion = input.required<string>();

  protected readonly pesos = pesos;
  protected readonly vitrina = signal<VitrinaPublica | null>(null);
  protected readonly cargando = signal(true);
  protected readonly inexistente = signal(false);
  protected readonly error = signal<string | null>(null);
  /** Zonas y celdas que se alquilan a externos (sin oferta, la sección no aparece). */
  protected readonly oferta = signal<OfertaExterna | null>(null);
  protected readonly ofreceReservas = computed(() => {
    const o = this.oferta();
    return o !== null && (o.zonas.length > 0 || o.celdas.length > 0);
  });

  protected readonly enlaceMapa = computed(() => {
    const v = this.vitrina();
    if (!v?.direccion) return '';
    const consulta = encodeURIComponent(`${v.direccion}, ${v.ciudad}`);
    return `https://www.google.com/maps/search/?api=1&query=${consulta}`;
  });

  async ngOnInit(): Promise<void> {
    try {
      const v = await this.api.conjunto(this.direccion());
      this.vitrina.set(v);
      this.pintarNavegador(v.colorPrincipal);
      this.titulo.setTitle(`${v.nombre} · ${v.ciudad}`);
      void this.cargarOferta();
    } catch (e) {
      if (noExiste(e)) this.inexistente.set(true);
      else this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  private async cargarOferta(): Promise<void> {
    try {
      this.oferta.set(await this.api.ofertaExterna(this.direccion()));
    } catch {
      // Sin la oferta la página sigue completa: solo no muestra la sección de reservas.
      this.oferta.set(null);
    }
  }

  protected nombresOferta(zonas: number, celdas: number): string {
    const partes: string[] = [];
    if (zonas) partes.push(zonas === 1 ? 'nuestra zona común' : 'nuestras zonas comunes');
    if (celdas) partes.push('un parqueadero por días');
    return partes.join(' o ');
  }

  protected icono(servicio: string): string {
    return iconoServicio(servicio);
  }

  protected urlDocumento(documentoId: string): string {
    return this.api.urlDocumento(this.direccion(), documentoId);
  }

  protected urlFoto(fotoId: string): string {
    return this.api.urlFoto(this.direccion(), fotoId);
  }

  protected urlFotoAnuncio(anuncioId: string, fotoId: string): string {
    return this.api.urlFotoAnuncio(this.direccion(), anuncioId, fotoId);
  }

  /** «Apartamento · 3 habitaciones · 2 baños · 78,5 m²»: solo lo que el anuncio trae. */
  protected caracteristicas(a: AnuncioPublico): string {
    const partes = [TIPOS_UNIDAD[a.tipoUnidad]];
    if (a.habitaciones != null) {
      partes.push(`${a.habitaciones} ${a.habitaciones === 1 ? 'habitación' : 'habitaciones'}`);
    }
    if (a.banos != null) partes.push(`${a.banos} ${a.banos === 1 ? 'baño' : 'baños'}`);
    if (a.parqueaderos != null) {
      partes.push(`${a.parqueaderos} ${a.parqueaderos === 1 ? 'parqueadero' : 'parqueaderos'}`);
    }
    if (a.areaM2 != null) partes.push(`${a.areaM2.toLocaleString('es-CO')} m²`);
    return partes.join(' · ');
  }

  protected estadoLicitacion(estado: EstadoLicitacionPublica): string {
    return ESTADOS_LICITACION[estado];
  }

  protected contrato(tipo: TipoContrato): string {
    return CONTRATOS[tipo];
  }
}
