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
import { CampoArchivo } from '../../shared/campo-archivo';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL } from '../../shared/etiquetas';
import { ListaPasos } from '../../shared/primeros-pasos/lista-pasos';
import { TEXTOS_CONJUNTO_PLATAFORMA } from '../../shared/primeros-pasos/textos';
import { Vacio } from '../../shared/vacio';
import { SeccionSuscripcion } from './seccion-suscripcion';

/**
 * SUPER_ADMIN: suscripción, actas de nombramiento, consejo de administración y revisor fiscal de un
 * conjunto.
 */
@Component({
  selector: 'tc-conjunto-detalle',
  imports: [
    CampoArchivo,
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
    Vacio,
  ],
  template: `
    <div class="mb-3">
      <a mat-button routerLink="/plataforma/conjuntos">
        <mat-icon aria-hidden="true">arrow_back</mat-icon> Conjuntos
      </a>
    </div>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (conjunto(); as c) {
      <header class="tc-hero-entidad">
        <div class="flex flex-wrap items-start justify-between gap-4">
          <div class="flex min-w-0 items-start gap-4">
            <span class="tc-monograma" aria-hidden="true">{{ iniciales(c.nombre) }}</span>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2.5">
                <h1 class="tc-titulo-pagina !m-0">{{ c.nombre }}</h1>
                <span
                  class="tc-pastilla tc-estado-punto"
                  [class.tc-ok]="c.etapa === 'EN_OPERACION'"
                  [class.tc-espera]="c.etapa !== 'EN_OPERACION'"
                >
                  {{ c.etapa === 'EN_OPERACION' ? 'En operación' : 'Configuración inicial' }}
                </span>
              </div>
              <p class="tc-secundario mb-0 mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                <span>NIT {{ c.nit }}</span>
                @if (c.ciudad) {
                  <span>· {{ c.direccion ? c.direccion + ', ' : '' }}{{ c.ciudad }}</span>
                }
              </p>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="tc-pastilla">{{ organos().length }} en órganos</span>
            <span class="tc-pastilla">{{ actas().length }} actas</span>
          </div>
        </div>
        <nav class="tc-anclas" aria-label="Secciones del conjunto">
          <a href="#suscripcion"><mat-icon aria-hidden="true">receipt</mat-icon> Suscripción</a>
          <a href="#condiciones-negociadas"
            ><mat-icon aria-hidden="true">handshake</mat-icon> Condiciones</a
          >
          <a href="#facturas-suscripcion"
            ><mat-icon aria-hidden="true">receipt_long</mat-icon> Facturas</a
          >
          <a href="#organos"><mat-icon aria-hidden="true">groups</mat-icon> Consejo y revisoría</a>
          <a href="#actas"><mat-icon aria-hidden="true">description</mat-icon> Actas</a>
        </nav>
      </header>

      @if (c.etapa === 'CONFIGURACION_INICIAL' && pasos(); as p) {
        <section class="tc-panel" aria-labelledby="primeros-pasos">
          <div class="tc-panel-cabecera">
            <span class="tc-panel-icono" aria-hidden="true"><mat-icon>checklist</mat-icon></span>
            <h2 id="primeros-pasos">Primeros pasos del conjunto</h2>
          </div>
          <tc-lista-pasos [pasos]="p.pasos" [textos]="textosPasos" quienPuede="TUCASA" />
        </section>
      }

      <tc-seccion-suscripcion [conjuntoId]="c.id" />

      <section class="tc-panel" id="organos" aria-labelledby="titulo-organos">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>groups</mat-icon></span>
          <div class="min-w-0 flex-1">
            <h2 id="titulo-organos">Consejo y revisoría fiscal</h2>
            <p class="tc-secundario m-0 mt-0.5 text-sm">
              La administración del conjunto registra el consejo con el acta en «Miembros del
              consejo»; el primero lo validas en
              <a routerLink="/plataforma/cambios-consejo" class="font-medium underline"
                >Cambios de consejo</a
              >. Aquí puedes registrarlo directamente si hace falta.
            </p>
          </div>
          <span class="tc-pastilla tc-ok">{{ organos().length }} activos</span>
        </div>

        @if (organos().length > 0) {
          <ul class="tc-lista-entidades">
            @for (o of organos(); track o.membresiaId) {
              <li class="tc-entidad-fila">
                <div class="flex min-w-0 items-center gap-3">
                  <span class="tc-avatar-sm" aria-hidden="true">{{
                    iniciales(o.nombreCompleto)
                  }}</span>
                  <div class="min-w-0">
                    <p class="m-0 flex flex-wrap items-center gap-2 font-semibold">
                      <span>{{ o.nombreCompleto }}</span>
                      <span
                        class="tc-pastilla"
                        [class.tc-info]="o.rol === 'REVISOR_FISCAL'"
                        [class.tc-ok]="o.rol !== 'REVISOR_FISCAL'"
                        >{{ nombresRol[o.rol] }}</span
                      >
                      @if (o.correoSuprimido) {
                        <span class="tc-pastilla tc-mal">Correo suprimido</span>
                      }
                    </p>
                    <p class="tc-secundario m-0 text-sm [overflow-wrap:anywhere]">{{ o.email }}</p>
                  </div>
                </div>
                <div class="flex flex-wrap items-center gap-1">
                  @if (o.correoSuprimido) {
                    <button mat-stroked-button type="button" (click)="quitarSupresion(o)">
                      Volver a enviarle correos
                    </button>
                  }
                  <button mat-button type="button" (click)="retirar(o)">Retirar</button>
                </div>
              </li>
            }
          </ul>
        } @else {
          <tc-vacio icono="groups">Sin consejeros ni revisor fiscal registrados.</tc-vacio>
        }
      </section>

      <section class="tc-panel" id="actas" aria-labelledby="titulo-actas">
        <div class="tc-panel-cabecera">
          <span class="tc-panel-icono" aria-hidden="true"><mat-icon>description</mat-icon></span>
          <div class="min-w-0 flex-1">
            <h2 id="titulo-actas">Actas de nombramiento</h2>
            <p class="tc-secundario m-0 mt-0.5 text-sm">
              Soportes en PDF de asamblea que respaldan los nombramientos del consejo y la
              revisoría fiscal.
            </p>
          </div>
          <span class="tc-pastilla">{{ actas().length }} cargadas</span>
        </div>

        <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.95fr)]">
          <div>
            @if (actas().length > 0) {
              <ul class="tc-lista-entidades">
                @for (a of actas(); track a.id) {
                  <li class="tc-entidad-fila">
                    <div class="flex min-w-0 items-center gap-3">
                      <span class="tc-doc-icono" aria-hidden="true">
                        <mat-icon>picture_as_pdf</mat-icon>
                      </span>
                      <div class="min-w-0">
                        <p class="m-0 font-semibold [overflow-wrap:anywhere]">{{ a.titulo }}</p>
                        <p class="tc-secundario m-0 text-xs [overflow-wrap:anywhere]">
                          {{ a.creadoEn | date: 'dd/MM/yyyy' }} · {{ a.archivo.nombre }}
                        </p>
                      </div>
                    </div>
                  </li>
                }
              </ul>
            } @else {
              <tc-vacio icono="description">No hay actas cargadas.</tc-vacio>
            }
          </div>

          <form
            class="flex flex-col gap-1 rounded-2xl border border-solid bg-[var(--mat-sys-surface-container-low)] p-4"
            (ngSubmit)="subirActa()"
          >
            <h3 class="mb-2 mt-0 text-base font-semibold">Subir nueva acta</h3>
            <mat-form-field>
              <mat-label>Título del acta</mat-label>
              <input matInput name="tituloActa" [(ngModel)]="tituloActa" required maxlength="200" />
            </mat-form-field>
            <mat-checkbox name="visibleActa" [(ngModel)]="actaVisible"
              >Visible para los residentes</mat-checkbox
            >
            <tc-campo-archivo
              etiqueta="Acta en PDF"
              accept="application/pdf"
              [obligatorio]="true"
              [(archivo)]="archivoActa"
            />
            <div class="pt-2">
              <button
                mat-flat-button
                type="submit"
                [disabled]="!archivoActa() || !tituloActa.trim()"
              >
                <mat-icon aria-hidden="true">upload_file</mat-icon>
                Subir acta
              </button>
            </div>
          </form>
        </div>
      </section>

      @if (actas().length > 0) {
        <section class="grid gap-5 md:grid-cols-2">
          <form
            class="tc-panel !mb-0 flex flex-col gap-1"
            (ngSubmit)="registrarConsejero()"
            aria-labelledby="consejero"
          >
            <div class="tc-panel-cabecera">
              <span class="tc-panel-icono" aria-hidden="true"><mat-icon>person_add</mat-icon></span>
              <div>
                <h2 id="consejero">Registrar consejero</h2>
                <p class="tc-secundario m-0 text-sm">Debe ser propietario activo del conjunto.</p>
              </div>
            </div>
            <mat-form-field>
              <mat-label>Propietario</mat-label>
              <mat-select name="propietario" [(ngModel)]="consejero.usuarioId" required>
                @for (p of propietarios(); track p.membresiaId) {
                  <mat-option [value]="p.usuarioId"
                    >{{ p.nombreCompleto }} · {{ p.unidad }}</mat-option
                  >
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
            <div class="pt-1">
              <button
                mat-flat-button
                type="submit"
                [disabled]="!consejero.usuarioId || !consejero.actaId"
              >
                Registrar
              </button>
            </div>
          </form>

          <form
            class="tc-panel !mb-0 flex flex-col gap-1"
            (ngSubmit)="registrarRevisor()"
            aria-labelledby="revisor"
          >
            <div class="tc-panel-cabecera">
              <span class="tc-panel-icono" aria-hidden="true"
                ><mat-icon>verified_user</mat-icon></span
              >
              <div>
                <h2 id="revisor">Registrar revisor fiscal</h2>
                <p class="tc-secundario m-0 text-sm">
                  Recibirá la invitación directamente en su correo.
                </p>
              </div>
            </div>
            <mat-form-field>
              <mat-label>Nombre completo</mat-label>
              <input
                matInput
                name="nombreRevisor"
                [(ngModel)]="revisor.nombreCompleto"
                required
                maxlength="200"
              />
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
            <div class="pt-1">
              <button
                mat-flat-button
                type="submit"
                [disabled]="
                  !revisor.nombreCompleto.trim() || !revisor.email.trim() || !revisor.actaId
                "
              >
                Registrar
              </button>
            </div>
          </form>
        </section>
      } @else {
        <div class="tc-nota" role="note">
          <mat-icon aria-hidden="true">info</mat-icon>
          <p>
            Para registrar consejeros o el revisor fiscal, primero sube el acta de la asamblea que los
            nombró.
          </p>
        </div>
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

  protected iniciales(nombre: string): string {
    const partes = nombre.trim().split(/\s+/).filter(Boolean);
    return partes.length >= 2
      ? `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase()
      : (partes[0]?.slice(0, 2).toUpperCase() ?? 'TC');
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
    const ok = await this.accion(
      () => this.api.registrarConsejero(this.conjuntoId(), this.consejero),
      'Consejero registrado.',
    );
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

  protected async retirar(miembro: Miembro): Promise<void> {
    await this.accion(
      () => this.api.retirarOrgano(this.conjuntoId(), miembro.membresiaId),
      'Miembro retirado.',
    );
  }

  protected async quitarSupresion(miembro: Miembro): Promise<void> {
    await this.accion(
      () => this.api.quitarSupresionCorreo(miembro.email),
      'Correos rehabilitados.',
    );
  }

  private async accion(ejecutar: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    try {
      await ejecutar();
      this.avisos.open(mensaje, 'Cerrar', { duration: 4000 });
      await this.cargar(this.conjuntoId());
      return true;
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    }
  }
}
