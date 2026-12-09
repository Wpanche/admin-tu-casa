import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTabsModule } from '@angular/material/tabs';
import type { Vitrina } from '../../core/api/tipos';
import { VitrinaApi } from '../../core/api/vitrina-api';
import { CONFIGURACION } from '../../core/config/configuracion';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { correoConDominio, VALIDACION } from '../../shared/validacion';
import { RevisionAnuncios } from '../anuncios/revision-anuncios';
import { FotosVitrina } from './fotos-vitrina';
import { Vacantes } from './vacantes';

/** Lo mismo que exige la API para publicar. */
const MIN_DESCRIPCION = 40;
const DIRECCION_WEB = /^[a-z0-9]([a-z0-9-]{1,58}[a-z0-9])$/;

/**
 * Página pública del conjunto: lo que la administración publica en el dominio principal de
 * tuCasa (ficha, fotos y vacantes). El consejo y los órganos de control la consultan.
 */
@Component({
  selector: 'tc-vitrina',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSlideToggleModule,
    MatTabsModule,
    VALIDACION,
    FotosVitrina,
    Vacantes,
    RevisionAnuncios,
  ],
  template: `
    <h1 class="text-2xl">Página pública del conjunto</h1>
    <p class="tc-secundario max-w-3xl">
      Lo que publiques aquí lo ve cualquier persona, sin iniciar sesión: futuros residentes,
      proveedores y personas que buscan empleo. No publiques datos de residentes.
    </p>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (vitrina(); as v) {
      <p class="tc-aviso max-w-3xl" role="status">
        @if (v.publicada) {
          Publicada en
          @if (enlacePublico(); as enlace) {
            <a [href]="enlace" target="_blank" rel="noopener">{{ enlace }}</a>
          } @else {
            /c/{{ v.direccionWeb }}
          }
        } @else if (v.guardada) {
          Sin publicar: nadie fuera del portal la ve.
        } @else {
          Aún no la has creado. Completa la ficha y guárdala; publícala cuando esté lista.
        }
      </p>

      <mat-tab-group mat-stretch-tabs="false">
        <mat-tab label="Ficha">
          <form
            [formGroup]="ficha"
            (ngSubmit)="guardar()"
            class="flex max-w-3xl flex-col gap-1 pt-4"
          >
            <div class="flex flex-wrap gap-3">
              <mat-form-field class="flex-1">
                <mat-label>Dirección web</mat-label>
                <span matTextPrefix>/c/</span>
                <input matInput formControlName="direccionWeb" maxlength="60" />
                <mat-hint>Minúsculas sin tildes, números y guiones</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-form-field>
              <mat-label>Descripción</mat-label>
              <textarea matInput formControlName="descripcion" rows="5" maxlength="4000"></textarea>
              <mat-hint
                >Cómo es el conjunto, dónde queda, qué lo hace buen lugar para vivir</mat-hint
              >
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Servicios y zonas comunes (uno por línea)</mat-label>
              <textarea matInput formControlName="servicios" rows="5"></textarea>
              <mat-hint
                >Por ejemplo: Piscina, Portería 24 horas, Parqueadero de visitantes</mat-hint
              >
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div class="flex flex-wrap gap-3">
              <mat-form-field class="flex-1">
                <mat-label>Correo de contacto</mat-label>
                <input matInput type="email" formControlName="correoContacto" maxlength="254" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field class="flex-1">
                <mat-label>Teléfono de contacto</mat-label>
                <input matInput type="tel" formControlName="telefonoContacto" maxlength="20" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <mat-checkbox formControlName="mostrarDireccion">
              Mostrar la dirección del conjunto ({{ v.direccionConjunto }}, {{ v.ciudad }})
            </mat-checkbox>
            <mat-slide-toggle formControlName="publicada" class="my-2">
              Publicar la página
            </mat-slide-toggle>
            @if (v.puedeEditar) {
              <div class="flex flex-wrap items-center gap-3">
                <button mat-flat-button type="submit" [disabled]="ocupado()">Guardar</button>
              </div>
            }
          </form>
        </mat-tab>
        <mat-tab label="Fotos">
          <tc-fotos-vitrina [vitrina]="v" (cambio)="vitrina.set($event)" />
        </mat-tab>
        <mat-tab label="Empleos">
          <tc-vacantes [vitrina]="v" (cambio)="vitrina.set($event)" />
        </mat-tab>
        <mat-tab label="Arriendos y ventas">
          <ng-template matTabContent>
            <tc-revision-anuncios [esAdmin]="v.puedeEditar" />
          </ng-template>
        </mat-tab>
      </mat-tab-group>
    }
  `,
})
export class PaginaVitrina {
  private readonly api = inject(VitrinaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly base = inject(CONFIGURACION).paginaPublicaUrl;

  protected readonly vitrina = signal<Vitrina | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly enlacePublico = computed(() => {
    const v = this.vitrina();
    return v && this.base ? `${this.base}/c/${v.direccionWeb}` : null;
  });

  protected readonly ficha = inject(NonNullableFormBuilder).group({
    direccionWeb: ['', [Validators.required, Validators.pattern(DIRECCION_WEB)]],
    descripcion: ['', Validators.maxLength(4000)],
    servicios: [''],
    correoContacto: ['', [correoConDominio, Validators.maxLength(254)]],
    telefonoContacto: ['', [Validators.minLength(7), Validators.maxLength(20)]],
    mostrarDireccion: [true],
    publicada: [false],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
    // Para publicar hacen falta descripción y contacto (la API lo exige igual).
    this.ficha.controls.publicada.valueChanges.subscribe(() => this.exigirAlPublicar());
  }

  private exigirAlPublicar(): void {
    const { descripcion } = this.ficha.controls;
    descripcion.setValidators(
      this.ficha.controls.publicada.value
        ? [Validators.required, Validators.minLength(MIN_DESCRIPCION), Validators.maxLength(4000)]
        : [Validators.maxLength(4000)],
    );
    descripcion.updateValueAndValidity({ emitEvent: false });
  }

  private mostrar(v: Vitrina): void {
    this.vitrina.set(v);
    this.ficha.reset({
      direccionWeb: v.direccionWeb,
      descripcion: v.descripcion,
      servicios: v.servicios.join('\n'),
      correoContacto: v.correoContacto ?? '',
      telefonoContacto: v.telefonoContacto ?? '',
      mostrarDireccion: v.mostrarDireccion,
      publicada: v.publicada,
    });
    this.exigirAlPublicar();
    if (v.puedeEditar) this.ficha.enable();
    else this.ficha.disable();
  }

  protected async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.mostrar(await this.api.consultar());
    } catch (e) {
      this.error.set(mensajeDeError(e));
    } finally {
      this.cargando.set(false);
    }
  }

  protected async guardar(): Promise<void> {
    if (this.ficha.invalid) return;
    const f = this.ficha.getRawValue();
    this.ocupado.set(true);
    try {
      const v = await this.api.guardar({
        direccionWeb: f.direccionWeb.trim().toLowerCase(),
        publicada: f.publicada,
        descripcion: f.descripcion.trim(),
        servicios: f.servicios
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
        mostrarDireccion: f.mostrarDireccion,
        correoContacto: f.correoContacto.trim() || null,
        telefonoContacto: f.telefonoContacto.trim() || null,
      });
      this.mostrar(v);
      this.avisos.open(v.publicada ? 'Página publicada.' : 'Cambios guardados.', 'Cerrar', {
        duration: 4000,
      });
    } catch (e) {
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
