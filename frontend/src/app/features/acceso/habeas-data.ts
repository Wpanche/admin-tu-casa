import { Component, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { Router, RouterLink } from '@angular/router';
import { CuentaApi } from '../../core/api/cuenta-api';
import type { Politica } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { MarcoAuth } from '../auth/marco-auth';

/** Consentimiento obligatorio de la política de tratamiento de datos (Ley 1581 de 2012). */
@Component({
  selector: 'tc-habeas-data',
  imports: [FormsModule, RouterLink, MatButtonModule, MatCheckboxModule, MarcoAuth],
  template: `
    <tc-marco-auth titulo="Tratamiento de datos personales" [cargando]="cargando()">
      @if (politica(); as politica) {
        <p class="text-sm">Versión {{ politica.version }} · vigente desde {{ politica.vigenteDesde }}</p>
        <div class="max-h-96 overflow-auto rounded border p-3 text-sm whitespace-pre-wrap" tabindex="0">
          {{ politica.texto }}
        </div>
        <mat-checkbox class="mt-3" [(ngModel)]="acepto">
          Leí y acepto la política de tratamiento de datos personales.
        </mat-checkbox>
        @if (error()) {
          <p class="tc-error" role="alert">{{ error() }}</p>
        }
        <div class="mt-3 flex justify-between gap-2">
          <a mat-button routerLink="/auth/salir">Salir</a>
          <button mat-flat-button type="button" [disabled]="!acepto || cargando()" (click)="aceptar(politica.id)">
            Aceptar y continuar
          </button>
        </div>
      } @else if (!cargando()) {
        <p>
          {{ error() || 'La plataforma aún no ha publicado la política de tratamiento de datos. Intenta más tarde.' }}
        </p>
        <a mat-button routerLink="/auth/salir">Salir</a>
      }
    </tc-marco-auth>
  `,
})
export class HabeasData implements OnInit {
  private readonly api = inject(CuentaApi);
  private readonly sesion = inject(SesionService);
  private readonly router = inject(Router);

  protected readonly politica = signal<Politica | null>(null);
  protected readonly cargando = signal(true);
  protected readonly error = signal('');
  protected acepto = false;

  async ngOnInit(): Promise<void> {
    try {
      const vigente = await this.api.politicaVigente();
      if (vigente.aceptada) {
        await this.router.navigateByUrl('/');
        return;
      }
      this.politica.set(vigente.politica);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async aceptar(politicaId: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      await this.api.aceptarPolitica(politicaId);
      await this.sesion.cargar();
      await this.router.navigateByUrl('/');
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
