import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import {
  type AbstractControl,
  NonNullableFormBuilder,
  ReactiveFormsModule,
  type ValidationErrors,
  Validators,
} from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { PortadaVitrina } from './portada-vitrina';
import { ColorPagina } from './color-pagina';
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
import { ColorPortalService } from '../../core/conjunto/color-portal.service';
import { AVISO_ERROR, errorEnCampo, mensajeDeError } from '../../shared/errores';
import { correoConDominio, VALIDACION } from '../../shared/validacion';
import { whatsappLegible } from '../../shared/whatsapp';
import { whatsappValido } from '../../shared/whatsapp-campo';
import { RevisionAnuncios } from '../anuncios/revision-anuncios';
import { FotosVitrina } from './fotos-vitrina';
import { Vacantes } from './vacantes';

/** Lo mismo que exige la API para publicar. */
const MIN_DESCRIPCION = 40;
const DIRECCION_WEB = /^[a-z0-9]([a-z0-9-]{1,58}[a-z0-9])$/;
/** Números con espacios, guiones, puntos, paréntesis, «+» inicial y extensión final (la regla de la API). */
const TELEFONO = /^\+?[0-9][0-9\s().-]*(?:\s*(?:ext\.?|x)\s*[0-9]{1,6})?$/i;

/**
 * Teléfono de contacto que sirve para marcar. Solo se valida al escribirlo: un teléfono guardado
 * antes de esta regla no impide guardar los demás campos (la API hace lo mismo).
 */
export function telefonoContactoValido(control: AbstractControl): ValidationErrors | null {
  const valor = String(control.value ?? '').trim();
  if (!valor || control.pristine) return null;
  const principal = valor.split(/ext|x/i)[0];
  return TELEFONO.test(valor) && (principal.match(/[0-9]/g)?.length ?? 0) >= 7
    ? null
    : { telefono: 'Escribe solo números, por ejemplo 601 234 5678 (puede terminar en «ext 12»).' };
}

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
    ColorPagina,
    PortadaVitrina,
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
      @if (v.publicada && enlacePublico(); as enlace) {
        <div
          class="tc-aviso flex max-w-3xl flex-wrap items-center justify-between gap-3"
          role="status"
        >
          <p class="m-0 min-w-0 [overflow-wrap:anywhere]">
            Publicada en
            <a [href]="enlace" target="_blank" rel="noopener">{{ enlace }}</a>
          </p>
          <a mat-flat-button [href]="enlace" target="_blank" rel="noopener">
            <mat-icon>open_in_new</mat-icon> Abrir la página pública
          </a>
        </div>
      } @else {
        <p class="tc-aviso max-w-3xl" role="status">
          @if (v.publicada) {
            Publicada en /c/{{ v.direccionWeb }}
          } @else if (v.guardada) {
            Sin publicar: nadie fuera del portal la ve.
          } @else {
            Aún no la has creado. Completa la ficha y guárdala; publícala cuando esté lista.
          }
        </p>
      }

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
              <mat-label>Lema (opcional)</mat-label>
              <input matInput formControlName="lema" maxlength="140" />
              <mat-hint>Frase corta bajo el nombre del conjunto, en el encabezado</mat-hint>
              <mat-hint align="end">{{ ficha.controls.lema.value.length }} / 140</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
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
            <mat-form-field>
              <mat-label>Horario de atención de la administración (uno por línea)</mat-label>
              <textarea matInput formControlName="horarioAtencion" rows="3"></textarea>
              <mat-hint>Por ejemplo: Lunes a viernes: 8:00 a. m. a 5:00 p. m.</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Cómo es el sector</mat-label>
              <textarea matInput formControlName="sector" rows="3" maxlength="1500"></textarea>
              <mat-hint>Transporte, comercio, colegios y parques cercanos</mat-hint>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <div class="flex flex-wrap items-center gap-x-6 gap-y-1">
              <mat-form-field class="tc-campo-anio">
                <mat-label>Año de construcción (opcional)</mat-label>
                <input
                  matInput
                  type="number"
                  inputmode="numeric"
                  formControlName="anioConstruccion"
                  min="1900"
                  [max]="anioActual"
                />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-checkbox formControlName="mostrarTotalUnidades">
                Mostrar el total de viviendas
              </mat-checkbox>
            </div>
            <p class="tc-secundario mb-2 mt-0 text-sm">
              El total de viviendas lo calcula tuCasa con los apartamentos y casas activos del
              conjunto.
            </p>
            <fieldset class="tc-documentos-publicos">
              <legend>Documentos para descargar en la página</legend>
              @for (d of v.documentosPublicables; track d.id) {
                <mat-checkbox
                  [checked]="documentoElegido(d.id)"
                  [disabled]="!v.puedeEditar"
                  (change)="elegirDocumento(d.id, $event.checked)"
                >
                  {{ d.titulo }}
                </mat-checkbox>
              } @empty {
                <p class="tc-secundario m-0">
                  Sube el reglamento de propiedad horizontal o el manual de convivencia en
                  Documentos para poder publicarlos aquí.
                </p>
              }
            </fieldset>
            <tc-color-pagina formControlName="colorPrincipal" />
            <mat-checkbox formControlName="usarColorEnPortal">
              Usar el color del conjunto en el portal de residentes
            </mat-checkbox>
            <p class="tc-secundario mb-2 mt-0 ps-10 text-sm">
              Botones, enlaces y selecciones del portal toman este color para todas las personas del
              conjunto. Si el color no se lee bien sobre el fondo, tuCasa lo ajusta.
            </p>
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
            <mat-form-field>
              <mat-label>WhatsApp de contacto</mat-label>
              <input
                matInput
                type="tel"
                formControlName="whatsappContacto"
                maxlength="20"
                autocomplete="off"
              />
              <mat-hint
                >Celular de 10 cifras o con indicativo, por ejemplo +57 300 123 4567. La página
                muestra un botón para escribir por WhatsApp.</mat-hint
              >
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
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
        <mat-tab label="Portada y fotos">
          <tc-portada-vitrina [vitrina]="v" (cambio)="vitrina.set($event)" />
          <h2 class="tc-titulo-seccion mb-0 mt-6">Fotos</h2>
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
  styles: `
    .tc-campo-anio {
      width: 16rem;
      max-width: 100%;
    }
    .tc-documentos-publicos {
      display: grid;
      gap: 0.25rem;
      margin: 0.5rem 0;
      padding: 0.75rem 1rem;
      border: 1px solid var(--mat-sys-outline-variant);
      border-radius: var(--mat-sys-corner-medium);
      legend {
        padding-inline: 0.25rem;
        font: var(--mat-sys-title-small);
      }
    }
  `,
})
export class PaginaVitrina {
  private readonly api = inject(VitrinaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly base = inject(CONFIGURACION).paginaPublicaUrl;
  private readonly colorPortal = inject(ColorPortalService);
  protected readonly anioActual = new Date().getFullYear();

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
    telefonoContacto: [
      '',
      [Validators.minLength(7), Validators.maxLength(20), telefonoContactoValido],
    ],
    mostrarDireccion: [true],
    publicada: [false],
    horarioAtencion: [''],
    sector: ['', Validators.maxLength(1500)],
    documentosPublicos: [[] as string[]],
    colorPrincipal: [''],
    lema: ['', Validators.maxLength(140)],
    whatsappContacto: ['', [Validators.maxLength(20), whatsappValido]],
    anioConstruccion: [
      null as number | null,
      [Validators.min(1900), Validators.max(this.anioActual), Validators.pattern(/^\d+$/)],
    ],
    mostrarTotalUnidades: [false],
    usarColorEnPortal: [false],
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
      horarioAtencion: v.horarioAtencion.join('\n'),
      sector: v.sector,
      documentosPublicos: v.documentosPublicos,
      colorPrincipal: v.colorPrincipal ?? '',
      lema: v.lema ?? '',
      whatsappContacto: whatsappLegible(v.whatsappContacto),
      anioConstruccion: v.anioConstruccion ?? null,
      mostrarTotalUnidades: v.mostrarTotalUnidades,
      usarColorEnPortal: v.usarColorEnPortal,
    });
    this.exigirAlPublicar();
    if (v.puedeEditar) this.ficha.enable();
    else this.ficha.disable();
  }

  protected documentoElegido(id: string): boolean {
    return this.ficha.controls.documentosPublicos.value.includes(id);
  }

  protected elegirDocumento(id: string, elegido: boolean): void {
    const actuales = this.ficha.controls.documentosPublicos.value.filter((d) => d !== id);
    this.ficha.controls.documentosPublicos.setValue(elegido ? [...actuales, id] : actuales);
    this.ficha.markAsDirty();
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
        horarioAtencion: f.horarioAtencion
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
        sector: f.sector.trim(),
        documentosPublicos: f.documentosPublicos,
        colorPrincipal: f.colorPrincipal || null,
        lema: f.lema.trim() || null,
        whatsappContacto: f.whatsappContacto.trim() || null,
        anioConstruccion:
          f.anioConstruccion === null || String(f.anioConstruccion) === ''
            ? null
            : Number(f.anioConstruccion),
        mostrarTotalUnidades: f.mostrarTotalUnidades,
        usarColorEnPortal: f.usarColorEnPortal,
      });
      const antes = this.vitrina();
      this.mostrar(v);
      // El acento del portal cambia en el acto si se activó, se quitó o cambió el color.
      if (
        antes?.usarColorEnPortal !== v.usarColorEnPortal ||
        (v.usarColorEnPortal && antes?.colorPrincipal !== v.colorPrincipal)
      ) {
        void this.colorPortal.recargar();
      }
      this.avisos.open(v.publicada ? 'Página publicada.' : 'Cambios guardados.', 'Cerrar', {
        duration: 4000,
      });
    } catch (e) {
      const c = this.ficha.controls;
      errorEnCampo(e, {
        LEMA_MUY_LARGO: c.lema,
        WHATSAPP_INVALIDO: c.whatsappContacto,
        ANIO_CONSTRUCCION_INVALIDO: c.anioConstruccion,
      });
      this.avisos.open(mensajeDeError(e), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
