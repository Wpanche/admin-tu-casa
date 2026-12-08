import { Component, inject, OnInit, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { PrimerosPasos as Pasos } from '../../core/api/tipos';
import { mensajeDeError } from '../../shared/errores';
import { ListaPasos } from '../../shared/primeros-pasos/lista-pasos';
import { TEXTOS_PLATAFORMA } from '../../shared/primeros-pasos/textos';

/** Lo que tuCasa debe registrar para que la plataforma pueda dar de alta y operar conjuntos. */
@Component({
  selector: 'tc-primeros-pasos',
  imports: [MatButtonModule, MatProgressBarModule, RouterLink, ListaPasos],
  template: `
    <h1 class="tc-titulo-pagina">Primeros pasos</h1>
    <p class="tc-secundario mt-0 max-w-3xl">
      Lo que la plataforma necesita para dar de alta conjuntos. Cada paso se marca solo cuando sus
      datos quedan registrados.
    </p>
    @if (cargando() && !pasos()) {
      <mat-progress-bar aria-label="Cargando los primeros pasos" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">
        {{ error() }}
        <button mat-button type="button" (click)="cargar()">Reintentar</button>
      </p>
    }
    @if (pasos(); as p) {
      @if (p.completos) {
        <div class="tc-aviso mb-4 max-w-3xl" role="status">
          <p class="m-0">
            <strong>La plataforma está lista.</strong> Ya puedes dar de alta y operar conjuntos.
          </p>
          <a mat-flat-button class="mt-2" routerLink="/plataforma/conjuntos">Ir a conjuntos</a>
        </div>
      }
      <section class="max-w-3xl" aria-label="Pasos de la plataforma">
        <tc-lista-pasos [pasos]="p.pasos" [textos]="textos" quienPuede="TUCASA" />
      </section>
    }
  `,
})
export class PrimerosPasos implements OnInit {
  private readonly api = inject(PlataformaApi);
  protected readonly textos = TEXTOS_PLATAFORMA;
  protected readonly pasos = signal<Pasos | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  ngOnInit(): void {
    void this.cargar();
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.pasos.set(await this.api.primerosPasos());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
