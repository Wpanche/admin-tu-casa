import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { PlataformaApi } from '../../core/api/plataforma-api';
import type { Conjunto, Documento, Miembro, PrimerosPasos } from '../../core/api/tipos';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import { ListaPasos } from '../../shared/primeros-pasos/lista-pasos';
import { TEXTOS_CONJUNTO_PLATAFORMA } from '../../shared/primeros-pasos/textos';
import { SeccionSuscripcion } from './seccion-suscripcion';
import { CampoArchivo } from '../../shared/campo-archivo';

/**
 * SUPER_ADMIN: suscripción, actas de nombramiento, consejo de administración y revisor fiscal de un
 * conjunto.
 */
@Component({
  selector: 'tc-conjunto-detalle',
  imports: [CampoArchivo, 
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    SeccionSuscripcion,
    ListaPasos,
  ],
  template: `
    <a mat-button routerLink="/plataforma/conjuntos"><mat-icon>arrow_back</mat-icon> Conjuntos</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (conjunto(); as c) {
      <h1 class="text-2xl">{{ c.nombre }}</h1>
      <p>NIT {{ c.nit }} · {{ c.etapa === 'EN_OPERACION' ? 'En operación' : 'Configuración inicial' }}</p>

      @if (c.etapa === 'CONFIGURACION_INICIAL' && pasos(); as p) {
        <section class="mb-6 max-w-3xl" aria-labelledby="primeros-pasos">
          <h2 id="primeros-pasos" class="text-lg">Primeros pasos del conjunto</h2>
          <tc-lista-pasos [pasos]="p.pasos" [textos]="textosPasos" quienPuede="TUCASA" />
        </section>
      }

      <tc-seccion-suscripcion [conjuntoId]="c.id" />

      <section class="mt-4" aria-labelledby="organos">
        <h2 id="organos" class="text-lg">Consejo y revisoría fiscal</h2>
        <p class="tc-secundario m-0 mb-2 text-sm">
          La administración del conjunto registra el consejo con el acta en «Miembros del consejo»;
          el primero lo validas en <a routerLink="/plataforma/cambios-consejo">Cambios de consejo</a>.
          Aquí puedes registrarlo directamente si hace falta.
        </p>
        <ul class="m-0 list-none p-0">
          @for (o of organos(); track o.membresiaId) {
            <li class="flex flex-wrap items-center gap-2">
              {{ nombresRol[o.rol] }}: {{ o.nombreCompleto }} ({{ o.email }})
              @if (o.correoSuprimido) {
                <span class="text-sm tc-error">Correo suprimido</span>
                <button mat-button type="button" (click)="quitarSupresion(o)">Volver a enviarle correos</button>
              }
              <button mat-button type="button" (click)="retirar(o)">Retirar</button>
            </li>
          } @empty {
            <li>Sin consejeros ni revisor fiscal registrados.</li>
          }
        </ul>
      </section>

      <section class="mt-6" aria-labelledby="actas">
        <h2 id="actas" class="text-lg">Actas de nombramiento</h2>
        <ul class="m-0 list-none p-0">
          @for (a of actas(); track a.id) {
            <li>{{ a.titulo }} · {{ a.creadoEn | date: 'dd/MM/yyyy' }} · {{ a.archivo.nombre }}</li>
          } @empty {
            <li>No hay actas cargadas.</li>
          }
        </ul>
        <form class="mt-2 flex max-w-xl flex-col gap-1" (ngSubmit)="subirActa()">
          <mat-form-field>
            <mat-label>Título del acta</mat-label>
            <input matInput name="tituloActa" [(ngModel)]="tituloActa" required maxlength="200" />
          </mat-form-field>
          <mat-checkbox name="visibleActa" [(ngModel)]="actaVisible">Visible para los residentes</mat-checkbox>
          <tc-campo-archivo etiqueta="Acta en PDF" accept="application/pdf" [obligatorio]="true" [(archivo)]="archivoActa" />
          <div>
            <button mat-stroked-button type="submit" class="mt-2" [disabled]="!archivoActa() || !tituloActa.trim()">
              Subir acta
            </button>
          </div>
        </form>
      </section>

      @if (actas().length > 0) {
        <section class="mt-6 grid gap-6 md:grid-cols-2">
          <form class="flex flex-col gap-1" (ngSubmit)="registrarConsejero()" aria-labelledby="consejero">
            <h2 id="consejero" class="text-lg">Registrar consejero</h2>
            <p class="m-0 text-sm">Debe ser propietario activo del conjunto.</p>
            <mat-form-field>
              <mat-label>Propietario</mat-label>
              <mat-select name="propietario" [(ngModel)]="consejero.usuarioId" required>
                @for (p of propietarios(); track p.membresiaId) {
                  <mat-option [value]="p.usuarioId">{{ p.nombreCompleto }} · {{ p.unidad }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Acta</mat-label>
              <mat-select name="actaConsejero" [(ngModel)]="consejero.actaId" required>
                @for (a of actas(); track a.id) {
                  <mat-option [value]="a.id">{{ a.titulo }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <div>
              <button mat-flat-button type="submit" [disabled]="!consejero.usuarioId || !consejero.actaId">Registrar</button>
            </div>
          </form>

          <form class="flex flex-col gap-1" (ngSubmit)="registrarRevisor()" aria-labelledby="revisor">
            <h2 id="revisor" class="text-lg">Registrar revisor fiscal</h2>
            <mat-form-field>
              <mat-label>Nombre completo</mat-label>
              <input matInput name="nombreRevisor" [(ngModel)]="revisor.nombreCompleto" required maxlength="200" />
            </mat-form-field>
            <mat-form-field>
              <mat-label>Correo electrónico</mat-label>
              <input matInput type="email" name="emailRevisor" [(ngModel)]="revisor.email" required />
            </mat-form-field>
            <mat-form-field>
              <mat-label>Acta</mat-label>
              <mat-select name="actaRevisor" [(ngModel)]="revisor.actaId" required>
                @for (a of actas(); track a.id) {
                  <mat-option [value]="a.id">{{ a.titulo }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <div>
              <button
                mat-flat-button
                type="submit"
                [disabled]="!revisor.nombreCompleto.trim() || !revisor.email.trim() || !revisor.actaId"
              >
                Registrar
              </button>
            </div>
          </form>
        </section>
      } @else {
        <p class="tc-nota mt-4" role="note">
          Para registrar consejeros o el revisor fiscal, primero sube el acta de la asamblea que los
          nombró.
        </p>
      }
    }
  `,
})
export class ConjuntoDetalle {
  readonly conjuntoId = input.required<string>();

  private readonly api = inject(PlataformaApi);
  private readonly avisos = inject(MatSnackBar);

  protected readonly nombresRol = NOMBRE_ROL;
  protected readonly conjunto = signal<Conjunto | null>(null);
  protected readonly actas = signal<Documento[]>([]);
  protected readonly organos = signal<Miembro[]>([]);
  protected readonly propietarios = signal<Miembro[]>([]);
  protected readonly pasos = signal<PrimerosPasos | null>(null);
  protected readonly textosPasos = TEXTOS_CONJUNTO_PLATAFORMA;
  protected readonly archivoActa = signal<File | null>(null);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  protected tituloActa = '';
  protected actaVisible = true;
  protected consejero = { usuarioId: '', actaId: '' };
  protected revisor = { nombreCompleto: '', email: '', actaId: '' };

  constructor() {
    effect(() => void this.cargar(this.conjuntoId()));
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [conjunto, actas, organos, propietarios, pasos] = await Promise.all([
        this.api.conjunto(id),
        this.api.actas(id),
        this.api.organos(id),
        this.api.propietarios(id),
        this.api.primerosPasosConjunto(id).catch(() => null),
      ]);
      this.pasos.set(pasos);
      this.conjunto.set(conjunto);
      this.actas.set(actas);
      this.organos.set(organos);
      this.propietarios.set(propietarios);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async subirActa(): Promise<void> {
    const archivo = this.archivoActa();
    if (!archivo) return;
    const ok = await this.accion(
      () => this.api.subirActa(this.conjuntoId(), archivo, this.tituloActa.trim(), this.actaVisible),
      'Acta cargada.',
    );
    if (ok) {
      this.tituloActa = '';
      this.archivoActa.set(null);
    }
  }

  protected async registrarConsejero(): Promise<void> {
    const ok = await this.accion(() => this.api.registrarConsejero(this.conjuntoId(), this.consejero), 'Consejero registrado.');
    if (ok) this.consejero = { usuarioId: '', actaId: '' };
  }

  protected async registrarRevisor(): Promise<void> {
    const ok = await this.accion(
      () =>
        this.api.registrarRevisor(this.conjuntoId(), {
          nombreCompleto: this.revisor.nombreCompleto.trim(),
          email: this.revisor.email.trim().toLowerCase(),
          actaId: this.revisor.actaId,
        }),
      'Revisor fiscal registrado; recibirá la invitación por correo.',
    );
    if (ok) this.revisor = { nombreCompleto: '', email: '', actaId: '' };
  }

  protected async retirar(o: Miembro): Promise<void> {
    await this.accion(() => this.api.retirarOrgano(this.conjuntoId(), o.membresiaId), 'Retiro registrado.');
  }

  protected async quitarSupresion(o: Miembro): Promise<void> {
    await this.accion(() => this.api.quitarSupresionCorreo(o.email), 'El correo volverá a recibir mensajes.');
  }

  private async accion(ejecutar: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    try {
      await ejecutar();
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
      await this.cargar(this.conjuntoId());
      return true;
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    }
  }
}
