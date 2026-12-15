import { DatePipe } from '@angular/common';
import {
  afterNextRender,
  ChangeDetectionStrategy,
  Component,
  computed,
  DestroyRef,
  type ElementRef,
  inject,
  input,
  OnInit,
  signal,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { MarcaVersion } from '../../../../src/app/core/version/marca-version';
import { fotoDePortada } from '../../../../src/app/shared/foto-portada';
import { pesos } from '../../../../src/app/shared/formato';
import { enlaceWhatsapp, whatsappLegible } from '../../../../src/app/shared/whatsapp';
import { iconoServicio } from './iconos-servicio';
import { MarcaConjunto } from './marca-conjunto';
import { mensajeDeError, noExiste, PublicoApi } from './publico-api';
import { colorDelNavegador, HOST_TEMA_CONJUNTO } from './tema-conjunto';
import type {
  AnuncioPublico,
  EstadoLicitacionPublica,
  OfertaExterna,
  TipoContrato,
  VitrinaPublica,
} from './tipos';

interface FotoVisor {
  readonly url: string;
  readonly descripcion: string;
}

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
    <header class="tc-pub-barra">
      <div class="tc-pub-ancho flex items-center justify-between gap-3">
        <span class="tc-pc-marca">
          <tc-marca-conjunto [vitrina]="vitrina()" [direccion]="direccion()" />
        </span>
        @if (vitrina(); as v) {
          <nav class="flex flex-wrap justify-end gap-0.5" aria-label="Secciones">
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
          <div class="tc-pub-ancho">
            <h1 class="tc-pc-titulo">Esta página no está disponible</h1>
            <p class="tc-pc-lema mb-6">
              El conjunto no tiene una página pública con esta dirección o la retiró.
            </p>
            <a mat-flat-button routerLink="/">Conoce tuCasa</a>
          </div>
        </section>
      } @else if (error()) {
        <section class="tc-pc-seccion">
          <div class="tc-pub-ancho">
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
          <div class="tc-pub-ancho tc-pc-heroe-rejilla" [class.tc-con-portada]="v.fotos.length > 0">
            <div>
              @if (v.logoVersion) {
                <div class="tc-pc-logo-marco">
                  <img
                    class="tc-pc-logo"
                    [src]="api.urlLogo(direccion(), v.logoVersion)"
                    [alt]="'Logo de ' + v.nombre"
                  />
                </div>
              }
              <h1 id="titulo-conjunto" class="tc-pc-titulo">{{ v.nombre }}</h1>
              @if (v.lema) {
                <p class="tc-pc-eslogan">{{ v.lema }}</p>
              }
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
              @if (v.anioConstruccion || v.totalViviendas) {
                <ul class="tc-pc-cifras" aria-label="Datos del conjunto">
                  @if (v.anioConstruccion) {
                    <li>
                      <mat-icon aria-hidden="true">calendar_month</mat-icon>
                      Construido en {{ v.anioConstruccion }}
                    </li>
                  }
                  @if (v.totalViviendas) {
                    <li>
                      <mat-icon aria-hidden="true">apartment</mat-icon>
                      {{ cifra(v.totalViviendas) }}
                      {{ v.totalViviendas === 1 ? 'vivienda' : 'viviendas' }}
                    </li>
                  }
                </ul>
              }
              <p class="tc-pc-lema">{{ v.descripcion }}</p>
              <div class="mt-6 flex flex-wrap items-center gap-3">
                @if (ofreceReservas()) {
                  <a mat-flat-button class="tc-pc-cta-claro" [routerLink]="['/c', direccion(), 'reservas']">
                    <mat-icon aria-hidden="true">event_available</mat-icon>
                    Reservar espacios
                  </a>
                }
                @if (v.anuncios.length) {
                  <a mat-stroked-button class="tc-pc-cta-borde" href="#arriendos">
                    <mat-icon aria-hidden="true">real_estate_agent</mat-icon>
                    Inmuebles disponibles
                  </a>
                }
                @if (enlaceWhatsapp(); as whatsapp) {
                  <a
                    mat-stroked-button
                    class="tc-pc-cta-borde"
                    [href]="whatsapp"
                    target="_blank"
                    rel="noopener"
                  >
                    <mat-icon aria-hidden="true">chat</mat-icon>
                    Escribir por WhatsApp
                  </a>
                }
                @if (tieneContacto()) {
                  <a mat-stroked-button class="tc-pc-cta-borde" href="#contacto">
                    <mat-icon aria-hidden="true">mail</mat-icon>
                    Contacto
                  </a>
                }
              </div>
            </div>

            @if (portada(); as foto) {
              <button
                type="button"
                class="tc-pc-portada"
                aria-label="Ampliar galería de fotos del conjunto"
                (click)="abrirFotosConjunto(foto.indice)"
              >
                <img
                  [src]="urlFoto(foto.id)"
                  alt=""
                  width="640"
                  height="480"
                  fetchpriority="high"
                />
                <span class="tc-pub-badge-foto">
                  <mat-icon aria-hidden="true">photo_library</mat-icon>
                  {{ v.fotos.length }} {{ v.fotos.length === 1 ? 'foto' : 'fotos' }}
                </span>
              </button>
            }
          </div>
        </section>

        @if (v.fotos.length) {
          <section class="tc-pc-seccion" aria-labelledby="titulo-fotos">
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Galería</p>
              <h2 id="titulo-fotos" class="tc-pc-subtitulo">Fotos</h2>
              <ul class="tc-pc-fotos">
                @for (f of v.fotos; track f.id; let i = $index) {
                  <li class="tc-pc-foto-item">
                    <button
                      type="button"
                      class="tc-pc-foto-boton"
                      [attr.aria-label]="'Ampliar foto: ' + f.descripcion"
                      (click)="abrirFotosConjunto(i)"
                    >
                      <figure class="m-0">
                        <span class="tc-pc-foto-marco">
                          <img
                            [src]="urlFoto(f.id)"
                            [alt]="f.descripcion"
                            loading="lazy"
                            decoding="async"
                            width="400"
                            height="300"
                          />
                        </span>
                        <figcaption>{{ f.descripcion }}</figcaption>
                      </figure>
                    </button>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.servicios.length) {
          <section class="tc-pc-seccion tc-pub-alterna" aria-labelledby="titulo-servicios">
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Zonas y comodidades</p>
              <h2 id="titulo-servicios" class="tc-pc-subtitulo">Lo que ofrece el conjunto</h2>
              <ul class="tc-pc-servicios">
                @for (s of v.servicios; track s) {
                  <li>
                    <span class="tc-pc-icono-servicio" aria-hidden="true">
                      <mat-icon>{{ icono(s) }}</mat-icon>
                    </span>
                    <span class="font-medium">{{ s }}</span>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.sector) {
          <section id="sector" class="tc-pc-seccion" aria-labelledby="titulo-sector">
            <div class="tc-pub-ancho grid items-start gap-x-12 gap-y-6 md:grid-cols-2">
              <div>
                <p class="tc-eyebrow">Entorno</p>
                <h2 id="titulo-sector" class="tc-pc-subtitulo">Ubicación y sector</h2>
                <p class="m-0 max-w-[65ch] whitespace-pre-line leading-relaxed [text-wrap:pretty]">
                  {{ v.sector }}
                </p>
              </div>
              <div
                class="tc-tarjeta grid justify-items-start gap-3 p-6 [overflow-wrap:anywhere]"
              >
                <span class="tc-pc-icono-servicio" aria-hidden="true">
                  <mat-icon>location_on</mat-icon>
                </span>
                <p class="m-0">
                  @if (v.direccion) {
                    <strong>{{ v.direccion }}</strong><br />
                  }
                  <span class="tc-secundario">{{ v.ciudad }}</span>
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
            <section class="tc-pc-seccion tc-pub-banda" aria-labelledby="titulo-reservas">
              <div class="tc-pub-ancho tc-pc-llamado">
                <div>
                  <p class="tc-eyebrow">Disponible para visitantes</p>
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
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Inmuebles verificados</p>
              <h2 id="titulo-arriendos" class="tc-pc-subtitulo">Arriendos y ventas</h2>
              <p class="tc-pc-texto mb-6">
                Unidades que sus propietarios ofrecen. La administración revisó cada anuncio; el
                trato se hace directamente con el contacto publicado.
              </p>
              <ul class="tc-pc-anuncios">
                @for (a of v.anuncios; track a.id) {
                  <li class="tc-tarjeta">
                    @if (a.fotos.length) {
                      <div class="relative">
                        <ul class="tc-pub-galeria" [attr.aria-label]="'Fotos de ' + a.titulo">
                          @for (f of a.fotos; track f.id; let fi = $index) {
                            <li>
                              <button
                                type="button"
                                class="tc-pc-galeria-btn"
                                [attr.aria-label]="'Ampliar foto: ' + f.descripcion"
                                (click)="abrirFotosAnuncio(a, fi)"
                              >
                                <img
                                  [src]="urlFotoAnuncio(a.id, f.id)"
                                  [alt]="f.descripcion"
                                  loading="lazy"
                                  decoding="async"
                                  width="400"
                                  height="300"
                                />
                              </button>
                            </li>
                          }
                        </ul>
                        @if (a.fotos.length > 1) {
                          <span class="tc-pub-badge-foto" aria-hidden="true">
                            {{ a.fotos.length }} fotos
                          </span>
                        }
                      </div>
                    }
                    <div class="tc-pc-anuncio-cuerpo">
                      <div class="flex flex-wrap items-start justify-between gap-2">
                        <h3 class="m-0 min-w-0 flex-1">{{ a.titulo }}</h3>
                        <span class="tc-pub-estado" [attr.data-tipo]="a.tipo">{{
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
                      <div class="tc-pc-anuncio-pie">
                        <span class="tc-pc-contacto">{{ a.contactoNombre }}</span>
                        <div class="flex flex-wrap gap-2">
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
                    </div>
                  </li>
                }
              </ul>
            </div>
          </section>
        }

        @if (v.vacantes.length) {
          <section id="empleos" class="tc-pc-seccion tc-pub-alterna" aria-labelledby="titulo-empleos">
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Convocatorias abiertas</p>
              <h2 id="titulo-empleos" class="tc-pc-subtitulo">Trabaja con nosotros</h2>
              <ul class="tc-pc-vacantes">
                @for (vac of v.vacantes; track vac.id) {
                  <li class="tc-tarjeta">
                    <h3 class="m-0">{{ vac.cargo }}</h3>
                    <dl class="tc-pub-datos">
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
            class="tc-pc-seccion"
            aria-labelledby="titulo-licitaciones"
          >
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Contratación transparente</p>
              <h2 id="titulo-licitaciones" class="tc-pc-subtitulo">Licitaciones</h2>
              <p class="tc-pc-texto mb-6">
                El conjunto contrata por licitación: invita a proveedores registrados, las
                propuestas llegan selladas hasta el cierre y aquí se publica el resultado.
              </p>
              <ul class="tc-pc-vacantes">
                @for (l of v.licitaciones; track l.id) {
                  <li class="tc-tarjeta">
                    <div class="flex flex-wrap items-start justify-between gap-2">
                      <h3 class="m-0 min-w-0 flex-1">{{ l.titulo }}</h3>
                      <span class="tc-pub-estado" [attr.data-estado]="l.estado">{{
                        estadoLicitacion(l.estado)
                      }}</span>
                    </div>
                    <dl class="tc-pub-datos">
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

        <section class="tc-pc-seccion tc-pub-banda" aria-labelledby="titulo-proveedores">
          <div class="tc-pub-ancho tc-pc-llamado">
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
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Consulta pública</p>
              <h2 id="titulo-documentos" class="tc-pc-subtitulo">Documentos del conjunto</h2>
              <ul
                class="tc-pc-documentos m-0 grid list-none gap-3 p-0 sm:grid-cols-2 lg:grid-cols-3"
              >
                @for (d of v.documentos; track d.id) {
                  <li>
                    <a
                      class="flex min-h-16 items-center gap-3 px-4 py-3.5 [overflow-wrap:anywhere]"
                      [href]="urlDocumento(d.id)"
                      target="_blank"
                      rel="noopener"
                    >
                      <span class="tc-pc-doc-icono" aria-hidden="true">
                        <mat-icon>description</mat-icon>
                      </span>
                      <span class="flex-1 font-medium">{{ d.titulo }}</span>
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

        @if (tieneContacto()) {
          <section id="contacto" class="tc-pc-seccion tc-pub-alterna" aria-labelledby="titulo-contacto">
            <div class="tc-pub-ancho">
              <p class="tc-eyebrow">Atención al público</p>
              <h2 id="titulo-contacto" class="tc-pc-subtitulo">Contacto de la administración</h2>
              <div class="grid items-start gap-6 md:grid-cols-2">
                @if (v.horarioAtencion.length) {
                  <div class="tc-tarjeta p-5">
                    <h3 class="tc-pc-h3 mb-3 mt-0 flex items-center gap-2">
                      <mat-icon aria-hidden="true" class="tc-pc-primario">schedule</mat-icon>
                      Horario de atención
                    </h3>
                    <ul class="m-0 ps-6 leading-relaxed">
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
                  @if (enlaceWhatsapp(); as whatsapp) {
                    <a
                      mat-stroked-button
                      [href]="whatsapp"
                      target="_blank"
                      rel="noopener"
                      [attr.aria-label]="'WhatsApp ' + whatsappLegible(v.whatsappContacto)"
                    >
                      <mat-icon aria-hidden="true">chat</mat-icon>
                      WhatsApp {{ whatsappLegible(v.whatsappContacto) }}
                    </a>
                  }
                </div>
              </div>
            </div>
          </section>
        }
      }
    </main>

    <footer class="tc-pub-pie">
      <div class="tc-pub-ancho flex flex-wrap items-center justify-between gap-2">
        <span>Página publicada por la administración del conjunto.</span>
        <a routerLink="/">Hecha con tuCasa</a>
      </div>
    </footer>
    <tc-marca-version />

    <dialog
      #visor
      class="tc-lightbox"
      [attr.closedby]="'any'"
      aria-label="Visor de fotos"
    >
      @if (fotoActiva(); as activa) {
        <div class="tc-lightbox-marco">
          <div class="tc-lightbox-barra">
            <span class="text-sm font-medium">
              Foto {{ indiceVisor() + 1 }} de {{ fotosVisor().length }}
            </span>
            <button
              type="button"
              class="tc-lightbox-btn"
              aria-label="Cerrar visor"
              (click)="cerrarVisor()"
            >
              <mat-icon aria-hidden="true">close</mat-icon>
              <span>Cerrar</span>
            </button>
          </div>
          <div class="tc-lightbox-imagen">
            <img [src]="activa.url" [alt]="activa.descripcion" />
          </div>
          <div class="tc-lightbox-pie">
            <span>{{ activa.descripcion }}</span>
            @if (fotosVisor().length > 1) {
              <div class="flex items-center gap-2">
                <button
                  type="button"
                  class="tc-lightbox-btn"
                  aria-label="Foto anterior"
                  (click)="moverVisor(-1)"
                >
                  <mat-icon aria-hidden="true">chevron_left</mat-icon>
                </button>
                <button
                  type="button"
                  class="tc-lightbox-btn"
                  aria-label="Foto siguiente"
                  (click)="moverVisor(1)"
                >
                  <mat-icon aria-hidden="true">chevron_right</mat-icon>
                </button>
              </div>
            }
          </div>
        </div>
      }
    </dialog>
  `,
  styles: `
    :host { display: block; min-height: 100dvh; background: var(--mat-sys-surface); color: var(--mat-sys-on-surface); }
    .tc-pc-marca { display: inline-flex; align-items: center; gap: 0.625rem; min-width: 0; font: var(--mat-sys-title-large); font-weight: 700; letter-spacing: -0.02em; color: var(--mat-sys-on-surface); overflow-wrap: anywhere; }
    .tc-pc-heroe {
      padding-block: clamp(2.75rem, 2rem + 4.5vw, 5.25rem);
      color: #f6f4ee;
      background:
        radial-gradient(50rem 26rem at 8% 0%, color-mix(in oklab, var(--mat-sys-primary) 34%, transparent), transparent 64%),
        linear-gradient(135deg, color-mix(in oklab, var(--mat-sys-primary) 42%, #0c1410) 0%, color-mix(in oklab, var(--mat-sys-primary) 26%, #0b120e) 100%);
      .tc-pc-titulo { color: #ffffff; }
      .tc-pc-lema { color: #dce8e1; }
    }
    /* Imagen de portada del conjunto: reemplaza el degradado, con un velo oscuro para leer. */
    .tc-pc-heroe.tc-pc-con-portada {
      background:
        linear-gradient(to top, #000c, #0008 55%, #0004),
        var(--tc-portada) center / cover;
      .tc-pc-titulo { text-shadow: 0 1px 8px #0008; }
    }
    .tc-pc-heroe-rejilla { display: grid; gap: 2rem; align-items: center; &.tc-con-portada { @media (min-width: 900px) { grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr); } } }
    .tc-pc-logo-marco { display: inline-flex; margin-bottom: 1rem; padding: 0.5rem 0.75rem; border: 1px solid rgba(255, 255, 255, 0.2); border-radius: var(--tc-radio-m); background: #fff; box-shadow: 0 8px 20px rgba(0, 0, 0, 0.25); }
    .tc-pc-logo { display: block; max-height: 4.5rem; max-width: min(14rem, 55vw); object-fit: contain; }
    .tc-pc-titulo { margin: 0 0 0.75rem; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: clamp(2rem, 1.4rem + 2.4vw, 3.35rem); font-weight: 600; line-height: 1.06; letter-spacing: -0.025em; text-wrap: balance; overflow-wrap: anywhere; }
    .tc-pc-ubicacion { display: flex; flex-wrap: wrap; align-items: center; gap: 0.25rem 0.625rem; margin: 0 0 1.125rem; color: #dbe7e0; mat-icon { color: #a7e4c2; } a { color: #ffffff; font-weight: 600; text-decoration-color: rgba(255, 255, 255, 0.6); } }
    .tc-pc-lema, .tc-pc-texto { max-width: 64ch; margin: 0; white-space: pre-line; text-wrap: pretty; }
    .tc-pc-lema { font: var(--mat-sys-body-large); color: var(--mat-sys-on-surface-variant); }
    .tc-pc-cta-claro { --mat-button-filled-container-color: #ffffff; --mat-button-filled-label-text-color: #0e2418; }
    .tc-pc-cta-borde { --mat-button-outlined-label-text-color: #f4f8f5; --mat-button-outlined-outline-color: rgba(244, 248, 245, 0.55); }
    .tc-pc-portada {
      position: relative; display: block; width: 100%; padding: 0; border: 1px solid rgba(255, 255, 255, 0.22);
      border-radius: 22px; overflow: hidden; background: #0f1713; box-shadow: 0 24px 48px -12px rgba(0, 0, 0, 0.5); cursor: pointer;
      img { display: block; width: 100%; height: auto; aspect-ratio: 4 / 3; object-fit: cover; transition: transform var(--tc-duracion-media) var(--tc-curva); }
      &:hover img { @media (prefers-reduced-motion: no-preference) { transform: scale(1.03); } }
      &:focus-visible { outline: 3px solid #ffffff; outline-offset: 3px; }
    }
    .tc-pc-seccion { padding-block: clamp(2.25rem, 1.6rem + 3vw, 4.25rem); }
    .tc-pc-subtitulo { margin: 0 0 1.25rem; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: clamp(1.55rem, 1.25rem + 1.1vw, 2.15rem); font-weight: 600; letter-spacing: -0.02em; }
    .tc-pc-fotos { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 16rem), 1fr)); gap: 1.125rem; }
    .tc-pc-foto-item { display: flex; }
    .tc-pc-foto-boton {
      display: block; width: 100%; padding: 0; border: 0; background: transparent; color: inherit; text-align: start; font: inherit; cursor: pointer;
      &:focus-visible { outline: 3px solid var(--mat-sys-primary); outline-offset: 3px; border-radius: var(--tc-radio-m); }
      &:hover img { @media (prefers-reduced-motion: no-preference) { transform: scale(1.03); } }
    }
    .tc-pc-foto-marco {
      display: block; overflow: hidden; border-radius: var(--tc-radio-m); border: 1px solid var(--mat-sys-outline-variant); background: var(--mat-sys-surface-container);
      img { display: block; width: 100%; height: auto; aspect-ratio: 4 / 3; object-fit: cover; transition: transform var(--tc-duracion-media) var(--tc-curva); }
    }
    .tc-pc-fotos figcaption { margin-top: 0.5rem; font: var(--mat-sys-body-medium); color: var(--mat-sys-on-surface-variant); }
    .tc-pc-servicios {
      list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 11.5rem), 1fr)); gap: 1rem;
      li { display: grid; justify-items: center; align-content: start; gap: 0.75rem; padding: 1.375rem 0.875rem; text-align: center; text-wrap: balance; border: 1px solid var(--mat-sys-outline-variant); border-radius: var(--tc-radio-l); background: var(--mat-sys-surface-container-lowest); box-shadow: var(--tc-sombra-1); overflow-wrap: anywhere; }
    }
    .tc-pc-icono-servicio, .tc-pc-doc-icono { display: grid; place-items: center; flex: none; background: var(--mat-sys-secondary-container); color: var(--mat-sys-on-secondary-container); }
    .tc-pc-icono-servicio { width: 3.25rem; height: 3.25rem; border-radius: 50%; mat-icon { width: 1.65rem; height: 1.65rem; font-size: 1.65rem; } }
    .tc-pc-doc-icono { width: 2.5rem; height: 2.5rem; border-radius: var(--tc-radio-s); }
    .tc-pc-documentos a {
      border: 1px solid var(--mat-sys-outline-variant); border-radius: var(--tc-radio-l); background: var(--mat-sys-surface-container-lowest); box-shadow: var(--tc-sombra-1); color: inherit; text-decoration: none;
      &:hover { border-color: var(--mat-sys-primary); box-shadow: var(--tc-sombra-2); }
    }
    .tc-pc-primario { color: var(--mat-sys-primary); }
    .tc-pc-h3 { font: var(--mat-sys-title-medium); font-weight: 700; }
    .tc-pc-vacantes, .tc-pc-anuncios {
      list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr)); gap: 1.125rem;
      h3 { font: var(--mat-sys-title-medium); font-weight: 700; overflow-wrap: anywhere; }
    }
    .tc-pc-vacantes > li { display: grid; align-content: start; gap: 0.75rem; padding: 1.375rem; border-radius: var(--tc-radio-l); }
    .tc-pc-anuncios > li { display: grid; align-content: start; overflow: hidden; padding: 0; border-radius: var(--tc-radio-l); }
    .tc-pc-galeria-btn { display: block; width: 100%; padding: 0; border: 0; background: transparent; cursor: pointer; }
    .tc-pc-anuncio-cuerpo { display: grid; gap: 0.75rem; padding: 1.375rem; min-width: 0; }
    .tc-pc-precio { margin: 0; font: var(--mat-sys-title-large); font-weight: 700; color: var(--mat-sys-primary); font-variant-numeric: tabular-nums; span { font: var(--mat-sys-body-medium); font-weight: 400; color: var(--mat-sys-on-surface-variant); } }
    .tc-pc-caracteristicas, .tc-pc-contacto { margin: 0; color: var(--mat-sys-on-surface-variant); }
    .tc-pc-anuncio-pie { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.75rem; margin-top: 0.25rem; padding-top: 0.75rem; border-top: 1px solid var(--mat-sys-outline-variant); }
    .tc-pc-ofrecidos { margin: 0.625rem 0 0; padding-inline-start: 1.25rem; font-variant-numeric: tabular-nums; }
    .tc-pc-llamado { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1.25rem 2rem; }
  `,
})
export class PaginaConjunto implements OnInit {
  protected readonly api = inject(PublicoApi);
  private readonly titulo = inject(Title);
  private readonly pintarNavegador = colorDelNavegador();
  private readonly visor = viewChild<ElementRef<HTMLDialogElement>>('visor');

  /** Dirección web del conjunto (parámetro de la ruta). */
  readonly direccion = input.required<string>();

  protected readonly pesos = pesos;
  protected readonly vitrina = signal<VitrinaPublica | null>(null);
  protected readonly cargando = signal(true);
  protected readonly inexistente = signal(false);
  protected readonly error = signal<string | null>(null);
  /** Zonas y celdas que se alquilan a externos (sin oferta, la sección no aparece). */
  protected readonly oferta = signal<OfertaExterna | null>(null);
  protected readonly fotosVisor = signal<readonly FotoVisor[]>([]);
  protected readonly indiceVisor = signal(0);
  protected readonly fotoActiva = computed(() => this.fotosVisor()[this.indiceVisor()] ?? null);
  protected readonly ofreceReservas = computed(() => {
    const o = this.oferta();
    return o !== null && (o.zonas.length > 0 || o.celdas.length > 0);
  });

  /** Foto de portada del encabezado (la que eligió la administración o la primera). */
  protected readonly portada = computed(() => {
    const v = this.vitrina();
    const id = v ? fotoDePortada(v) : null;
    return v && id ? { id, indice: v.fotos.findIndex((f) => f.id === id) } : null;
  });

  protected readonly tieneContacto = computed(() => {
    const v = this.vitrina();
    return !!v && !!(v.correoContacto || v.telefonoContacto || v.whatsappContacto || v.horarioAtencion.length);
  });

  /** Chat de WhatsApp con la administración, con un saludo ya escrito. */
  protected readonly enlaceWhatsapp = computed(() => {
    const v = this.vitrina();
    return v
      ? enlaceWhatsapp(
          v.whatsappContacto,
          `Hola, vi la página de ${v.nombre} y quiero más información.`,
        )
      : null;
  });

  protected readonly whatsappLegible = whatsappLegible;

  protected readonly enlaceMapa = computed(() => {
    const v = this.vitrina();
    if (!v?.direccion) return '';
    const consulta = encodeURIComponent(`${v.direccion}, ${v.ciudad}`);
    return `https://www.google.com/maps/search/?api=1&query=${consulta}`;
  });

  constructor() {
    const destruccion = inject(DestroyRef);
    afterNextRender(() => {
      const dialog = this.visor()?.nativeElement;
      if (!dialog) return;
      const alTecla = (evento: KeyboardEvent): void => {
        if (evento.key === 'ArrowLeft') {
          evento.preventDefault();
          this.moverVisor(-1);
        } else if (evento.key === 'ArrowRight') {
          evento.preventDefault();
          this.moverVisor(1);
        }
      };
      dialog.addEventListener('keydown', alTecla);
      destruccion.onDestroy(() => dialog.removeEventListener('keydown', alTecla));
      // Respaldo de cierre por clic en el fondo para navegadores sin `<dialog closedby>`.
      if (!('closedBy' in HTMLDialogElement.prototype)) {
        const alClic = (evento: MouseEvent): void => {
          if (evento.target !== dialog) return;
          const rect = dialog.getBoundingClientRect();
          const dentro =
            rect.top <= evento.clientY &&
            evento.clientY <= rect.top + rect.height &&
            rect.left <= evento.clientX &&
            evento.clientX <= rect.left + rect.width;
          if (!dentro) dialog.close();
        };
        dialog.addEventListener('click', alClic);
        destruccion.onDestroy(() => dialog.removeEventListener('click', alClic));
      }
    });
  }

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

  protected abrirFotosConjunto(indice: number): void {
    const fotos = this.vitrina()?.fotos ?? [];
    this.abrirVisor(
      fotos.map((f) => ({ url: this.urlFoto(f.id), descripcion: f.descripcion })),
      indice,
    );
  }

  protected abrirFotosAnuncio(anuncio: AnuncioPublico, indice: number): void {
    this.abrirVisor(
      anuncio.fotos.map((f) => ({
        url: this.urlFotoAnuncio(anuncio.id, f.id),
        descripcion: f.descripcion,
      })),
      indice,
    );
  }

  private abrirVisor(fotos: readonly FotoVisor[], indice: number): void {
    if (!fotos.length) return;
    this.fotosVisor.set(fotos);
    this.indiceVisor.set(Math.max(0, Math.min(indice, fotos.length - 1)));
    const dialog = this.visor()?.nativeElement;
    if (dialog && !dialog.open) dialog.showModal();
  }

  protected cerrarVisor(): void {
    this.visor()?.nativeElement.close();
  }

  protected moverVisor(delta: number): void {
    const total = this.fotosVisor().length;
    if (total <= 1) return;
    this.indiceVisor.update((i) => (i + delta + total) % total);
  }

  protected nombresOferta(zonas: number, celdas: number): string {
    const partes: string[] = [];
    if (zonas) partes.push(zonas === 1 ? 'nuestra zona común' : 'nuestras zonas comunes');
    if (celdas) partes.push('un parqueadero por días');
    return partes.join(' o ');
  }

  protected cifra(valor: number): string {
    return valor.toLocaleString('es-CO');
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
