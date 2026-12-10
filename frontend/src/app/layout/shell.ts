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
            <span class="inline-flex min-w-0 items-center gap-2 font-medium">
              @if (logo.url(); as url) {
                <img
                  class="tc-logo-barra"
                  [src]="url"
                  [alt]="'Logo de ' + (sesion.conjuntoActivo()?.nombre ?? 'el conjunto')"
                />
              } @else {
                <mat-icon aria-hidden="true">home_work</mat-icon>
              }
              tuCasa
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
            } @else if (sesion.conjuntoActivo(); as c) {
              <span class="hidden min-w-0 truncate text-sm sm:inline" [title]="c.nombre">{{
                c.nombre
              }}</span>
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
              mat-icon-button
              type="button"
              class="shrink-0"
              [matMenuTriggerFor]="cuenta"
              aria-label="Mi cuenta"
              matTooltip="Mi cuenta"
            >
              <mat-icon>account_circle</mat-icon>
            </button>
            <mat-menu #cuenta="matMenu">
              <p class="m-0 px-4 py-2 text-sm">{{ sesion.perfil()?.usuario?.nombreCompleto }}</p>
              @if (sesion.conjuntos().length === 1 && sesion.conjuntoActivo(); as c) {
                <p class="tc-secundario m-0 px-4 pb-2 sm:hidden">{{ c.nombre }}</p>
              }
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
          class="mx-auto box-border w-full max-w-[100rem] flex-1 p-4 outline-none"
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
      padding-inline: 0.5rem;
    }

    .tc-grupo-menu {
      margin: 0;
      padding-inline: 0.5rem;
      font: var(--mat-sys-label-medium);
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-contexto {
      display: flex;
      align-items: center;
      gap: 0.5rem;
      margin: 0 0 0.25rem;
      font: var(--mat-sys-label-large);
      color: var(--mat-sys-on-surface-variant);
    }

    .tc-logo-barra {
      flex: none;
      height: 2.25rem;
      max-width: 7rem;
      object-fit: contain;
      /* Un logo oscuro sigue legible sobre la barra de color. */
      padding: 0.125rem 0.25rem;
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
      background: var(--mat-sys-error-container);
      color: var(--mat-sys-on-error-container);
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
