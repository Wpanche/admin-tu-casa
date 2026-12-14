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
        <a mat-flat-button routerLink="/auth/salir">Salir</a>
      </tc-marco-auth>
    } @else {
      <tc-marco-auth titulo="Sin acceso">
        <p>
          Tu cuenta no tiene acceso activo a ningún conjunto. Si crees que es un error, comunícate con la
          administración de tu conjunto.
        </p>
        <a mat-flat-button routerLink="/auth/salir">Salir</a>
      </tc-marco-auth>
    }
  `,
})
export class SinAcceso {
  private readonly sesion = inject(SesionService);
  /** Fecha (aaaa-mm-dd) en que terminó el arriendo, si por eso ya no tiene acceso. */
  protected readonly arriendoTerminadoEl = computed(() => this.sesion.perfil()?.arriendoTerminadoEl ?? null);
}
