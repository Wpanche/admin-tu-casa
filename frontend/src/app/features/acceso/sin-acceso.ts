import { DatePipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { RouterLink } from '@angular/router';
import { SesionService } from '../../core/sesion/sesion.service';
import { MarcoAuth } from '../auth/marco-auth';

@Component({
  selector: 'tc-sin-acceso',
  imports: [DatePipe, RouterLink, MatButtonModule, MarcoAuth],
  template: `
    @if (arriendoTerminadoEl(); as fin) {
      <tc-marco-auth titulo="Tu arriendo terminó">
        <p>
          Tu arriendo terminó el {{ fin | date: 'dd/MM/yyyy' : 'UTC' }}. Si lo renovaste, pide al propietario o a la
          administración que actualicen la fecha.
        </p>
        <p>Puedes seguir consultando y descargando tus datos personales.</p>
        <div class="flex flex-wrap gap-2">
          <a mat-flat-button routerLink="/sin-acceso/mis-datos">Mis datos</a>
          <a mat-stroked-button routerLink="/auth/salir">Salir</a>
        </div>
      </tc-marco-auth>
    } @else {
      <tc-marco-auth titulo="Sin acceso">
        <p>
          Tu cuenta no tiene acceso activo a ningún conjunto. Si crees que es un error, comunícate con la
          administración de tu conjunto.
        </p>
        @if (conPerfil()) {
          <p>Puedes seguir consultando y descargando tus datos personales.</p>
        }
        <div class="flex flex-wrap gap-2">
          @if (conPerfil()) {
            <a mat-flat-button routerLink="/sin-acceso/mis-datos">Mis datos</a>
          }
          <a mat-stroked-button routerLink="/auth/salir">Salir</a>
        </div>
      </tc-marco-auth>
    }
  `,
})
export class SinAcceso {
  private readonly sesion = inject(SesionService);
  /** Fecha (aaaa-mm-dd) en que terminó el arriendo, si por eso ya no tiene acceso. */
  protected readonly arriendoTerminadoEl = computed(() => this.sesion.perfil()?.arriendoTerminadoEl ?? null);
  /** Con la sesión cargada puede ver sus datos personales aunque no entre a ningún conjunto. */
  protected readonly conPerfil = computed(() => this.sesion.perfil() !== null);
}
