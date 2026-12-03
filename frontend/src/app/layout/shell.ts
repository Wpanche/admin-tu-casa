import { BreakpointObserver, Breakpoints } from '@angular/cdk/layout';
import { Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatMenuModule } from '@angular/material/menu';
import { MatSelectModule } from '@angular/material/select';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { map } from 'rxjs';
import { SesionService } from '../core/sesion/sesion.service';
import { AlertasResidente } from './alertas-residente';
import { AvisoSuscripcion } from './aviso-suscripcion';
import { AvisoNotificaciones } from './aviso-notificaciones';
import { MENU_CONJUNTO, MENU_PLATAFORMA } from './navegacion';

@Component({
  selector: 'tc-shell',
  imports: [
    RouterOutlet,
    RouterLink,
    RouterLinkActive,
    MatSidenavModule,
    MatToolbarModule,
    MatListModule,
    MatIconModule,
    MatButtonModule,
    MatMenuModule,
    MatSelectModule,
    MatFormFieldModule,
    AvisoNotificaciones,
    AvisoSuscripcion,
    AlertasResidente,
  ],
  template: `
    <mat-sidenav-container class="h-full">
      <mat-sidenav #menu [mode]="movil() ? 'over' : 'side'" [opened]="!movil()" class="w-64">
        <nav aria-label="Menú principal">
          @if (sesion.conjuntos().length > 0) {
            <mat-nav-list>
              @for (e of menuConjunto(); track e.ruta) {
                <a
                  mat-list-item
                  [routerLink]="e.ruta"
                  routerLinkActive="!bg-[var(--mat-sys-secondary-container)]"
                  (click)="movil() && menu.close()"
                >
                  <mat-icon matListItemIcon>{{ e.icono }}</mat-icon>
                  <span matListItemTitle>{{ e.texto }}</span>
                </a>
              }
            </mat-nav-list>
          }
          @if (sesion.superAdmin()) {
            <h2 class="px-4 pt-4 text-sm font-medium opacity-70">Plataforma</h2>
            <mat-nav-list>
              @for (e of menuPlataforma; track e.ruta) {
                <a
                  mat-list-item
                  [routerLink]="e.ruta"
                  routerLinkActive="!bg-[var(--mat-sys-secondary-container)]"
                  (click)="movil() && menu.close()"
                >
                  <mat-icon matListItemIcon>{{ e.icono }}</mat-icon>
                  <span matListItemTitle>{{ e.texto }}</span>
                </a>
              }
            </mat-nav-list>
          }
        </nav>
      </mat-sidenav>
      <mat-sidenav-content class="flex flex-col">
        <mat-toolbar class="gap-2">
          @if (movil()) {
            <button mat-icon-button type="button" (click)="menu.toggle()" aria-label="Abrir menú">
              <mat-icon>menu</mat-icon>
            </button>
          }
          <span class="font-medium">tuCasa</span>
          <span class="flex-1"></span>
          @if (sesion.conjuntos().length > 1) {
            <mat-form-field subscriptSizing="dynamic" class="w-56">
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
            <span class="text-sm">{{ c.nombre }}</span>
          }
          <button mat-icon-button type="button" [matMenuTriggerFor]="cuenta" aria-label="Mi cuenta">
            <mat-icon>account_circle</mat-icon>
          </button>
          <mat-menu #cuenta="matMenu">
            <p class="px-4 py-2 text-sm">{{ sesion.perfil()?.usuario?.nombreCompleto }}</p>
            <a mat-menu-item routerLink="/cuenta/perfil">Mi perfil</a>
            <a mat-menu-item routerLink="/cuenta/seguridad">Seguridad</a>
            <a mat-menu-item routerLink="/cuenta/notificaciones">Notificaciones e instalación</a>
            <a mat-menu-item routerLink="/auth/salir">Cerrar sesión</a>
          </mat-menu>
        </mat-toolbar>
        <main class="flex-1 p-4">
          <tc-aviso-suscripcion />
          <tc-aviso-notificaciones />
          <tc-alertas-residente />
          <router-outlet />
        </main>
      </mat-sidenav-content>
    </mat-sidenav-container>
  `,
})
export class Shell {
  protected readonly sesion = inject(SesionService);
  protected readonly menuPlataforma = MENU_PLATAFORMA;
  protected readonly movil = toSignal(
    inject(BreakpointObserver)
      .observe(Breakpoints.Handset)
      .pipe(map((r) => r.matches)),
    { initialValue: false },
  );
  protected readonly menuConjunto = computed(() => {
    const roles = this.sesion.roles();
    const propietario = this.sesion.esPropietario();
    return MENU_CONJUNTO.filter(
      (e) =>
        !e.excluir?.some((r) => roles.has(r)) &&
        (e.roles.length === 0 ||
          e.roles.some((r) => roles.has(r)) ||
          (e.propietarios && propietario)),
    );
  });
}
