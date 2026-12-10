import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { GestionApi } from '../../core/api/gestion-api';
import { LicitacionesApi } from '../../core/api/licitaciones-api';
import type {
  DecisionVoto,
  DetalleLicitacion,
  PropuestaLicitacion,
  Proveedor,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { aFechaHoraLocal, desdeFechaHoraLocal } from '../../shared/fechas';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { formatearPesos } from '../cartera/formato-cartera';
import { NOMBRE_DECISION } from '../transparencia/etiquetas-transparencia';
import { CLASE_ESTADO_LICITACION, NOMBRE_ESTADO_LICITACION } from './etiquetas-licitaciones';

type Invitacion = DetalleLicitacion['invitaciones'][number];

/** Lo que exige elegir una propuesta: las mismas reglas que valida el backend. */
interface Requisitos {
  readonly motivo: boolean;
  readonly justificacion: boolean;
}

/**
 * Detalle de una licitación. Las propuestas llegan selladas: nadie ve valores antes del cierre.
 * Elegir una que no es la más barata pide motivo; con menos propuestas que el mínimo y un valor
 * desde el umbral, pide una justificación que vota el consejo.
 */
@Component({
  selector: 'tc-licitacion-detalle',
  imports: [
    DatePipe,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    <p><a routerLink="/licitaciones">← Licitaciones</a></p>
    @if (cargando() && !detalle()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (detalle(); as d) {
      @let l = d.licitacion;
      <div class="flex flex-wrap items-center gap-3">
        <h1 class="m-0 flex-1 text-2xl">{{ l.titulo }}</h1>
        <span class="tc-pastilla" [class]="claseEstado[l.estado]">{{ estados[l.estado] }}</span>
      </div>
      <dl class="mt-4 grid max-w-4xl grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
        <div>
          <dt class="text-sm">Categoría</dt>
          <dd class="m-0">{{ l.categoriaNombre }}</dd>
        </div>
        <div>
          <dt class="text-sm">Recibe propuestas hasta</dt>
          <dd class="m-0">{{ l.cierraEn | date: 'dd/MM/yyyy HH:mm' }}</dd>
        </div>
        <div>
          <dt class="text-sm">Propuestas</dt>
          <dd class="m-0">
            {{ d.recibidas }} recibidas · mínimo {{ d.minPropuestas }}
            @if (!d.cerrada) {
              (selladas hasta el cierre)
            }
          </dd>
        </div>
        <div>
          <dt class="text-sm">Página pública</dt>
          <dd class="m-0">{{ l.publica ? 'Se muestra' : 'No se muestra' }}</dd>
        </div>
        <div class="sm:col-span-2">
          <dt class="text-sm">Qué se necesita</dt>
          <dd class="m-0 whitespace-pre-line">{{ l.descripcion }}</dd>
        </div>
        @if (l.motivoEleccion) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Por qué no se eligió la de menor valor</dt>
            <dd class="m-0">{{ l.motivoEleccion }}</dd>
          </div>
        }
        @if (l.justificacion) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Justificación ante el consejo</dt>
            <dd class="m-0">{{ l.justificacion }}</dd>
          </div>
        }
        @if (l.motivoCierre) {
          <div class="sm:col-span-2">
            <dt class="text-sm">Motivo del cierre</dt>
            <dd class="m-0">{{ l.motivoCierre }}</dd>
          </div>
        }
      </dl>

      @if (d.puedeEditar) {
        <div class="my-4 flex flex-wrap gap-2">
          @if (l.estado === 'BORRADOR') {
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="abrir()">
              Abrir y recibir propuestas
            </button>
          }
          @if (l.estado === 'ABIERTA' && d.cerrada) {
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="desierta()">
              Declarar desierta
            </button>
          }
          @if (l.estado === 'BORRADOR' || l.estado === 'ABIERTA') {
            <button mat-button type="button" [disabled]="ocupado()" (click)="cancelar()">
              Cancelar licitación
            </button>
          }
        </div>
      }

      @if (d.puedeEditar && l.estado === 'ABIERTA' && !d.cerrada) {
        <section aria-labelledby="invitar" class="mb-6 max-w-3xl">
          <h2 id="invitar" class="text-lg">Invitar proveedores</h2>
          <p class="tc-secundario">
            Cada proveedor recibe por correo un enlace propio para enviar su propuesta.
          </p>
          <form [formGroup]="invitacion" (ngSubmit)="invitar()" class="flex flex-col gap-1">
            <div class="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
              <mat-form-field>
                <mat-label>Proveedor</mat-label>
                <mat-select formControlName="proveedorId">
                  @for (p of porInvitar(); track p.id) {
                    <mat-option [value]="p.id">{{ p.nombre }} ({{ p.nit }})</mat-option>
                  }
                </mat-select>
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <mat-form-field>
                <mat-label>Correo del proveedor</mat-label>
                <input matInput type="email" formControlName="correo" maxlength="254" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
            </div>
            <div class="flex justify-end">
              <button mat-flat-button type="submit" [disabled]="ocupado()">
                Enviar invitación
              </button>
            </div>
          </form>
          <form [formGroup]="ampliacion" (ngSubmit)="ampliar()" class="mt-2 flex flex-col gap-1">
            <div class="flex flex-wrap items-center gap-3">
              <mat-form-field class="flex-1" subscriptSizing="dynamic">
                <mat-label>Nuevo cierre</mat-label>
                <input matInput type="datetime-local" formControlName="cierraEn" />
                <mat-error tcErrorCampo></mat-error>
              </mat-form-field>
              <button mat-stroked-button type="submit" [disabled]="ocupado()">Ampliar plazo</button>
            </div>
          </form>
        </section>
      }

      <section aria-labelledby="invitados" class="mb-6 max-w-4xl">
        <h2 id="invitados" class="text-lg">Invitados</h2>
        <tc-barra-tabla [tabla]="tablaInvitados" etiqueta="Buscar proveedor, NIT o correo" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Invitados" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="proveedor" [tabla]="tablaInvitados">Proveedor</th>
                <th scope="col" tcColumna="correo" [tabla]="tablaInvitados">Correo</th>
                <th scope="col" tcColumna="invitado" [tabla]="tablaInvitados">Invitado</th>
              </tr>
            </thead>
            <tbody>
              @for (i of tablaInvitados.filas(); track i.id) {
                <tr>
                  <td>{{ i.proveedorNombre }} · NIT {{ i.proveedorNit }}</td>
                  <td>{{ i.correo }}</td>
                  <td>{{ i.creadaEn | date: 'dd/MM/yyyy HH:mm' }}</td>
                </tr>
              } @empty {
                @if (invitaciones().length === 0) {
                  <tr>
                    <td colspan="3">Todavía no hay proveedores invitados.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
        </div>
      </section>

      @if (d.cerrada) {
        <section aria-labelledby="propuestas" class="mb-6 max-w-5xl">
          <h2 id="propuestas" class="text-lg">Propuestas</h2>
          <tc-barra-tabla [tabla]="tablaPropuestas" etiqueta="Buscar proveedor o propuesta" />
          <div class="tc-tabla-contenedor" role="region" aria-label="Propuestas" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="proveedor" [tabla]="tablaPropuestas">Proveedor</th>
                  <th scope="col" class="tc-num" tcColumna="valor" [tabla]="tablaPropuestas">Valor</th>
                  <th scope="col" class="tc-num" tcColumna="plazo" [tabla]="tablaPropuestas">Plazo</th>
                  <th scope="col" tcColumna="propuesta" [tabla]="tablaPropuestas">Propuesta</th>
                  <th scope="col"><span class="sr-only">Acciones</span></th>
                </tr>
              </thead>
              <tbody>
                @for (p of tablaPropuestas.filas(); track p.id) {
                  <tr [class.tc-elegida]="p.id === l.propuestaId">
                    <td>
                      {{ p.proveedorNombre }}
                      @if (p.id === l.propuestaId) {
                        <span class="tc-pastilla tc-ok">Elegida</span>
                      }
                    </td>
                    <td class="tc-num">{{ pesos(p.valor) }}</td>
                    <td class="tc-num">{{ p.plazoDias }} días</td>
                    <td class="whitespace-pre-line">{{ p.descripcion }}</td>
                    <td>
                      <div class="flex flex-wrap justify-end gap-1">
                        <button mat-button type="button" (click)="documento(p)">Documento</button>
                        @if (d.puedeEditar && l.estado === 'ABIERTA') {
                          <button mat-stroked-button type="button" (click)="elegir(p)">
                            Elegir
                          </button>
                        }
                      </div>
                    </td>
                  </tr>
                } @empty {
                  @if (propuestas().length === 0) {
                    <tr>
                      <td colspan="5">No llegaron propuestas.</td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>
        </section>
      }

      @if (elegida(); as p) {
        <section aria-labelledby="adjudicar" class="mb-6 max-w-3xl">
          <h2 id="adjudicar" class="text-lg">Adjudicar a {{ p.proveedorNombre }}</h2>
          <p>Valor: {{ pesos(p.valor) }} · plazo {{ p.plazoDias }} días.</p>
          @if (requisitos(); as r) {
            @if (r.justificacion) {
              <p class="tc-aviso">
                Llegaron {{ d.propuestas.length }} de {{ d.minPropuestas }} propuestas y el valor
                llega al umbral de {{ pesos(d.umbral) }}: el consejo vota la justificación antes de
                adjudicar.
              </p>
            }
            <form [formGroup]="adjudicacion" (ngSubmit)="adjudicar(p)" class="flex flex-col gap-1">
              @if (r.motivo) {
                <mat-form-field>
                  <mat-label>Por qué no eliges la propuesta de menor valor</mat-label>
                  <textarea matInput formControlName="motivo" rows="3" maxlength="2000"></textarea>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
              @if (r.justificacion) {
                <mat-form-field>
                  <mat-label>Justificación para el consejo</mat-label>
                  <textarea
                    matInput
                    formControlName="justificacion"
                    rows="3"
                    maxlength="2000"
                  ></textarea>
                  <mat-error tcErrorCampo></mat-error>
                </mat-form-field>
              }
              <div class="flex flex-wrap justify-end gap-2">
                <button mat-button type="button" (click)="elegida.set(null)">Cancelar</button>
                <button mat-flat-button type="submit" [disabled]="ocupado()">
                  {{ r.justificacion ? 'Enviar al consejo' : 'Adjudicar' }}
                </button>
              </div>
            </form>
          }
        </section>
      }

      @if (d.escrutinio; as s) {
        <section aria-labelledby="votacion" class="mb-6 max-w-3xl">
          <h2 id="votacion" class="text-lg">Votación del consejo</h2>
          <p>
            {{ l.reglaAprobacion === 'UNANIMIDAD' ? 'Unanimidad' : 'Mayoría' }} · A favor:
            {{ s.aFavor }} · En contra: {{ s.enContra }} · Consejeros habilitados:
            {{ s.habilitados }}
          </p>
          <ul>
            @for (v of d.votos; track v.consejeroId) {
              <li>
                {{ v.consejeroNombre }}: {{ decisiones[v.decision] }} ({{
                  v.fecha | date: 'dd/MM/yyyy HH:mm'
                }})
                @if (v.comentario) {
                  — {{ v.comentario }}
                }
              </li>
            }
          </ul>
          @if (d.puedeVotar) {
            <div class="flex gap-2">
              <button
                mat-flat-button
                type="button"
                [disabled]="ocupado()"
                (click)="votar('APROBAR')"
              >
                Aprobar
              </button>
              <button
                mat-stroked-button
                type="button"
                [disabled]="ocupado()"
                (click)="votar('RECHAZAR')"
              >
                Rechazar
              </button>
            </div>
          }
        </section>
      }
    }
  `,
  styles: `
    .tc-elegida td {
      background: var(--mat-sys-surface-container);
    }
    .tc-pastilla {
      margin-left: 0.5rem;
    }
  `,
})
export class LicitacionDetalle {
  readonly licitacionId = input.required<string>();

  private readonly api = inject(LicitacionesApi);
  private readonly gestion = inject(GestionApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly estados = NOMBRE_ESTADO_LICITACION;
  protected readonly claseEstado = CLASE_ESTADO_LICITACION;
  protected readonly decisiones = NOMBRE_DECISION;
  protected readonly pesos = formatearPesos;
  protected readonly detalle = signal<DetalleLicitacion | null>(null);
  protected readonly invitaciones = computed<readonly Invitacion[]>(
    () => this.detalle()?.invitaciones ?? [],
  );
  protected readonly propuestas = computed<readonly PropuestaLicitacion[]>(
    () => this.detalle()?.propuestas ?? [],
  );
  protected readonly tablaInvitados = new FiltroTabla<Invitacion>(this.invitaciones, [
    {
      clave: 'proveedor',
      titulo: 'Proveedor',
      valor: (i) => `${i.proveedorNombre} · NIT ${i.proveedorNit}`,
      filtro: 'texto',
    },
    { clave: 'correo', titulo: 'Correo', valor: (i) => i.correo, filtro: 'texto' },
    { clave: 'invitado', titulo: 'Invitado', valor: (i) => i.creadaEn, filtro: 'ninguno' },
  ]);
  protected readonly tablaPropuestas = new FiltroTabla<PropuestaLicitacion>(this.propuestas, [
    { clave: 'proveedor', titulo: 'Proveedor', valor: (p) => p.proveedorNombre, filtro: 'texto' },
    { clave: 'valor', titulo: 'Valor', valor: (p) => Number(p.valor), filtro: 'ninguno' },
    { clave: 'plazo', titulo: 'Plazo', valor: (p) => p.plazoDias, filtro: 'ninguno' },
    { clave: 'propuesta', titulo: 'Propuesta', valor: (p) => p.descripcion, filtro: 'texto' },
  ]);
  protected readonly proveedores = signal<Proveedor[]>([]);
  protected readonly elegida = signal<PropuestaLicitacion | null>(null);
  protected readonly cargando = signal(false);
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly porInvitar = computed(() => {
    const invitados = new Set(this.detalle()?.invitaciones.map((i) => i.proveedorId));
    return this.proveedores().filter((p) => !invitados.has(p.id));
  });

  protected readonly requisitos = computed<Requisitos | null>(() => {
    const p = this.elegida();
    const d = this.detalle();
    if (!p || !d) return null;
    const menor = Math.min(...d.propuestas.map((x) => x.valor));
    return {
      motivo: p.valor > menor,
      justificacion: d.propuestas.length < d.minPropuestas && p.valor >= d.umbral,
    };
  });

  protected readonly invitacion = this.fb.group({
    proveedorId: ['', Validators.required],
    correo: ['', [Validators.required, Validators.email, Validators.maxLength(254)]],
  });
  protected readonly ampliacion = this.fb.group({ cierraEn: ['', Validators.required] });
  protected readonly adjudicacion = this.fb.group({ motivo: [''], justificacion: [''] });

  constructor() {
    effect(() => {
      const id = this.licitacionId();
      if (!this.sesion.conjuntoActivoId()) return;
      untracked(() => void this.cargar(id));
    });
    effect(() => {
      const r = this.requisitos();
      const { motivo, justificacion } = this.adjudicacion.controls;
      // Las mismas reglas de la API: el motivo desde 10 caracteres, la justificación desde 20.
      const largo = (minimo: number) => [
        Validators.required,
        Validators.minLength(minimo),
        Validators.maxLength(2000),
      ];
      motivo.setValidators(r?.motivo ? largo(10) : []);
      justificacion.setValidators(r?.justificacion ? largo(20) : []);
      motivo.updateValueAndValidity();
      justificacion.updateValueAndValidity();
    });
  }

  private async cargar(id: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.ver(await this.api.detalle(id));
      if (this.sesion.tieneRol('ADMIN')) {
        this.proveedores.set((await this.gestion.proveedores()).filter((p) => p.activo));
      }
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private ver(detalle: DetalleLicitacion): void {
    this.detalle.set(detalle);
    this.elegida.set(null);
    this.adjudicacion.reset();
    this.ampliacion.setValue({
      cierraEn: aFechaHoraLocal(new Date(detalle.licitacion.cierraEn)),
    });
  }

  private async ejecutar(
    accion: () => Promise<DetalleLicitacion>,
    mensaje: string,
  ): Promise<boolean> {
    this.ocupado.set(true);
    try {
      this.ver(await accion());
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
      return true;
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected abrir(): Promise<boolean> {
    return this.ejecutar(
      () => this.api.abrir(this.licitacionId()),
      'Licitación abierta. Ya puedes invitar proveedores.',
    );
  }

  protected async invitar(): Promise<void> {
    if (this.invitacion.invalid) return;
    const v = this.invitacion.getRawValue();
    const id = this.licitacionId();
    const ok = await this.ejecutar(async () => {
      await this.api.invitar(id, v.proveedorId, v.correo.trim());
      return this.api.detalle(id);
    }, 'Invitación enviada por correo.');
    if (ok) this.invitacion.reset();
  }

  protected ampliar(): Promise<boolean> {
    const cierraEn = desdeFechaHoraLocal(this.ampliacion.getRawValue().cierraEn);
    return this.ejecutar(() => this.api.ampliar(this.licitacionId(), cierraEn), 'Plazo ampliado.');
  }

  private async terminar(estado: 'DESIERTA' | 'CANCELADA'): Promise<void> {
    const desierta = estado === 'DESIERTA';
    const motivo = await pedirTexto(this.dialogo, {
      titulo: desierta ? 'Declarar desierta' : 'Cancelar la licitación',
      etiqueta: 'Motivo',
      descripcion: desierta ? 'El motivo se publica con el resultado.' : undefined,
      accion: desierta ? 'Declarar desierta' : 'Cancelar licitación',
    });
    if (motivo === null) return;
    await this.ejecutar(
      () => this.api.terminar(this.licitacionId(), estado, motivo.trim()),
      desierta ? 'Licitación declarada desierta.' : 'Licitación cancelada.',
    );
  }

  protected desierta(): Promise<void> {
    return this.terminar('DESIERTA');
  }

  protected cancelar(): Promise<void> {
    return this.terminar('CANCELADA');
  }

  protected elegir(p: PropuestaLicitacion): void {
    this.adjudicacion.reset();
    this.elegida.set(p);
  }

  protected async adjudicar(p: PropuestaLicitacion): Promise<void> {
    const r = this.requisitos();
    if (!r || this.adjudicacion.invalid) return;
    const v = this.adjudicacion.getRawValue();
    await this.ejecutar(
      () =>
        this.api.adjudicar(
          this.licitacionId(),
          p.id,
          r.motivo ? v.motivo.trim() : null,
          r.justificacion ? v.justificacion.trim() : null,
        ),
      r.justificacion
        ? 'Justificación enviada: el consejo la vota antes de adjudicar.'
        : `Licitación adjudicada a ${p.proveedorNombre}.`,
    );
  }

  protected async votar(decision: DecisionVoto): Promise<void> {
    const comentario = await pedirTexto(this.dialogo, {
      titulo: decision === 'APROBAR' ? 'Aprobar la justificación' : 'Rechazar la justificación',
      etiqueta: 'Comentario',
      accion: decision === 'APROBAR' ? 'Aprobar' : 'Rechazar',
      obligatorio: decision === 'RECHAZAR',
    });
    if (comentario === null) return;
    await this.ejecutar(
      () => this.api.votar(this.licitacionId(), decision, comentario.trim() || null),
      'Voto registrado.',
    );
  }

  protected async documento(p: PropuestaLicitacion): Promise<void> {
    try {
      await abrirDescarga(
        async () => (await this.api.documentoPropuesta(this.licitacionId(), p.id)).url,
      );
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
