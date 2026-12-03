import { Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { RouterLink } from '@angular/router';
import { MarcoAuth } from './marco-auth';

@Component({
  selector: 'tc-invitacion-vencida',
  imports: [RouterLink, MatButtonModule, MarcoAuth],
  template: `
    <tc-marco-auth titulo="Tu invitación venció">
      <p>
        La contraseña temporal de la invitación dura 7 días y ya expiró. Pide al administrador de tu
        conjunto que reenvíe la invitación; te llegará un correo nuevo con otra contraseña temporal.
      </p>
      <a mat-flat-button routerLink="/auth/login">Volver a ingresar</a>
    </tc-marco-auth>
  `,
})
export class InvitacionVencida {}
