import { Component, input } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';

/** Marco común de las pantallas de identidad. */
@Component({
  selector: 'tc-marco-auth',
  imports: [MatCardModule, MatProgressBarModule],
  template: `
    <main class="flex min-h-full items-center justify-center p-4">
      <mat-card class="tc-tarjeta-auth" appearance="outlined">
        @if (cargando()) {
          <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
        }
        <mat-card-header>
          <mat-card-title><h1 class="m-0 text-2xl">{{ titulo() }}</h1></mat-card-title>
          @if (subtitulo()) {
            <mat-card-subtitle>{{ subtitulo() }}</mat-card-subtitle>
          }
        </mat-card-header>
        <mat-card-content class="!pt-4">
          <ng-content />
        </mat-card-content>
      </mat-card>
    </main>
  `,
})
export class MarcoAuth {
  readonly titulo = input.required<string>();
  readonly subtitulo = input('');
  readonly cargando = input(false);
}
