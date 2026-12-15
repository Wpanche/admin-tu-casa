import { BreakpointObserver } from '@angular/cdk/layout';
import {
  afterNextRender,
  Component,
  computed,
  DestroyRef,
  type ElementRef,
  inject,
  Injector,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatDividerModule } from '@angular/material/divider';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatMenuModule } from '@angular/material/menu';
import { MatSelectModule } from '@angular/material/select';
import { MatSidenavContainer, MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map, skip } from 'rxjs';
import { ColorPortalService } from '../core/conjunto/color-portal.service';
import { LogoConjuntoService } from '../core/conjunto/logo-conjunto.service';
import { BandejaService } from '../core/notificaciones/bandeja.service';
import { ComercioService } from '../core/sesion/comercio.service';
import { SesionService } from '../core/sesion/sesion.service';
import { VigilanciaService } from '../core/sesion/vigilancia.service';
import { type PreferenciaTema, PREFERENCIAS_TEMA, TemaService } from '../core/tema/tema.service';
import { ajustarAlturaDeTablas } from '../shared/tabla/altura-tablas';
import { AlertasResidente } from './alertas-residente';
import { AvisoNotificaciones } from './aviso-notificaciones';
import { AvisoSuscripcion } from './aviso-suscripcion';
import { Campana } from './campana';
import {
  agruparMenu,
  claseGrupo,
  entradaDeRuta,
  type EntradaMenu,
  MENU_CONJUNTO,
  tieneRolDeEntrada,
  MENU_PLATAFORMA,
  requiereRutaExacta,
} from './navegacion';

/** Por debajo de este ancho el menú se superpone al contenido en vez de empujarlo. */
const ANCHO_MENU_FIJO = '(min-width: 1024px)';

/** Clave de almacenamiento local para recordar si el usuario colapsó la barra lateral. */
const CLAVE_COMPACTO = 'tc.menu.compacto';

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
    <mat-sidenav-container
      #contenedor
      class="tc-shell-marco h-full"
      [class.tc-menu-compacto]="compacto() && !angosta()"
    >
      <mat-sidenav #menu [mode]="angosta() ? 'over' : 'side'" [opened]="!angosta()">
        <div class="tc-menu-marca">
          <div class="flex items-center justify-between gap-2">
            <div class="flex min-w-0 items-center gap-2.5">
              <span class="tc-menu-emblema" aria-hidden="true">
                <mat-icon>home_work</mat-icon>
              </span>
              @if (!compacto() || angosta()) {
                <div class="min-w-0">
                  <p class="tc-menu-wordmark">tuCasa</p>
                  <p class="tc-menu-sub">Portal residencial</p>
                </div>
              }
            </div>
            @if (!angosta()) {
              <button
                type="button"
                class="tc-menu-colapsar"
                [attr.aria-label]="compacto() ? 'Expandir menú lateral' : 'Colapsar menú lateral'"
                [matTooltip]="compacto() ? 'Expandir menú' : 'Colapsar menú'"
                (click)="alternarCompacto()"
              >
                <mat-icon>{{ compacto() ? 'dock_to_left' : 'dock_to_right' }}</mat-icon>
              </button>
            }
          </div>
          @if ((!compacto() || angosta()) && sesion.conjuntoActivo(); as activo) {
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
                @if (!compacto() || angosta()) {
                  <h2 mat-subheader class="tc-grupo-menu">{{ s.grupo }}</h2>
                }
              }
              @for (e of s.entradas; track e.ruta) {
                <a
                  mat-list-item
                  [routerLink]="e.ruta"
                  routerLinkActive="tc-menu-activo"
                  #activo="routerLinkActive"
                  [routerLinkActiveOptions]="{ exact: exacta(e.ruta) }"
                  [activated]="activo.isActive"
                  [matTooltip]="compacto() && !angosta() ? e.texto : ''"
                  matTooltipPosition="right"
                  (click)="angosta() && menu.close()"
                >
                  <span matListItemIcon class="tc-icono-grupo" [class]="claseGrupo(e.grupo)">
                    <mat-icon>{{ e.icono }}</mat-icon>
                  </span>
                  @if (!compacto() || angosta()) {
                    <span matListItemTitle>{{ e.texto }}</span>
                  }
                  @if (!compacto() || angosta()) {
                    @if (bandeja.pendientesPorRuta().get(e.ruta); as n) {
                      <span matListItemMeta class="tc-contador-menu"
                        >{{ n }}<span class="sr-only"> por resolver</span></span
                      >
                    }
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
            @if (!compacto() || angosta()) {
              <h2 mat-subheader class="tc-grupo-menu">Plataforma</h2>
            }
            @for (e of menuPlataforma; track e.ruta) {
              <a
                mat-list-item
                [routerLink]="e.ruta"
                routerLinkActive="tc-menu-activo"
                #activo="routerLinkActive"
                [activated]="activo.isActive"
                [matTooltip]="compacto() && !angosta() ? e.texto : ''"
                matTooltipPosition="right"
                (click)="angosta() && menu.close()"
              >
                <span matListItemIcon class="tc-icono-grupo" [class]="claseGrupo(e.grupo)">
                  <mat-icon>{{ e.icono }}</mat-icon>
                </span>
                @if (!compacto() || angosta()) {
                  <span matListItemTitle>{{ e.texto }}</span>
                }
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
            <div class="inline-flex min-w-0 items-center gap-2.5">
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
              @if (angosta()) {
                <span class="font-semibold tracking-tight">tuCasa</span>
              } @else if (contexto(); as ctx) {
                <nav class="tc-miga" aria-label="Ubicación actual">
                  <span class="tc-secundario">{{ ctx.grupo ?? 'Plataforma' }}</span>
                  <mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base opacity-50"
                    >chevron_right</mat-icon
                  >
                  <span class="truncate font-semibold">{{ ctx.texto }}</span>
                </nav>
              } @else if (sesion.conjuntoActivo(); as c) {
                <span class="tc-barra-conjunto truncate" [title]="c.nombre">{{ c.nombre }}</span>
              } @else {
                <span class="tc-barra-conjunto">Panel de plataforma</span>
              }
            </div>
            <span class="min-w-0 flex-1"></span>
            @if (entradasNavegables().length > 1) {
              <button
                type="button"
                class="tc-boton-comandos"
                aria-label="Ir rápido a una pantalla"
                matTooltip="Ir rápido (⌘K / Ctrl+K)"
                (click)="abrirPaleta()"
              >
                <mat-icon aria-hidden="true">search</mat-icon>
                <span class="hidden sm:inline">Ir a…</span>
                <kbd class="tc-kbd hidden md:inline-flex">⌘K</kbd>
              </button>
            }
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
              <mat-icon aria-hidden="true" class="!h-4 !w-4 !text-base opacity-70"
                >expand_more</mat-icon
              >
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
        <main
          #principal
          id="contenido"
          tabindex="-1"
          class="mx-auto box-border w-full max-w-[92rem] flex-1 px-4 py-5 outline-none sm:px-6 lg:px-8 lg:py-7"
        >
          <tc-aviso-suscripcion />
          <tc-aviso-notificaciones />
          <tc-alertas-residente />
          <router-outlet />
        </main>
      </mat-sidenav-content>
    </mat-sidenav-container>

    <dialog
      #paleta
      class="tc-paleta-dialog"
      [attr.closedby]="'any'"
      aria-label="Ir rápido a una pantalla"
    >
      <div class="tc-paleta-entrada">
        <mat-icon aria-hidden="true" class="tc-secundario">search</mat-icon>
        <input
          #campoPaleta
          type="search"
          placeholder="Buscar pantalla o módulo…"
          aria-label="Buscar pantalla o módulo"
          [value]="consultaPaleta()"
          (input)="actualizarConsulta($any($event.target).value)"
          (keydown)="teclaPaleta($event)"
        />
        <button
          type="button"
          class="tc-kbd cursor-pointer"
          aria-label="Cerrar búsqueda rápida"
          (click)="cerrarPaleta()"
        >
          Esc
        </button>
      </div>
      <ul class="tc-paleta-lista" role="listbox" aria-label="Pantallas disponibles">
        @for (e of resultadosPaleta(); track e.ruta; let i = $index) {
          <li>
            <button
              type="button"
              role="option"
              class="tc-paleta-item"
              [class.tc-paleta-activa]="i === indicePaleta()"
              [attr.aria-selected]="i === indicePaleta()"
              (click)="irDesdePaleta(e)"
            >
              <span class="tc-icono-grupo" [class]="claseGrupo(e.grupo)" aria-hidden="true">
                <mat-icon>{{ e.icono }}</mat-icon>
              </span>
              <span class="min-w-0 flex-1">
                <span class="block truncate font-medium">{{ e.texto }}</span>
                <span class="tc-secundario block truncate text-xs">{{
                  e.grupo ?? 'Plataforma'
                }}</span>
              </span>
              <mat-icon aria-hidden="true" class="tc-secundario !h-4 !w-4 !text-base"
                >subdirectory_arrow_left</mat-icon
              >
            </button>
          </li>
        } @empty {
          <li class="tc-secundario px-4 py-6 text-center text-sm">
            No encontramos pantallas con «{{ consultaPaleta() }}».
          </li>
        }
      </ul>
    </dialog>
  `,
  styles: `
    mat-nav-list { padding-inline: 0.625rem; }
    .tc-menu-marca { display: grid; gap: 0.875rem; padding: 1rem 0.875rem; border-bottom: 1px solid rgba(255, 255, 255, 0.1); }
    .tc-menu-emblema { display: grid; place-items: center; flex: none; width: 2.35rem; height: 2.35rem; border-radius: 10px; background: linear-gradient(135deg, #7fd3a2 0%, #4ea877 100%); color: #0b2417; }
    .tc-menu-wordmark { margin: 0; font-family: 'Fraunces', 'Plus Jakarta Sans Variable', Georgia, serif; font-size: 1.25rem; font-weight: 600; line-height: 1.05; color: #fff; }
    .tc-menu-sub { margin: 0.1rem 0 0; font-size: 0.74rem; color: #9bb8a7; }
    .tc-menu-colapsar {
      display: grid; place-items: center; flex: none; width: 2rem; height: 2rem; border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 8px; background: rgba(255, 255, 255, 0.06); color: #cde2d6; cursor: pointer;
      &:hover { background: rgba(255, 255, 255, 0.14); color: #fff; }
      &:focus-visible { outline: 2px solid #7fd3a2; outline-offset: 2px; }
      mat-icon { width: 1.1rem; height: 1.1rem; font-size: 1.1rem; }
    }
    .tc-menu-conjunto { display: grid; gap: 0.1rem; padding: 0.55rem 0.75rem; border: 1px solid rgba(255, 255, 255, 0.11); border-radius: var(--tc-radio-m); background: rgba(255, 255, 255, 0.06); }
    .tc-menu-etiqueta, .tc-grupo-menu { margin: 0; font-size: 0.69rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.07em; color: #8cb39c; }
    .tc-grupo-menu { padding-inline: 0.625rem; }
    .tc-miga { display: inline-flex; align-items: center; gap: 0.35rem; min-width: 0; font-size: 0.9375rem; }
    .tc-insignia-barra { display: grid; place-items: center; width: 2rem; height: 2rem; border-radius: var(--tc-radio-s); background: var(--mat-sys-primary); color: var(--mat-sys-on-primary); }
    .tc-barra-conjunto { font-size: 0.95rem; font-weight: 600; color: var(--tc-barra-tinta); }
    .tc-boton-comandos {
      display: inline-flex; align-items: center; gap: 0.5rem; height: 2.35rem; padding: 0 0.75rem;
      border: 1px solid var(--mat-sys-outline-variant); border-radius: 999px; background: var(--mat-sys-surface-container-low);
      color: var(--mat-sys-on-surface-variant); font: var(--mat-sys-body-medium); cursor: pointer;
      &:hover { border-color: var(--mat-sys-primary); color: var(--mat-sys-on-surface); }
      &:focus-visible { outline: 3px solid var(--mat-sys-primary); outline-offset: 2px; }
      mat-icon { width: 1.1rem; height: 1.1rem; font-size: 1.1rem; }
    }
    .tc-boton-cuenta {
      display: inline-flex; align-items: center; gap: 0.5rem; height: 2.35rem; padding: 0.15rem 0.65rem 0.15rem 0.25rem;
      border: 1px solid var(--mat-sys-outline-variant); border-radius: 999px; background: var(--mat-sys-surface-container-lowest);
      color: var(--tc-barra-tinta); font: inherit; cursor: pointer;
      &:hover { border-color: var(--mat-sys-primary); }
      &:focus-visible { outline: 3px solid var(--mat-sys-primary); outline-offset: 2px; }
    }
    .tc-avatar-barra, .tc-avatar-iniciales { display: grid; place-items: center; flex: none; width: 1.9rem; height: 1.9rem; border-radius: 50%; background: var(--mat-sys-primary); color: var(--mat-sys-on-primary); font: var(--mat-sys-label-large); font-weight: 700; }
    .tc-cuenta-cabecera { display: flex; align-items: center; gap: 0.625rem; max-width: 16rem; padding: 0.5rem 1rem; }
    .tc-logo-barra { flex: none; height: 2.25rem; max-width: 7rem; object-fit: contain; padding: 0.125rem 0.25rem; border: 1px solid var(--mat-sys-outline-variant); border-radius: var(--mat-sys-corner-small); background: #fff; }
    .tc-contador-menu { align-self: center; min-width: 1.5rem; padding: 0 0.4rem; border-radius: 999px; text-align: center; font: var(--mat-sys-label-medium); font-weight: 700; background: #e6b37d; color: #2b1804; }
    .tc-selector-conjunto { width: 14rem; max-width: 45vw; }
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
  protected readonly compacto = signal(
    typeof localStorage !== 'undefined' && localStorage.getItem(CLAVE_COMPACTO) === '1',
  );
  private readonly contenedor = viewChild(MatSidenavContainer);
  private readonly principal = viewChild.required<ElementRef<HTMLElement>>('principal');
  private readonly paleta = viewChild<ElementRef<HTMLDialogElement>>('paleta');
  private readonly campoPaleta = viewChild<ElementRef<HTMLInputElement>>('campoPaleta');
  private readonly injector = inject(Injector);
  protected readonly consultaPaleta = signal('');
  protected readonly indicePaleta = signal(0);

  protected readonly menuConjunto = computed(() => {
    const roles = this.sesion.roles();
    const propietario = this.sesion.esPropietario();
    const habita = this.sesion.habitaUnidad();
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
          tieneRolDeEntrada(e, roles, habita) ||
          (e.propietarios && propietario)),
    );
  });
  protected readonly seccionesConjunto = computed(() => agruparMenu(this.menuConjunto()));
  protected readonly entradasNavegables = computed<readonly EntradaMenu[]>(() => [
    ...(this.sesion.conjuntos().length > 0 ? this.menuConjunto() : []),
    ...(this.sesion.superAdmin() ? MENU_PLATAFORMA : []),
  ]);
  protected readonly resultadosPaleta = computed(() => {
    const q = this.consultaPaleta().trim().toLowerCase();
    const lista = this.entradasNavegables();
    if (!q) return lista.slice(0, 10);
    return lista.filter(
      (e) =>
        e.texto.toLowerCase().includes(q) ||
        (e.grupo ?? 'Plataforma').toLowerCase().includes(q) ||
        e.ruta.toLowerCase().includes(q),
    );
  });

  private readonly router = inject(Router);
  private readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: this.router.url },
  );
  /** Grupo e ícono de la pantalla actual, para la miga contextual en la barra superior. */
  protected readonly contexto = computed(() => {
    const entrada = entradaDeRuta(this.url(), this.entradasNavegables());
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
    // El color del conjunto como acento del portal, si la administración lo activó.
    inject(ColorPortalService);
    const destruccion = inject(DestroyRef);
    afterNextRender(() => {
      const principal = this.principal().nativeElement;
      const desplazable = principal.closest<HTMLElement>('mat-sidenav-content');
      if (desplazable) destruccion.onDestroy(ajustarAlturaDeTablas(desplazable, principal));

      const atajo = (ev: KeyboardEvent): void => {
        if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
          ev.preventDefault();
          this.abrirPaleta();
        }
      };
      window.addEventListener('keydown', atajo);
      destruccion.onDestroy(() => window.removeEventListener('keydown', atajo));

      const dialog = this.paleta()?.nativeElement;
      if (dialog && !('closedBy' in HTMLDialogElement.prototype)) {
        const alClic = (ev: MouseEvent): void => {
          if (ev.target !== dialog) return;
          const r = dialog.getBoundingClientRect();
          const dentro =
            r.top <= ev.clientY &&
            ev.clientY <= r.top + r.height &&
            r.left <= ev.clientX &&
            ev.clientX <= r.left + r.width;
          if (!dentro) dialog.close();
        };
        dialog.addEventListener('click', alClic);
        destruccion.onDestroy(() => dialog.removeEventListener('click', alClic));
      }
    });

    this.router.events
      .pipe(
        filter((e) => e instanceof NavigationEnd),
        skip(1),
        takeUntilDestroyed(destruccion),
      )
      .subscribe(() =>
        afterNextRender(() => this.enfocarContenido(false), { injector: this.injector }),
      );
  }

  protected readonly claseGrupo = claseGrupo;

  protected alternarCompacto(): void {
    const nuevo = !this.compacto();
    this.compacto.set(nuevo);
    try {
      localStorage.setItem(CLAVE_COMPACTO, nuevo ? '1' : '0');
    } catch {
      // Sin almacenamiento disponible, el ajuste sigue vigente en esta sesión.
    }
    requestAnimationFrame(() => this.contenedor()?.updateContentMargins());
  }

  protected abrirPaleta(): void {
    const dialog = this.paleta()?.nativeElement;
    if (!dialog) return;
    this.consultaPaleta.set('');
    this.indicePaleta.set(0);
    if (!dialog.open) dialog.showModal();
    queueMicrotask(() => this.campoPaleta()?.nativeElement.focus());
  }

  protected cerrarPaleta(): void {
    this.paleta()?.nativeElement.close();
  }

  protected actualizarConsulta(valor: string): void {
    this.consultaPaleta.set(valor);
    this.indicePaleta.set(0);
  }

  protected teclaPaleta(ev: KeyboardEvent): void {
    const total = this.resultadosPaleta().length;
    if (!total) return;
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      this.indicePaleta.update((i) => (i + 1) % total);
    } else if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      this.indicePaleta.update((i) => (i - 1 + total) % total);
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      const elegido = this.resultadosPaleta()[this.indicePaleta()];
      if (elegido) void this.irDesdePaleta(elegido);
    }
  }

  protected async irDesdePaleta(entrada: EntradaMenu): Promise<void> {
    this.cerrarPaleta();
    await this.router.navigateByUrl(entrada.ruta);
  }

  protected exacta(ruta: string): boolean {
    return requiereRutaExacta(ruta, MENU_CONJUNTO);
  }

  protected saltarAlContenido(evento: Event): void {
    evento.preventDefault();
    this.enfocarContenido(true);
  }

  private enfocarContenido(forzar: boolean): void {
    const principal = this.principal().nativeElement;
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
