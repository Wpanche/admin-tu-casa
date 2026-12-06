import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { GestionApi } from '../../core/api/gestion-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type { Documento, Expediente as ExpedienteProceso } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import {
  NOMBRE_ACTUACION,
  NOMBRE_ESTADO_SANCION,
  NOMBRE_ORGANO,
  NOMBRE_ORIGEN_SANCION,
} from '../../shared/etiquetas';
import { aFechaLocal } from '../../shared/fechas';
import { pesos } from '../parqueaderos/estado-celda';
import { unidadesPropias } from '../visitas/unidades-propias';
import { VALIDACION } from '../../shared/validacion';

type ActuacionConTexto = 'descargos' | 'pruebas' | 'recurso';

const TITULO_ACTUACION: Record<ActuacionConTexto, string> = {
  descargos: 'Presentar descargos',
  pruebas: 'Agregar una prueba',
  recurso: 'Interponer recurso de reposición',
};

/**
 * Expediente de un proceso de convivencia: actuaciones en orden, votación del consejo o
 * decisión de la asamblea, descargos y recurso de la unidad, y los PDF de citación y decisión.
 */
@Component({
  selector: 'tc-expediente',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatButtonToggleModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <a mat-button routerLink="/convivencia"><mat-icon>arrow_back</mat-icon> Convivencia</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (expediente(); as e) {
      <h1 class="text-2xl">
        <span class="font-mono">{{ e.proceso.radicado }}</span> · {{ e.proceso.unidadEtiqueta }}
      </h1>
      <dl class="grid max-w-3xl grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt class="font-medium">Estado</dt>
        <dd class="m-0">{{ estados[e.proceso.estado] }}</dd>
        <dt class="font-medium">Conducta</dt>
        <dd class="m-0">{{ e.proceso.conducta }} ({{ e.proceso.articulo }})</dd>
        <dt class="font-medium">Decide</dt>
        <dd class="m-0">{{ organos[e.proceso.organoDecisor] }}</dd>
        <dt class="font-medium">Origen</dt>
        <dd class="m-0">{{ origenes[e.proceso.origen] }}</dd>
        @if (e.proceso.plazoDescargos) {
          <dt class="font-medium">Plazo de descargos</dt>
          <dd class="m-0">{{ e.proceso.plazoDescargos | date: 'dd/MM/yyyy' }}</dd>
        }
        @if (e.proceso.plazoRecurso) {
          <dt class="font-medium">Plazo del recurso</dt>
          <dd class="m-0">{{ e.proceso.plazoRecurso | date: 'dd/MM/yyyy' }}</dd>
        }
        @if (e.proceso.valorMulta !== null) {
          <dt class="font-medium">Multa</dt>
          <dd class="m-0">
            {{ pesos(e.proceso.valorMulta) }}
            @if (e.proceso.estado === 'EN_FIRME') {
              ·
              {{
                e.proceso.cobrada
                  ? 'incluida en la cuenta de cobro'
                  : 'se incluye en la próxima cuenta de cobro'
              }}
            }
          </dd>
        }
        @if (e.proceso.diasRestriccion && e.proceso.estado !== 'ARCHIVADO') {
          <dt class="font-medium">Zonas comunes</dt>
          <dd class="m-0">
            @if (e.proceso.restriccionDesde) {
              Sin reservas de zonas no esenciales del
              {{ e.proceso.restriccionDesde | date: 'dd/MM/yyyy' }} al
              {{ e.proceso.restriccionHasta | date: 'dd/MM/yyyy' }}
            } @else {
              Sin reservas de zonas no esenciales durante {{ e.proceso.diasRestriccion }} días desde
              que la sanción quede en firme
            }
          </dd>
        }
      </dl>
      @if (e.proceso.estado === 'PENDIENTE_INSTANCIA') {
        <p class="tc-aviso max-w-3xl" role="status">
          No hay consejeros habilitados para decidir este proceso. Mientras la administración reabre
          la votación, lo remite a la asamblea o lo archiva, no corre ningún plazo contra la unidad.
        </p>
      }
      <p class="max-w-3xl whitespace-pre-line">{{ e.proceso.hechos }}</p>
      <div class="flex flex-wrap gap-2">
        @if (tiene('CITACION')) {
          <button mat-stroked-button type="button" (click)="pdf('citacion')">
            <mat-icon>picture_as_pdf</mat-icon> Citación
          </button>
        }
        @if (tiene('DECISION') || tiene('DECISION_RECURSO')) {
          <button mat-stroked-button type="button" (click)="pdf('decision')">
            <mat-icon>picture_as_pdf</mat-icon> Decisión
          </button>
        }
      </div>

      <h2 class="mt-6 text-lg">Actuaciones</h2>
      <ol class="m-0 flex max-w-3xl list-none flex-col gap-2 p-0">
        @for (a of e.actuaciones; track a.id) {
          <li class="rounded-lg border border-solid border-[var(--mat-sys-outline-variant)] p-3">
            <p class="m-0 text-sm">
              <strong>{{ actuaciones[a.tipo] }}</strong> · {{ a.fecha | date: 'dd/MM/yyyy HH:mm' }}
              @if (a.autorNombre) {
                · {{ a.autorNombre }}
              }
            </p>
            <p class="mb-0 mt-1 whitespace-pre-line">{{ a.texto }}</p>
            @if (a.tieneAdjunto) {
              <button mat-button type="button" (click)="adjunto(a.id)">
                <mat-icon>attach_file</mat-icon> Soporte
              </button>
            }
            @if (a.actaDocumentoId) {
              <button mat-button type="button" (click)="acta(a.actaDocumentoId)">
                <mat-icon>description</mat-icon> Acta
              </button>
            }
          </li>
        }
      </ol>

      @if (e.votos !== null && e.proceso.ronda) {
        <h2 class="mt-6 text-lg">Votación del consejo</h2>
        <p class="m-0 text-sm">
          {{ e.votos.length }} de {{ e.proceso.consejerosRequeridos }} consejeros han votado; decide
          la mayoría.
        </p>
        <ul class="max-w-3xl">
          @for (v of e.votos; track v.consejeroId) {
            <li>
              {{ v.consejeroNombre }}: <strong>{{ textoVoto(v.sancionar) }}</strong>
              @if (v.comentario) {
                — {{ v.comentario }}
              }
            </li>
          }
        </ul>
        @if (puedeVotar()) {
          <div class="flex flex-wrap gap-2">
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="votar(true)">
              {{ textoVoto(true) }}
            </button>
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="votar(false)">
              {{ textoVoto(false) }}
            </button>
          </div>
        }
      }

      <div class="mt-6 flex flex-wrap gap-2">
        @if (esAdmin() && e.proceso.estado === 'ABIERTO') {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="citar()">
            Citar a descargos
          </button>
        }
        @if (
          esAdmin() &&
          e.proceso.estado === 'CITADO_A_DESCARGOS' &&
          plazoVencido(e.proceso.plazoDescargos)
        ) {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="pasarADecision()">
            Pasar a decisión
          </button>
        }
        @if (puedeDescargos()) {
          <button mat-flat-button type="button" (click)="modo.set('descargos')">
            Presentar descargos
          </button>
        }
        @if (puedeRecurso()) {
          <button mat-flat-button type="button" (click)="modo.set('recurso')">
            Interponer recurso
          </button>
        }
        @if (puedeProbar()) {
          <button mat-stroked-button type="button" (click)="modo.set('pruebas')">
            Agregar prueba
          </button>
        }
        @if (pendienteInstancia()) {
          <button mat-flat-button type="button" [disabled]="ocupado()" (click)="reabrir()">
            Reabrir votación
          </button>
          <button mat-stroked-button type="button" (click)="remitiendo.set(true)">
            Remitir a la asamblea
          </button>
        }
        @if (esAdmin() && archivable()) {
          <button mat-button type="button" [disabled]="ocupado()" (click)="archivar()">
            Archivar
          </button>
        }
      </div>

      @if (modo(); as m) {
        <form
          [formGroup]="formulario"
          (ngSubmit)="actuar(m)"
          class="mt-4 flex max-w-3xl flex-col gap-1"
        >
          <h3 class="m-0 text-base">{{ titulos[m] }}</h3>
          <mat-form-field>
            <mat-label>Texto</mat-label>
            <textarea matInput formControlName="texto" rows="4" maxlength="5000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap items-center gap-3">
            <label class="text-sm">
              Soporte (PDF o imagen, opcional)
              <input
                type="file"
                accept="application/pdf,image/jpeg,image/png"
                (change)="elegirAdjunto($event)"
              />
            </label>
            <span class="flex-1"></span>
            <button mat-button type="button" (click)="modo.set(null)">Cancelar</button>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Enviar</button>
          </div>
        </form>
      }

      @if (pendienteInstancia() && remitiendo()) {
        <form
          [formGroup]="remision"
          (ngSubmit)="remitir()"
          class="mt-6 flex max-w-3xl flex-col gap-1"
          aria-label="Remisión a la asamblea"
        >
          <h3 class="m-0 text-base">Remitir a la asamblea</h3>
          <mat-button-toggle-group formControlName="sancionar" aria-label="Decisión de la asamblea">
            <mat-button-toggle [value]="true">{{ textoVoto(true) }}</mat-button-toggle>
            <mat-button-toggle [value]="false">{{ textoVoto(false) }}</mat-button-toggle>
          </mat-button-toggle-group>
          <div class="mt-2 grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            <mat-form-field>
              <mat-label>Fecha de la asamblea</mat-label>
              <input matInput type="date" formControlName="fechaAsamblea" [max]="hoy" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field>
              <mat-label>Motivo de la remisión</mat-label>
              <input matInput formControlName="motivo" maxlength="5000" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            @if (remisionConSancionNueva()) {
              <mat-form-field>
                <mat-label>Multa (opcional)</mat-label>
                <input matInput type="number" formControlName="valorMulta" min="0" />
                <mat-hint>Dentro del tope de la conducta.</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Días sin zonas comunes (opcional)</mat-label>
                <input matInput type="number" formControlName="diasRestriccion" min="0" max="365" />
                <mat-hint>Dentro del tope de la conducta.</mat-hint>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            }
          </div>
          <mat-form-field>
            <mat-label>Texto de la decisión</mat-label>
            <textarea matInput formControlName="texto" rows="3" maxlength="5000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div class="flex flex-wrap items-center gap-3">
            <label class="text-sm">
              Acta de la asamblea (PDF o imagen)
              <input
                type="file"
                accept="application/pdf,image/jpeg,image/png"
                (change)="elegirActa($event)"
              />
            </label>
            <span class="flex-1"></span>
            <button mat-button type="button" (click)="remitiendo.set(false)">Cancelar</button>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar decisión</button>
          </div>
        </form>
      }

      @if (decideAsamblea()) {
        <form
          [formGroup]="asamblea"
          (ngSubmit)="decidirAsamblea()"
          class="mt-6 flex max-w-3xl flex-col gap-1"
        >
          <h3 class="m-0 text-base">Decisión de la asamblea</h3>
          <mat-button-toggle-group formControlName="sancionar" aria-label="Decisión">
            <mat-button-toggle [value]="true">{{ textoVoto(true) }}</mat-button-toggle>
            <mat-button-toggle [value]="false">{{ textoVoto(false) }}</mat-button-toggle>
          </mat-button-toggle-group>
          <mat-form-field class="mt-2">
            <mat-label>Acta de asamblea</mat-label>
            <mat-select formControlName="actaDocumentoId">
              @for (d of actas(); track d.id) {
                <mat-option [value]="d.id">{{ d.titulo }}</mat-option>
              }
            </mat-select>
            @if (actas().length === 0) {
              <mat-hint
                >Publica primero el acta en Documentos (categoría Acta de asamblea).</mat-hint
              >
            }
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <mat-form-field>
            <mat-label>Texto de la decisión</mat-label>
            <textarea matInput formControlName="texto" rows="3" maxlength="5000"></textarea>
            <mat-error tcErrorCampo></mat-error>
          </mat-form-field>
          <div>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar decisión</button>
          </div>
        </form>
      }
    }
  `,
})
export class Expediente {
  readonly procesoId = input.required<string>();

  private readonly api = inject(GestionApi);
  private readonly registros = inject(RegistrosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly estados = NOMBRE_ESTADO_SANCION;
  protected readonly organos = NOMBRE_ORGANO;
  protected readonly origenes = NOMBRE_ORIGEN_SANCION;
  protected readonly actuaciones = NOMBRE_ACTUACION;
  protected readonly titulos = TITULO_ACTUACION;
  protected readonly pesos = pesos;
  protected readonly hoy = aFechaLocal(new Date());
  private readonly unidades = unidadesPropias();
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  private readonly esConsejo = computed(() => this.sesion.tieneRol('CONSEJO'));

  protected readonly expediente = signal<ExpedienteProceso | null>(null);
  protected readonly actas = signal<Documento[]>([]);
  protected readonly modo = signal<ActuacionConTexto | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  private archivo: File | null = null;
  private actaRemision: File | null = null;
  protected readonly remitiendo = signal(false);

  protected readonly formulario = this.fb.group({
    texto: ['', [Validators.required, Validators.maxLength(5000)]],
  });
  protected readonly asamblea = this.fb.group({
    sancionar: [true],
    actaDocumentoId: ['', Validators.required],
    texto: ['', [Validators.required, Validators.maxLength(5000)]],
  });

  protected readonly remision = this.fb.group({
    sancionar: [true],
    fechaAsamblea: ['', Validators.required],
    motivo: ['', [Validators.required, Validators.maxLength(5000)]],
    texto: ['', [Validators.required, Validators.maxLength(5000)]],
    valorMulta: [null as number | null, Validators.min(0)],
    diasRestriccion: [null as number | null, [Validators.min(0), Validators.max(365)]],
  });
  private readonly sancionarRemision = toSignal(this.remision.controls.sancionar.valueChanges, {
    initialValue: true,
  });

  private readonly estado = computed(() => this.expediente()?.proceso.estado ?? null);
  private readonly deLaUnidad = computed(() => {
    const e = this.expediente();
    return e !== null && this.unidades().some((u) => u.id === e.proceso.unidadId);
  });
  protected readonly puedeDescargos = computed(
    () =>
      this.deLaUnidad() &&
      this.estado() === 'CITADO_A_DESCARGOS' &&
      !this.plazoVencido(this.expediente()?.proceso.plazoDescargos ?? null),
  );
  protected readonly puedeRecurso = computed(
    () =>
      this.deLaUnidad() &&
      this.estado() === 'SANCIONADO' &&
      !this.plazoVencido(this.expediente()?.proceso.plazoRecurso ?? null),
  );
  protected readonly puedeProbar = computed(
    () =>
      (this.esAdmin() || this.esConsejo()) &&
      ['ABIERTO', 'CITADO_A_DESCARGOS', 'EN_DECISION', 'EN_RECURSO'].includes(this.estado() ?? ''),
  );
  protected readonly archivable = computed(() =>
    ['ABIERTO', 'CITADO_A_DESCARGOS', 'EN_DECISION', 'PENDIENTE_INSTANCIA'].includes(
      this.estado() ?? '',
    ),
  );
  /** Sin consejeros habilitados: la administración decide cómo seguir. */
  protected readonly pendienteInstancia = computed(
    () => this.esAdmin() && this.estado() === 'PENDIENTE_INSTANCIA',
  );
  /** Multa y días solo se fijan al sancionar en la primera decisión (no en el recurso). */
  protected readonly remisionConSancionNueva = computed(
    () => this.sancionarRemision() && this.expediente()?.proceso.ronda !== 'RECURSO',
  );
  /** Lo decide el backend: consejero convocado a la ronda en curso que aún no ha votado. */
  protected readonly puedeVotar = computed(() => this.expediente()?.puedoVotar ?? false);
  protected readonly decideAsamblea = computed(() => {
    const e = this.expediente();
    return (
      this.esAdmin() &&
      e !== null &&
      e.proceso.organoDecisor === 'ASAMBLEA' &&
      (e.proceso.estado === 'EN_DECISION' || e.proceso.estado === 'EN_RECURSO')
    );
  });

  constructor() {
    effect(() => {
      const id = this.procesoId();
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar(id));
    });
    effect(() => {
      if (this.decideAsamblea()) untracked(() => void this.cargarActas());
    });
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.expediente.set(await this.api.expediente(id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private async cargarActas(): Promise<void> {
    try {
      this.actas.set(await this.registros.documentos('ACTA_ASAMBLEA'));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected tiene(tipo: string): boolean {
    return this.expediente()?.actuaciones.some((a) => a.tipo === tipo) ?? false;
  }

  protected plazoVencido(plazo: string | null): boolean {
    return plazo !== null && this.hoy > plazo;
  }

  /** En la ronda del recurso, sancionar significa confirmar la sanción. */
  protected textoVoto(sancionar: boolean): string {
    const recurso = this.expediente()?.proceso.ronda === 'RECURSO';
    if (recurso) return sancionar ? 'Confirmar la sanción' : 'Revocar la sanción';
    return sancionar ? 'Sancionar' : 'Absolver';
  }

  protected elegirAdjunto(evento: Event): void {
    this.archivo = (evento.target as HTMLInputElement).files?.[0] ?? null;
  }

  protected async citar(): Promise<void> {
    const texto = await pedirTexto(this.dialogo, {
      titulo: 'Citar a descargos',
      etiqueta: 'Texto de la citación (cargos y pruebas conocidas)',
      accion: 'Citar',
    });
    if (texto === null) return;
    await this.ejecutar(() => this.api.citar(this.procesoId(), texto));
  }

  protected async pasarADecision(): Promise<void> {
    await this.ejecutar(() => this.api.pasarADecision(this.procesoId()));
  }

  protected async archivar(): Promise<void> {
    const texto = await pedirTexto(this.dialogo, {
      titulo: 'Archivar proceso',
      etiqueta: 'Motivo del archivo',
      accion: 'Archivar',
    });
    if (texto === null) return;
    await this.ejecutar(() => this.api.archivar(this.procesoId(), texto));
  }

  protected async reabrir(): Promise<void> {
    const texto = await pedirTexto(this.dialogo, {
      titulo: 'Reabrir votación',
      etiqueta: 'Motivo (por ejemplo, ya hay consejeros habilitados)',
      accion: 'Reabrir',
    });
    if (texto === null) return;
    await this.ejecutar(() => this.api.reabrirVotacion(this.procesoId(), texto));
  }

  protected elegirActa(evento: Event): void {
    this.actaRemision = (evento.target as HTMLInputElement).files?.[0] ?? null;
  }

  protected async remitir(): Promise<void> {
    if (this.remision.invalid || this.actaRemision === null) {
      this.remision.markAllAsTouched();
      if (this.actaRemision === null) {
        this.avisos.open('Adjunta el acta de la asamblea.', 'Cerrar', AVISO_ERROR);
      }
      return;
    }
    const v = this.remision.getRawValue();
    const acta = this.actaRemision;
    const nueva = this.remisionConSancionNueva();
    await this.ejecutar(async () => {
      const resultado = await this.api.remitirAAsamblea(
        this.procesoId(),
        {
          sancionar: v.sancionar,
          fechaAsamblea: v.fechaAsamblea,
          motivo: v.motivo.trim(),
          texto: v.texto.trim(),
          valorMulta: nueva ? v.valorMulta : null,
          diasRestriccion: nueva ? v.diasRestriccion : null,
        },
        acta,
      );
      this.actaRemision = null;
      this.remision.reset();
      this.remitiendo.set(false);
      return resultado;
    });
  }

  protected async votar(sancionar: boolean): Promise<void> {
    const comentario = await pedirTexto(this.dialogo, {
      titulo: this.textoVoto(sancionar),
      etiqueta: 'Comentario (opcional)',
      accion: 'Votar',
      obligatorio: false,
    });
    if (comentario === null) return;
    await this.ejecutar(() => this.api.votar(this.procesoId(), sancionar, comentario || null));
  }

  protected async actuar(modo: ActuacionConTexto): Promise<void> {
    const texto = this.formulario.getRawValue().texto.trim();
    await this.ejecutar(async () => {
      const resultado = await this.api.actuar(this.procesoId(), modo, texto, this.archivo);
      this.archivo = null;
      this.formulario.reset();
      this.modo.set(null);
      return resultado;
    });
  }

  protected async decidirAsamblea(): Promise<void> {
    const v = this.asamblea.getRawValue();
    await this.ejecutar(() =>
      this.api.decisionAsamblea(this.procesoId(), v.sancionar, v.texto.trim(), v.actaDocumentoId),
    );
  }

  protected async pdf(documento: 'citacion' | 'decision'): Promise<void> {
    await this.descargar(() => this.api.documentoProceso(this.procesoId(), documento));
  }

  protected async adjunto(actuacionId: string): Promise<void> {
    await this.descargar(() => this.api.adjuntoActuacion(this.procesoId(), actuacionId));
  }

  protected async acta(documentoId: string): Promise<void> {
    await this.descargar(() => this.registros.descargaDocumento(documentoId));
  }

  private async descargar(obtener: () => Promise<{ url: string }>): Promise<void> {
    try {
      await abrirDescarga(async () => (await obtener()).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async ejecutar(accion: () => Promise<ExpedienteProceso>): Promise<void> {
    this.ocupado.set(true);
    try {
      this.expediente.set(await accion());
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }
}
