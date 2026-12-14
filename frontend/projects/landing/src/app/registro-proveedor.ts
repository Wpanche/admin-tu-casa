import { ChangeDetectionStrategy, Component, inject, input, OnInit, signal } from '@angular/core';
import { MarcaConjunto } from './marca-conjunto';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { Title } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { MarcaVersion } from '../../../../src/app/core/version/marca-version';
import { VALIDACION } from '../../../../src/app/shared/validacion';
import { colorDelNavegador, HOST_TEMA_CONJUNTO } from './tema-conjunto';
import { mensajeDeError, noExiste, PublicoApi } from './publico-api';
import type { VitrinaPublica } from './tipos';
import { CampoArchivo } from '../../../../src/app/shared/campo-archivo';

/** NIT colombiano: de 5 a 15 dígitos, con o sin dígito de verificación separado por guion. */
const PATRON_NIT = /^[0-9]{5,15}(-[0-9])?$/;

/**
 * Registro de proveedores desde la página pública del conjunto («/c/<dirección>/proveedores»).
 * La administración revisa el RUT y, si lo aprueba, puede invitar al proveedor a licitar.
 */
@Component({
  selector: 'tc-registro-proveedor',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: HOST_TEMA_CONJUNTO,
  imports: [
    MarcaConjunto,
    CampoArchivo,
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MarcaVersion,
    RouterLink,
    VALIDACION,
  ],
  template: `
    <a class="tc-saltar" href="#contenido-registro">Saltar al contenido</a>
    <header class="tc-rp-barra">
      <div class="tc-rp-ancho flex items-center justify-between gap-3">
        <a class="tc-rp-marca min-w-0" [routerLink]="['/c', direccion()]">
          <tc-marca-conjunto [vitrina]="vitrina()" [direccion]="direccion()" />
        </a>
        <a mat-button class="shrink-0" [routerLink]="['/c', direccion()]" aria-label="Volver al conjunto">
          <mat-icon aria-hidden="true">arrow_back</mat-icon>
          Volver
        </a>
      </div>
    </header>

    <main id="contenido-registro" tabindex="-1" class="tc-rp-ancho outline-none">
      @if (cargando()) {
        <mat-progress-bar mode="indeterminate" aria-label="Cargando" />
      } @else if (inexistente()) {
        <h1 class="tc-rp-titulo">Esta página no está disponible</h1>
        <p>El conjunto no tiene una página pública con esta dirección o la retiró.</p>
        <a mat-flat-button routerLink="/">Conoce tuCasa</a>
      } @else if (recibido()) {
        <div class="tc-tarjeta tc-rp-exito">
          <span class="tc-icono-grupo tc-grupo-hogar" aria-hidden="true">
            <mat-icon>check_circle</mat-icon>
          </span>
          <h1 class="tc-rp-titulo">Recibimos tu registro</h1>
          <p class="tc-rp-texto" role="status">
            La administración de {{ vitrina()?.nombre }} revisará tus documentos y te escribirá al
            correo que registraste, tanto si te aprueba como si necesita algo más.
          </p>
          <a mat-stroked-button [routerLink]="['/c', direccion()]">Volver a la página del conjunto</a>
        </div>
      } @else if (vitrina(); as v) {
        <div class="tc-tarjeta tc-rp-caja">
          <p class="tc-eyebrow">Registro de proveedores</p>
          <h1 class="tc-rp-titulo">Regístrate como proveedor de {{ v.nombre }}</h1>
          <p class="tc-rp-texto">
            Con el registro aprobado, la administración puede invitarte a sus licitaciones. Ten a
            mano tu RUT en PDF; el certificado de cámara de comercio es opcional.
          </p>
          <form
            [formGroup]="formulario"
            (ngSubmit)="enviar()"
            class="tc-rp-formulario"
            aria-label="Registro de proveedor"
          >
          <div class="tc-rp-fila">
            <mat-form-field>
              <mat-label>Razón social o nombre</mat-label>
              <input
                matInput
                formControlName="nombre"
                maxlength="150"
                autocomplete="organization"
              />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>NIT</mat-label>
              <input matInput formControlName="nit" maxlength="20" inputmode="numeric" />
              <mat-hint>Con dígito de verificación, por ejemplo 900123456-7</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="tc-rp-fila">
            <mat-form-field>
              <mat-label>Persona de contacto</mat-label>
              <input
                matInput
                formControlName="contactoNombre"
                maxlength="120"
                autocomplete="name"
              />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Teléfono</mat-label>
              <input
                matInput
                type="tel"
                formControlName="telefono"
                maxlength="20"
                autocomplete="tel"
              />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <mat-form-field>
            <mat-label>Correo</mat-label>
            <input
              matInput
              type="email"
              formControlName="correo"
              maxlength="254"
              autocomplete="email"
            />
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Servicios que ofreces</mat-label>
            <textarea matInput formControlName="servicios" rows="4" maxlength="1000"></textarea>
            <mat-hint
              >Por ejemplo: mantenimiento de ascensores, jardinería, pintura de fachadas</mat-hint
            >
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="tc-rp-archivos">
            <tc-campo-archivo
              etiqueta="RUT (PDF)"
              accept="application/pdf"
              [obligatorio]="true"
              [(archivo)]="rut"
            />
            <tc-campo-archivo
              etiqueta="Cámara de comercio (opcional)"
              accept="application/pdf"
              [(archivo)]="camara"
            />
          </div>
          <mat-checkbox formControlName="autoriza">
            Autorizo a {{ v.nombre }} a tratar estos datos para evaluarme y contactarme como
            proveedor.
          </mat-checkbox>
          @if (error()) {
            <p class="tc-error" role="alert">{{ error() }}</p>
          }
          <div class="flex justify-end">
            <button
              mat-flat-button
              type="submit"
              [disabled]="enviando() || !rut() || !formulario.controls.autoriza.value"
            >
              Enviar registro
            </button>
          </div>
        </form>
        </div>
      } @else if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
    </main>

    <footer class="tc-rp-pie">
      <div class="tc-rp-ancho flex flex-wrap items-center justify-between gap-2">
        <span>Página publicada por la administración del conjunto.</span>
        <a routerLink="/">Hecha con tuCasa</a>
      </div>
    </footer>
    <tc-marca-version />
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      min-height: 100dvh;
      background: var(--mat-sys-surface-container-low);
      color: var(--mat-sys-on-surface);
    }
    .tc-rp-ancho {
      width: min(48rem, 100% - 2rem);
      margin-inline: auto;
    }
    main {
      flex: 1;
      padding-block: clamp(1.75rem, 1.25rem + 2.5vw, 3.25rem);
    }
    .tc-rp-barra {
      position: sticky;
      top: 0;
      z-index: 3;
      padding-block: 0.625rem;
      background: color-mix(in oklab, var(--mat-sys-surface) 88%, transparent);
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--mat-sys-outline-variant);
    }
    .tc-rp-marca {
      display: inline-flex;
      align-items: center;
      gap: 0.625rem;
      min-height: 2.75rem;
      font: var(--mat-sys-title-large);
      font-weight: 700;
      color: var(--mat-sys-on-surface);
      text-decoration: none;
      overflow-wrap: anywhere;
    }
    .tc-rp-titulo {
      margin: 0 0 0.75rem;
      font: var(--mat-sys-headline-medium);
      font-weight: 700;
      letter-spacing: -0.015em;
      text-wrap: balance;
      overflow-wrap: anywhere;
    }
    .tc-rp-texto {
      max-width: 65ch;
      margin: 0 0 1.5rem;
      color: var(--mat-sys-on-surface-variant);
      text-wrap: pretty;
    }
    .tc-rp-caja {
      box-sizing: border-box;
      min-width: 0;
      padding: clamp(1rem, 0.75rem + 1.5vw, 2rem);
      border-radius: var(--tc-radio-l);
    }
    .tc-rp-formulario {
      display: flex;
      flex-direction: column;
      gap: 0.35rem;
    }
    .tc-rp-exito {
      display: grid;
      justify-items: start;
      gap: 0.75rem;
      padding: 1.75rem;
      border-radius: var(--tc-radio-l);
      .tc-rp-titulo,
      .tc-rp-texto {
        margin-bottom: 0;
      }
    }
    .tc-rp-fila {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
      gap: 0 0.75rem;
    }
    .tc-rp-archivos {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
      gap: 0.75rem;
      margin-block: 0.5rem 1rem;
    }
    .tc-rp-pie {
      padding-block: 1.5rem 2.5rem;
      border-top: 1px solid var(--mat-sys-outline-variant);
      color: var(--mat-sys-on-surface-variant);
      a {
        color: var(--mat-sys-primary);
      }
    }
  `,
})
export class RegistroProveedorPagina implements OnInit {
  private readonly api = inject(PublicoApi);
  private readonly titulo = inject(Title);
  private readonly pintarNavegador = colorDelNavegador();

  /** Dirección web del conjunto (parámetro de la ruta). */
  readonly direccion = input.required<string>();

  protected readonly vitrina = signal<VitrinaPublica | null>(null);
  protected readonly cargando = signal(true);
  protected readonly inexistente = signal(false);
  protected readonly enviando = signal(false);
  protected readonly recibido = signal(false);
  protected readonly error = signal<string | null>(null);
  protected readonly rut = signal<File | null>(null);
  protected readonly camara = signal<File | null>(null);

  protected readonly formulario = inject(NonNullableFormBuilder).group({
    nombre: ['', [Validators.required, Validators.minLength(2), Validators.maxLength(150)]],
    nit: ['', [Validators.required, Validators.pattern(PATRON_NIT)]],
    contactoNombre: ['', [Validators.required, Validators.minLength(3), Validators.maxLength(120)]],
    telefono: ['', [Validators.required, Validators.minLength(7), Validators.maxLength(20)]],
    correo: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
    servicios: ['', [Validators.required, Validators.minLength(10), Validators.maxLength(1000)]],
    autoriza: [false, Validators.requiredTrue],
  });

  async ngOnInit(): Promise<void> {
    try {
      const v = await this.api.conjunto(this.direccion());
      this.vitrina.set(v);
      this.pintarNavegador(v.colorPrincipal);
      this.titulo.setTitle(`Registro de proveedores · ${v.nombre}`);
    } catch (e) {
      if (noExiste(e)) this.inexistente.set(true);
      else this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async enviar(): Promise<void> {
    const rut = this.rut();
    if (this.formulario.invalid || !rut) return;
    this.enviando.set(true);
    this.error.set(null);
    try {
      await this.api.registrarProveedor(this.direccion(), {
        ...this.formulario.getRawValue(),
        rut,
        camara: this.camara(),
      });
      this.recibido.set(true);
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.enviando.set(false);
    }
  }
}
