import { Component, effect, inject, signal } from '@angular/core';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { PushApi } from '../../core/api/push-api';
import type { CoberturaPush, Conjunto } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';

@Component({
  selector: 'tc-inicio',
  imports: [MatCardModule, MatProgressBarModule],
  template: `
    @if (cargando()) {
      <mat-progress-bar mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (conjunto(); as conjunto) {
      <h1 class="text-2xl">{{ conjunto.nombre }}</h1>
      <mat-card appearance="outlined" class="max-w-xl">
        <mat-card-content>
          <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt class="font-medium">NIT</dt><dd class="m-0">{{ conjunto.nit }}</dd>
            <dt class="font-medium">Dirección</dt><dd class="m-0">{{ conjunto.direccion }}, {{ conjunto.ciudad }}</dd>
            @if (conjunto.telefono) {
              <dt class="font-medium">Teléfono</dt><dd class="m-0">{{ conjunto.telefono }}</dd>
            }
            @if (conjunto.emailAdministracion) {
              <dt class="font-medium">Administración</dt><dd class="m-0">{{ conjunto.emailAdministracion }}</dd>
            }
          </dl>
        </mat-card-content>
      </mat-card>
      @if (cobertura(); as c) {
        <mat-card appearance="outlined" class="mt-4 max-w-xl">
          <mat-card-header>
            <mat-card-title>Notificaciones push</mat-card-title>
            <mat-card-subtitle>Residentes que reciben los avisos urgentes de portería</mat-card-subtitle>
          </mat-card-header>
          <mat-card-content class="!pt-2">
            <p class="m-0 text-2xl font-medium">{{ c.conPush }} de {{ c.total }}</p>
            @if (c.total > c.conPush) {
              <p class="m-0 text-sm">
                Quienes no las tienen activas reciben por correo los avisos que admiten espera; las visitas y llamadas
                solo las ven con la app abierta.
              </p>
            }
          </mat-card-content>
        </mat-card>
      }
      <h2 class="mt-6 text-lg">Tus roles en este conjunto</h2>
      <ul>
        @for (m of sesion.membresiasActivas(); track m.id) {
          <li>
            {{ nombreRol[m.rol] }}
            @if (m.unidad) {
              · {{ m.unidad }}
            }
          </li>
        }
      </ul>
    }
  `,
})
export class Inicio {
  protected readonly sesion = inject(SesionService);
  private readonly api = inject(ConjuntoApi);
  private readonly push = inject(PushApi);

  protected readonly nombreRol = NOMBRE_ROL;
  protected readonly conjunto = signal<Conjunto | null>(null);
  protected readonly cobertura = signal<CoberturaPush | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    // Se recarga cuando el usuario cambia de conjunto en el selector.
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const esAdmin = this.sesion.tieneRol('ADMIN');
      const [conjunto, cobertura] = await Promise.all([
        this.api.conjunto(),
        esAdmin ? this.push.cobertura() : Promise.resolve(null),
      ]);
      this.conjunto.set(conjunto);
      this.cobertura.set(cobertura);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }
}
