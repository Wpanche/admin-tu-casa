import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { CompromisoAuditoria, Inscripcion, TurnoAuditoria } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { CompromisoSorteo, NOMBRE_ESTADO_COMPROMISO } from '../../shared/compromiso-sorteo';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { NOMBRE_ESTADO_TURNO } from '../transparencia/etiquetas-transparencia';

/**
 * Propietarios auditores: el propietario se inscribe y, si sale sorteado, acepta el turno con
 * el compromiso de confidencialidad y lo cierra con su informe. Los órganos de control ven
 * las inscripciones y el sorteo de cada mes.
 */
@Component({
  selector: 'tc-auditores-propietarios',
  imports: [DatePipe, MatButtonModule, MatFormFieldModule, MatSelectModule, CompromisoSorteo, TABLA_FILTRABLE],
  template: `
    <div class="flex max-w-5xl flex-col gap-4 pt-4">
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (unidadesPropietario().length > 0) {
        <section aria-labelledby="mi-inscripcion">
          <h2 id="mi-inscripcion" class="text-lg">Mi participación</h2>
          @if (miInscripcion(); as i) {
            <p>
              Inscrito desde el {{ i.inscritaEn | date: 'dd/MM/yyyy' }} por la unidad
              {{ i.unidadEtiqueta }}. Cada mes se sortean auditores entre los inscritos.
            </p>
            <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="retirarse()">
              Retirarme
            </button>
          } @else {
            <p>
              Como propietario puedes inscribirte para revisar, durante un mes, los egresos, la
              cartera y el recaudo del conjunto. Los datos personales que veas son confidenciales.
            </p>
            <div class="flex flex-wrap items-center gap-2">
              @if (unidadesPropietario().length > 1) {
                <mat-form-field subscriptSizing="dynamic">
                  <mat-label>Unidad</mat-label>
                  <mat-select [value]="unidad()" (selectionChange)="unidad.set($event.value)">
                    @for (u of unidadesPropietario(); track u.id) {
                      <mat-option [value]="u.id">{{ u.etiqueta }}</mat-option>
                    }
                  </mat-select>
                </mat-form-field>
              }
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="inscribirse()">
                Inscribirme
              </button>
            </div>
          }
        </section>
      }

      @for (t of misTurnos(); track t.id) {
        <section class="rounded-lg border border-solid p-3" aria-label="Mi turno de auditoría">
          <h3 class="m-0 text-base">Turno {{ t.periodo }} · {{ estadoTurno[t.estado] }}</h3>
          <p class="mb-2">
            Revisión del {{ t.inicio | date: 'dd/MM/yyyy' }} al {{ t.fin | date: 'dd/MM/yyyy' }};
            informe de cierre hasta el {{ t.finCierre | date: 'dd/MM/yyyy' }}.
          </p>
          @if (t.estado === 'ASIGNADO') {
            <p class="text-sm">
              Al aceptar te comprometes a no divulgar los datos personales que veas durante la
              revisión. Acepta antes del {{ t.aceptaAntesDe | date: 'dd/MM/yyyy HH:mm' }}.
            </p>
            <div class="flex gap-2">
              <button mat-flat-button type="button" [disabled]="ocupado()" (click)="aceptar(t)">
                Acepto el turno y la confidencialidad
              </button>
              <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="declinar(t)">
                Declinar
              </button>
            </div>
          }
          @if (t.estado === 'ACEPTADO') {
            <button mat-flat-button type="button" [disabled]="ocupado()" (click)="cerrar(t)">
              Presentar informe de cierre
            </button>
          }
          @if (t.informeCierre) {
            <p class="whitespace-pre-line">{{ t.informeCierre }}</p>
          }
        </section>
      }

      @if (compromisos().length > 0) {
        <section aria-labelledby="compromisos" class="flex flex-col gap-3">
          <h2 id="compromisos" class="m-0 text-lg">Compromisos del sorteo</h2>
          <p class="m-0 text-sm">
            Antes de cada sorteo se publica el hash de una semilla secreta y de la lista de
            candidatos. La lista ya no cambia: para cambiarla hay que anular el compromiso, con
            motivo. Al sortear se revela la semilla y cualquiera puede comprobar el resultado.
          </p>
          @for (c of compromisos(); track c.id) {
            <article class="flex flex-col gap-2 rounded-lg border border-solid p-3" [attr.aria-label]="'Compromiso ' + c.periodo">
              <h3 class="m-0 text-base">
                {{ c.periodo }} · {{ estadoCompromiso[c.estado] }} · {{ c.candidatos.length }} candidatos
              </h3>
              @if (c.estado === 'PUBLICADO') {
                <p class="m-0 text-sm">
                  Publicado el {{ c.publicadoEn | date: 'dd/MM/yyyy HH:mm' }}. Se sortea desde el
                  {{ c.ejecutableDesde | date: 'dd/MM/yyyy HH:mm' }}.
                </p>
              }
              @if (c.anuladoEn) {
                <p class="m-0 text-sm">
                  Anulado el {{ c.anuladoEn | date: 'dd/MM/yyyy HH:mm' }}. Motivo: {{ c.motivoAnulacion }}
                </p>
              }
              <tc-compromiso-sorteo
                [hash]="c.hash"
                [semilla]="c.semilla"
                [listaCanonica]="c.listaCanonica"
                [estado]="c.estado"
                [hashCoincide]="c.hashCoincide"
              />
              @if (c.reproducido === true) {
                <p class="m-0">
                  <span class="tc-pastilla tc-ok">Al repetir el orden con la semilla salen los mismos sorteados</span>
                </p>
              } @else if (c.reproducido === false) {
                <p class="m-0">
                  <span class="tc-pastilla tc-mal">Alerta: al repetir el orden los sorteados no coinciden</span>
                </p>
              }
              @if (puedeAnular() && c.estado === 'PUBLICADO') {
                <div>
                  <button mat-stroked-button type="button" [disabled]="ocupado()" (click)="anularCompromiso(c)">
                    Anular compromiso
                  </button>
                </div>
              }
            </article>
          }
        </section>
      }

      @if (esControl()) {
        <section aria-labelledby="sorteos">
          <h2 id="sorteos" class="text-lg">Turnos sorteados</h2>
          <tc-barra-tabla [tabla]="tablaTurnos" etiqueta="Buscar por periodo o auditor" />
          <div class="tc-tabla-contenedor" role="region" aria-label="Turnos sorteados" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="periodo" [tabla]="tablaTurnos">Periodo</th>
                <th scope="col" tcColumna="auditor" [tabla]="tablaTurnos">Auditor</th>
                <th scope="col" tcColumna="estado" [tabla]="tablaTurnos">Estado</th>
                <th scope="col" tcColumna="sorteo" [tabla]="tablaTurnos">Sorteo</th>
              </tr>
            </thead>
            <tbody>
              @for (t of tablaTurnos.filas(); track t.id) {
                <tr>
                  <td>{{ t.periodo }}</td>
                  <td>{{ t.auditorNombre }}</td>
                  <td>{{ estadoTurno[t.estado] }}</td>
                  <td class="text-sm">
                    {{ t.sorteadoEn | date: 'dd/MM/yyyy HH:mm' }} ·
                    {{ t.candidatos.length }} candidatos · semilla
                    <span class="font-mono">{{ t.semilla }}</span>
                  </td>
                </tr>
              } @empty {
                @if (turnos().length === 0) {
                  <tr>
                    <td colspan="4">Aún no hay sorteos.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
          </div>
          <h2 class="mt-4 text-lg">Propietarios inscritos</h2>
          <tc-barra-tabla [tabla]="tablaInscripciones" etiqueta="Buscar propietario o unidad" />
          <div class="tc-tabla-contenedor" role="region" aria-label="Propietarios inscritos" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="propietario" [tabla]="tablaInscripciones">Propietario</th>
                <th scope="col" tcColumna="unidad" [tabla]="tablaInscripciones">Unidad</th>
                <th scope="col" tcColumna="inscrito" [tabla]="tablaInscripciones">Inscrito</th>
              </tr>
            </thead>
            <tbody>
              @for (i of tablaInscripciones.filas(); track i.id) {
                <tr>
                  <td>{{ i.usuarioNombre }}</td>
                  <td>{{ i.unidadEtiqueta }}</td>
                  <td>{{ i.inscritaEn | date: 'dd/MM/yyyy' }}</td>
                </tr>
              } @empty {
                @if (inscripciones().length === 0) {
                  <tr>
                    <td colspan="3">Ningún propietario inscrito.</td>
                  </tr>
                }
              }
            </tbody>
          </table>
          </div>
        </section>
      }
    </div>
  `,
})
export class AuditoresPropietarios {
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly estadoTurno = NOMBRE_ESTADO_TURNO;
  protected readonly estadoCompromiso = NOMBRE_ESTADO_COMPROMISO;
  protected readonly puedeAnular = computed(() => this.sesion.tieneRol('ADMIN', 'CONSEJO'));
  protected readonly compromisos = signal<CompromisoAuditoria[]>([]);
  protected readonly esControl = computed(() =>
    this.sesion.tieneRol('ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'),
  );
  private readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);
  protected readonly unidadesPropietario = computed(() => {
    const vistas = new Map<string, string>();
    for (const m of this.sesion.membresiasActivas()) {
      if (m.rol === 'RESIDENT' && m.tipoResidente === 'PROPIETARIO' && m.unidadId) {
        vistas.set(m.unidadId, m.unidad ?? '');
      }
    }
    return [...vistas].map(([id, etiqueta]) => ({ id, etiqueta }));
  });
  protected readonly unidad = signal<string | null>(null);
  protected readonly inscripciones = signal<Inscripcion[]>([]);
  protected readonly turnos = signal<TurnoAuditoria[]>([]);
  protected readonly tablaTurnos = new FiltroTabla<TurnoAuditoria>(
    this.turnos,
    [
      { clave: 'periodo', titulo: 'Periodo', valor: (t) => t.periodo },
      { clave: 'auditor', titulo: 'Auditor', valor: (t) => t.auditorNombre, filtro: 'texto' },
      { clave: 'estado', titulo: 'Estado', valor: (t) => NOMBRE_ESTADO_TURNO[t.estado] },
      { clave: 'sorteo', titulo: 'Sorteo', valor: (t) => t.sorteadoEn, filtro: 'ninguno' },
    ],
    (t) => t.semilla ?? '',
  );
  protected readonly tablaInscripciones = new FiltroTabla<Inscripcion>(this.inscripciones, [
    { clave: 'propietario', titulo: 'Propietario', valor: (i) => i.usuarioNombre, filtro: 'texto' },
    { clave: 'unidad', titulo: 'Unidad', valor: (i) => i.unidadEtiqueta, filtro: 'texto' },
    { clave: 'inscrito', titulo: 'Inscrito', valor: (i) => i.inscritaEn, filtro: 'ninguno' },
  ]);
  protected readonly miInscripcion = computed(
    () => this.inscripciones().find((i) => i.usuarioId === this.usuarioId()) ?? null,
  );
  protected readonly misTurnos = computed(() =>
    this.turnos().filter((t) => t.auditorId === this.usuarioId()),
  );
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.error.set('');
    try {
      const [inscripciones, turnos] = await Promise.all([
        this.api.inscripciones(),
        this.api.turnos(),
      ]);
      this.inscripciones.set(inscripciones);
      this.turnos.set(turnos);
      // Los compromisos los ven los órganos de control y los propietarios inscritos.
      this.compromisos.set(
        this.esControl() || this.miInscripcion() ? await this.api.compromisosSorteo() : [],
      );
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  private async ejecutar(accion: () => Promise<unknown>, mensaje: string): Promise<void> {
    this.ocupado.set(true);
    try {
      await accion();
      this.avisos.open(mensaje, 'Cerrar', { duration: 5000 });
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected inscribirse(): Promise<void> {
    const unidad = this.unidad() ?? this.unidadesPropietario()[0]?.id;
    if (!unidad) return Promise.resolve();
    return this.ejecutar(() => this.api.inscribirse(unidad), 'Quedaste inscrito.');
  }

  protected retirarse(): Promise<void> {
    return this.ejecutar(() => this.api.retirarse(), 'Ya no participas en los sorteos.');
  }

  protected aceptar(turno: TurnoAuditoria): Promise<void> {
    return this.ejecutar(async () => {
      await this.api.aceptarTurno(turno.id);
      await this.sesion.cargar();
    }, 'Turno aceptado. Ya puedes revisar la información del conjunto.');
  }

  protected declinar(turno: TurnoAuditoria): Promise<void> {
    return this.ejecutar(() => this.api.declinarTurno(turno.id), 'Turno declinado.');
  }

  protected async anularCompromiso(compromiso: CompromisoAuditoria): Promise<void> {
    const motivo = await pedirTexto(this.dialogo, {
      titulo: 'Anular el compromiso del sorteo',
      etiqueta: 'Motivo de la anulación',
      descripcion:
        'Se revela la semilla y la tarea diaria publica un compromiso nuevo con la lista de candidatos de ese momento. Queda registrado en la auditoría.',
      accion: 'Anular',
    });
    if (!motivo) return;
    await this.ejecutar(
      () => this.api.anularCompromisoSorteo(compromiso.id, motivo),
      'Compromiso anulado.',
    );
  }

  protected async cerrar(turno: TurnoAuditoria): Promise<void> {
    const informe = await pedirTexto(this.dialogo, {
      titulo: 'Informe de cierre',
      etiqueta: 'Qué revisaste y qué encontraste',
      accion: 'Presentar',
    });
    if (informe === null) return;
    await this.ejecutar(async () => {
      await this.api.cerrarTurno(turno.id, informe);
      await this.sesion.cargar();
    }, 'Informe presentado. Gracias por tu revisión.');
  }
}
