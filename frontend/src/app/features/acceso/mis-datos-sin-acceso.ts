import { Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { RouterLink } from '@angular/router';
import { MisDatosCuenta } from '../cuenta/mis-datos';

/**
 * «Mis datos» para quien ya no tiene acceso a ningún conjunto (su arriendo terminó o salió de la
 * unidad): sigue siendo titular de sus datos (Ley 1581) y puede descargarlos y radicar
 * solicitudes, sin el menú ni las pantallas del conjunto.
 */
@Component({
  selector: 'tc-mis-datos-sin-acceso',
  imports: [MatButtonModule, RouterLink, MisDatosCuenta],
  template: `
    <main class="mx-auto flex max-w-4xl flex-col gap-4 p-4 sm:p-8">
      <nav class="flex flex-wrap justify-between gap-2" aria-label="Navegación">
        <a mat-button routerLink="/sin-acceso">Volver</a>
        <a mat-stroked-button routerLink="/auth/salir">Salir</a>
      </nav>
      <tc-mis-datos />
    </main>
  `,
})
export class MisDatosSinAcceso {}
