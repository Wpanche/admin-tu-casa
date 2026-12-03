import { Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { RouterLink } from '@angular/router';
import { MarcoAuth } from '../auth/marco-auth';

@Component({
  selector: 'tc-sin-acceso',
  imports: [RouterLink, MatButtonModule, MarcoAuth],
  template: `
    <tc-marco-auth titulo="Sin acceso">
      <p>
        Tu cuenta no tiene acceso activo a ningún conjunto. Si crees que es un error, comunícate con la
        administración de tu conjunto.
      </p>
      <a mat-flat-button routerLink="/auth/salir">Salir</a>
    </tc-marco-auth>
  `,
})
export class SinAcceso {}
