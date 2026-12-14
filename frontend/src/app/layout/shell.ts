import { BreakpointObserver } from '@angular/cdk/layout';
import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  type ElementRef,
  inject,
  Injector,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatDividerModule } from '@angular/material/divider';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatMenuModule } from '@angular/material/menu';
import { MatSelectModule } from '@angular/material/select';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map, skip } from 'rxjs';
import { SesionService } from '../core/sesion/sesion.service';
import { ComercioService } from '../core/sesion/comercio.service';
import { VigilanciaService } from '../core/sesion/vigilancia.service';
import { type PreferenciaTema, PREFERENCIAS_TEMA, TemaService } from '../core/tema/tema.service';
import { ajustarAlturaDeTablas } from '../shared/tabla/altura-tablas';
import { AlertasResidente } from './alertas-residente';
import { AvisoSuscripcion } from './aviso-suscripcion';
import { AvisoNotificaciones } from './aviso-notificaciones';
import { Campana } from './campana';
import { BandejaService } from '../core/notificaciones/bandeja.service';
import { LogoConjuntoService } from '../core/conjunto/logo-conjunto.service';
import {
  agruparMenu,
  claseGrupo,
  entradaDeRuta,
  MENU_CONJUNTO,
  MENU_PLATAFORMA,
  requiereRutaExacta,
} from './navegacion';
import { MatTooltipModule } from '@angular/material/tooltip';

/** Por debajo de este ancho el menú se superpone al contenido en vez de empujarlo. */
const ANCHO_MENU_FIJO = '(min-width: 1024px)';

/** Texto e ícono de cada opción de tema. */
const TEMAS: Record<PreferenciaTema, { texto: string; icono: string }> = {
  sistema: { texto: 'Según el sistema', icono: 'brightness_auto' },
  claro: { texto: 'Claro', icono: 'light_mode' },
  oscuro: { texto: 'Oscuro', icono: 'dark_mode' },
};

@Component({
  selector: 'tc-shell',
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    MatSidenavModule,
    MatToolbarModule,
    MatListModule,
    MatDividerModule,
    MatIconModule,
    MatButtonModule,
    MatMenuModule,
    MatSelectModule,
    MatFormFieldModule,
    AvisoNotificaciones,
    Campana,
    AvisoSuscripcion,
    AlertasResidente,
    MatTooltipModule,
  ],
  template: `
    <a class="tc-saltar" href="#contenido" (click)="saltarAlContenido($event)"
      >Saltar al contenido</a
    >
    <mat-sidenav-container class="h-full">
      <mat-sidenav #menu [mode]="angosta() ? 'over' : 'side'" [opened]="!angosta()">
        <div class="tc-menu-marca">
          <div class="flex items-center gap-2.5">
            <span class="tc-menu-emblema" aria-hidden="true">
              <mat-icon>home_work</mat-icon>
            </span>
            <div class="min-w-0">
              <p class="tc-menu-wordmark">tuCasa</p>
              <p class="tc-menu-sub">Portal residencial</p>
            </div>
          </div>
          @if (sesion.conjuntoActivo(); as activo) {
            <div class="tc-menu-conjunto">
              <span class="tc-menu-etiqueta">Conjunto activo</span>
              <span class="truncate text-sm font-semibold text-white" [title]="activo.nombre">{{
                activo.nombre
              }}</span>
            </div>
          }
        </div>
        @if (sesion.conjuntos().length > 0) {
          <mat-nav-list aria-label="Menú del conjunto" class="pb-2">
            @for (s of seccionesConjunto(); track s.grupo; let primera = $first) {
              @if (!primera) {
                <mat-divider class="!my-2" />
                <h2 mat-subheader class="tc-grupo-menu">{{ s.grupo }}</h2>
              }
              @for (e of s.entradas; track e.ruta) {
                <a
                  mat-list-item
                  [routerLink]="e.ruta"
                  routerLinkActive="tc-menu-activo"
                  #activo="routerLinkActive"
                  [routerLinkActiveOptions]="{ exact: exacta(e.ruta) }"
                  [activated]="activo.isActive"
                  (click)="angosta() && menu.close()"
                >
                  <span matListItemIcon class="tc-icono-grupo" [class]="claseGrupo(e.grupo)">
                    <mat-icon>{{ e.icono }}</mat-icon>
                  </span>
                  <span matListItemTitle>{{ e.texto }}</span>
                  @if (bandeja.pendientesPorRuta().get(e.ruta); as n) {
                    <span matListItemMeta class="tc-contador-menu"
                      >{{ n }}<span class="sr-only"> por resolver</span></span
                    >
                  }
                </a>
              }
            }
          </mat-nav-list>
        }
        @if (sesion.superAdmin()) {
          <mat-nav-list aria-label="Menú de la plataforma" class="pb-2">
            @if (sesion.conjuntos().length > 0) {
              <mat-divider class="!my-2" />
            }
            <h2 mat-subheader class="tc-grupo-menu">Plataforma</h2>
            @for (e of menuPlataforma; track e.ruta) {
              <a
                mat-list-item
                [routerLink]="e.ruta"
                routerLinkActive="tc-menu-activo"
                #activo="routerLinkActive"
                [activated]="activo.isActive"
                (click)="angosta() && menu.close()"
              >
                <span matListItemIcon class="tc-icono-grupo" [class]="claseGrupo(e.grupo)">
                  <mat-icon>{{ e.icono }}</mat-icon>
                </span>
                <span matListItemTitle>{{ e.texto }}</span>
              </a>
            }
          </mat-nav-list>
        }
      </mat-sidenav>
      <mat-sidenav-content class="flex flex-col">
        <header>
          <mat-toolbar class="tc-barra gap-2">
            @if (angosta()) {
              <button
                mat-icon-button
                type="button"
                (click)="menu.toggle()"
                aria-label="Abrir menú"
                matTooltip="Abrir menú"
              >
                <mat-icon>menu</mat-icon>
              </button>
            }
            <span class="inline-flex min-w-0 items-center gap-2.5 font-semibold tracking-tight">
              @if (logo.url(); as url) {
                <img
                  class="tc-logo-barra"
                  [src]="url"
                  [alt]="'Logo de ' + (sesion.conjuntoActivo()?.nombre ?? 'el conjunto')"
                />
              } @else if (angosta()) {
                <span class="tc-insignia-barra" aria-hidden="true">
                  <mat-icon>home_work</mat-icon>
                </span>
              }
              <span [class.sr-only]="!angosta() && !!sesion.conjuntoActivo()">tuCasa</span>
              @if (!angosta() && sesion.conjuntoActivo(); as c) {
                @if (sesion.conjuntos().length === 1) {
                  <span class="tc-barra-conjunto truncate" [title]="c.nombre">{{ c.nombre }}</span>
                }
              }
            </span>
            <span class="min-w-0 flex-1"></span>
            @if (sesion.conjuntos().length > 1) {
              <mat-form-field subscriptSizing="dynamic" class="tc-selector-conjunto min-w-0">
                <mat-label>Conjunto</mat-label>
                <mat-select
                  [value]="sesion.conjuntoActivoId()"
                  (selectionChange)="sesion.elegirConjunto($event.value)"
                >
                  @for (c of sesion.conjuntos(); track c.id) {
                    <mat-option [value]="c.id">{{ c.nombre }}</mat-option>
                  }
                </mat-select>
              </mat-form-field>
            }
            <tc-campana />
            <button
              mat-icon-button
              type="button"
              class="shrink-0"
              [matMenuTriggerFor]="menuTema"
              [attr.aria-label]="'Tema: ' + temas[tema.preferencia()].texto"
              [matTooltip]="'Tema: ' + temas[tema.preferencia()].texto"
            >
              <mat-icon>{{ tema.oscuro() ? 'dark_mode' : 'light_mode' }}</mat-icon>
            </button>
            <mat-menu #menuTema="matMenu">
              <p class="tc-secundario m-0 px-4 pb-1 pt-2" aria-hidden="true">Tema</p>
              @for (p of preferencias; track p) {
                <button
                  mat-menu-item
                  type="button"
                  role="menuitemradio"
                  [attr.aria-checked]="tema.preferencia() === p"
                  (click)="tema.elegir(p)"
                >
                  <mat-icon>{{ temas[p].icono }}</mat-icon>
                  <span class="inline-flex w-full items-center justify-between gap-4">
                    {{ temas[p].texto }}
                    @if (tema.preferencia() === p) {
                      <mat-icon class="!m-0" aria-hidden="true">check</mat-icon>
                    }
                  </span>
                </button>
              }
            </mat-menu>
            <button
              type="button"
              class="tc-boton-cuenta shrink-0"
              [matMenuTriggerFor]="cuenta"
              aria-label="Mi cuenta"
              matTooltip="Mi cuenta"
            >
              <span class="tc-avatar-barra" aria-hidden="true">{{ inicialesUsuario() }}</span>
              <span class="hidden max-w-36 truncate text-sm font-medium md:inline">
                {{ sesion.perfil()?.usuario?.nombreCompleto }}
              </span>
              <mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base opacity-70">expand_more</mat-icon>
            </button>
            <mat-menu #cuenta="matMenu">
              <div class="tc-cuenta-cabecera">
                <span class="tc-avatar-iniciales" aria-hidden="true">{{ inicialesUsuario() }}</span>
                <div class="min-w-0">
                  <p class="m-0 truncate text-sm font-semibold">
                    {{ sesion.perfil()?.usuario?.nombreCompleto }}
                  </p>
                  @if (sesion.conjuntos().length === 1 && sesion.conjuntoActivo(); as c) {
                    <p class="tc-secundario m-0 truncate text-xs sm:hidden">{{ c.nombre }}</p>
                  }
                </div>
              </div>
              <mat-divider class="!my-1" />
              <a mat-menu-item routerLink="/cuenta/perfil">Mi perfil</a>
              <a mat-menu-item routerLink="/cuenta/seguridad">Seguridad</a>
              <a mat-menu-item routerLink="/cuenta/mis-datos">Mis datos</a>
              <a mat-menu-item routerLink="/cuenta/notificaciones">Notificaciones e instalación</a>
              <a mat-menu-item routerLink="/auth/salir">Cerrar sesión</a>
            </mat-menu>
          </mat-toolbar>
        </header>
        <!-- En pantallas anchas el contenido no pasa de 100rem: tablas y textos no se estiran. -->
        <main
          #principal
          id="contenido"
          tabindex="-1"
          class="mx-auto box-border w-full max-w-[100rem] flex-1 px-4 py-5 outline-none sm:px-6 lg:px-8 lg:py-7"
        >
          <tc-aviso-suscripcion />
          <tc-aviso-notificaciones />
          <tc-alertas-residente />
          @if (contexto(); as c) {
            <p class="tc-contexto">
              <span class="tc-icono-grupo" [class]="claseGrupo(c.grupo)" aria-hidden="true">
                <mat-icon>{{ c.icono }}</mat-icon>
              </span>
              {{ c.grupo ?? 'Plataforma' }}
            </p>
          }
          <router-outlet />
        </main>
      </mat-sidenav-content>
    </mat-sidenav-container>
  `,
  styles: `
    mat-nav-list {
      padding-inline: 0.625rem;
    }

    .tc-menu-marca {
      display: grid;
      gap: 0.875rem;
      padding: 1.125rem 1rem 1rem;
      border-bottom: 1px solid rgba(255, 255, 255, 0.1);
    }

    .tc-menu-emblema {
      display: grid;
      place-items: center;
      flex: none;
      width: 2.35rem;
      height: 2.35rem;
      border-radius: 10px;
      background: linear-gradient(135deg, #7fd3a2 0%, #4ea877 100%);
      color: #0b2417;
    }

    .tc-menu-wordmark {
      margin: 0;
      font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif;
      font-size: 1.25rem;
      font-weight: 600;
      line-height: 1.05;
      color: #ffffff;
    }

    .tc-menu-sub {
      margin: 0.1rem 0 0;
      font-size: 0.75rem;
      color: #9bb8a7;
    }

    .tc-menu-conjunto {
      display: grid;
      gap: 0.1rem;
      padding: 0.6rem 0.75rem;
      border: 1px solid rgba(255, 255, 255, 0.11);
      border-radius: var(--tc-radio-m);
      background: rgba(255, 255, 255, 0.06);
    }

    .tc-menu-etiqueta {
      font-size: 0.68rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.07em;
      color: #8cb39c;
    }

    .tc-grupo-menu {
      margin: 0;
      padding-inline: 0.625rem;
      font-size: 0.7rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.07em;
      color: #8cb39c;
    }

    .tc-contexto {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      margin: 0 0 0.625rem;
      padding: 0.25rem 0.85rem 0.25rem 0.25rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 999px;
      background: var(--mat-sys-surface-container-lowest);
      box-shadow: var(--tc-sombra-1);
      font: var(--mat-sys-label-large);
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-insignia-barra {
      display: grid;
      place-items: center;
      width: 2rem;
      height: 2rem;
      border-radius: var(--tc-radio-s);
      background: var(--mat-sys-primary);
      color: var(--mat-sys-on-primary);
    }

    .tc-barra-conjunto {
      font-size: 0.95rem;
      font-weight: 600;
      color: var(--tc-barra-tinta);
    }

    .tc-boton-cuenta {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      height: 2.5rem;
      padding: 0.2rem 0.65rem 0.2rem 0.25rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: 999px;
      background: var(--mat-sys-surface-container-lowest);
      color: var(--tc-barra-tinta);
      font: inherit;
      cursor: pointer;
      &:hover {
        border-color: var(--mat-sys-primary);
      }
      &:focus-visible {
        outline: 3px solid var(--mat-sys-primary);
        outline-offset: 2px;
      }
    }

    .tc-avatar-barra,
    .tc-avatar-iniciales {
      display: grid;
      place-items: center;
      flex: none;
      width: 2rem;
      height: 2rem;
      border-radius: 50%;
      background: var(--mat-sys-primary);
      color: var(--mat-sys-on-primary);
      font: var(--mat-sys-label-large);
      font-weight: 700;
    }

    .tc-cuenta-cabecera {
      display: flex;
      align-items: center;
      gap: 0.625rem;
      max-width: 16rem;
      padding: 0.5rem 1rem;
    }

    .tc-logo-barra {
      flex: none;
      height: 2.25rem;
      max-width: 7rem;
      object-fit: contain;
      padding: 0.125rem 0.25rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-small);
      background: #fff;
    }

    .tc-contador-menu {
      align-self: center;
      min-width: 1.5rem;
      padding: 0 0.4rem;
      border-radius: 999px;
      text-align: center;
      font: var(--mat-sys-label-medium);
      font-weight: 700;
      background: #e6b37d;
      color: #2b1804;
    }

    .tc-selector-conjunto {
      width: 14rem;
      max-width: 45vw;
    }
  `,
})
export class Shell {
  protected readonly sesion = inject(SesionService);
  protected readonly bandeja = inject(BandejaService);
  protected readonly logo = inject(LogoConjuntoService);
  private readonly vigilancia = inject(VigilanciaService);
  private readonly comercio = inject(ComercioService);
  protected readonly tema = inject(TemaService);
  protected readonly temas = TEMAS;
  protected readonly preferencias = PREFERENCIAS_TEMA;
  protected readonly menuPlataforma = MENU_PLATAFORMA;
  protected readonly angosta = toSignal(
    inject(BreakpointObserver)
      .observe(ANCHO_MENU_FIJO)
      .pipe(map((r) => !r.matches)),
    { initialValue: false },
  );
  private readonly principal = viewChild.required<ElementRef<HTMLElement>>('principal');
  private readonly injector = inject(Injector);
  protected readonly menuConjunto = computed(() => {
    const roles = this.sesion.roles();
    const propietario = this.sesion.esPropietario();
    const complementos = {
      vigilancia: this.vigilancia.puedeRevisar(),
      ...this.comercio.disponibilidad(),
    };
    return MENU_CONJUNTO.filter(
      (e) =>
        (e.complemento === undefined || complementos[e.complemento]) &&
        !e.excluir?.some((r) => roles.has(r)) &&
        (!e.soloPropietarios || propietario) &&
        (e.roles.length === 0 ||
          e.roles.some((r) => roles.has(r)) ||
          (e.propietarios && propietario)),
    );
  });
  protected readonly seccionesConjunto = computed(() => agruparMenu(this.menuConjunto()));
  private readonly router = inject(Router);
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );
  /** Grupo e ícono de la pantalla actual, para la franja de contexto sobre el título. */
  protected readonly contexto = computed(() => {
    const entrada = entradaDeRuta(this.url(), [...this.menuConjunto(), ...MENU_PLATAFORMA]);
    return entrada && entrada.ruta !== '/inicio' ? entrada : null;
  });

  protected readonly inicialesUsuario = computed(() => {
    const partes = (this.sesion.perfil()?.usuario?.nombreCompleto ?? '')
      .trim()
      .split(/\s+/)
      .filter(Boolean);
    return partes.length >= 2
      ? `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase()
      : (partes[0]?.slice(0, 2).toUpperCase() ?? 'TC');
  });

  constructor() {
    // Un solo desplazamiento por pantalla: la tabla única llega al borde inferior de la ventana.
    const destruccion = inject(DestroyRef);
    afterNextRender(() => {
      const principal = this.principal().nativeElement;
      const desplazable = principal.closest<HTMLElement>('mat-sidenav-content');
      if (desplazable) destruccion.onDestroy(ajustarAlturaDeTablas(desplazable, principal));
    });
    // Tras cada navegación (no la primera) el foco pasa al título de la nueva página, para que
    // el lector de pantalla la anuncie y el teclado no tenga que recorrer el menú otra vez.
    this.router.events
      .pipe(
        filter((e) => e instanceof NavigationEnd),
        skip(1),
        takeUntilDestroyed(inject(DestroyRef)),
      )
      .subscribe(() =>
        afterNextRender(() => this.enfocarContenido(false), { injector: this.injector }),
      );
  }

  protected readonly claseGrupo = claseGrupo;

  protected exacta(ruta: string): boolean {
    return requiereRutaExacta(ruta, MENU_CONJUNTO);
  }

  protected saltarAlContenido(evento: Event): void {
    evento.preventDefault();
    this.enfocarContenido(true);
  }

  private enfocarContenido(forzar: boolean): void {
    const principal = this.principal().nativeElement;
    // Si la pantalla ya puso el foco en un control propio (p. ej. la búsqueda de portería), se respeta.
    if (
      !forzar &&
      principal.contains(document.activeElement) &&
      document.activeElement !== principal
    ) {
      return;
    }
    const titulo = principal.querySelector<HTMLElement>('h1');
    if (titulo) {
      titulo.tabIndex = -1;
      titulo.focus({ preventScroll: false });
    } else {
      principal.focus();
    }
  }
}
