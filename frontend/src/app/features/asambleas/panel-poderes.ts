import { DatePipe } from '@angular/common';
import { Component, computed, inject, input, output, signal } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { AsambleasApi } from '../../core/api/asambleas-api';
import type { DetalleAsamblea, PoderAsamblea, Unidad } from '../../core/api/tipos';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { VALIDACION } from '../../shared/validacion';
import { Vacio } from '../../shared/vacio';
import { CampoArchivo } from '../../shared/campo-archivo';

const DOCUMENTO = /^[0-9A-Za-z-]{3,20}$/;

/**
 * Poderes para la asamblea. El propietario da poder por cualquiera de sus unidades; si el
 * apoderado tiene cuenta en el conjunto (por su correo), vota desde la app. La administración
 * registra los poderes que llegan firmados en papel. Solo se dan o revocan antes de empezar.
 */
@Component({
  selector: 'tc-panel-poderes',
  imports: [
    CampoArchivo,
    DatePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    Vacio,
    VALIDACION,
    TABLA_FILTRABLE,
  ],
  template: `
    @let d = detalle();
    @if (abierta() && unidadesSinPoder().length > 0) {
      <section class="max-w-3xl" aria-labelledby="titulo-dar-poder">
        <h3 id="titulo-dar-poder" class="tc-titulo-seccion mt-0">Dar poder</h3>
        <p class="tc-secundario mt-0 text-sm">
          Si no puedes asistir, otra persona vota por tu unidad. Si tiene cuenta en tuCasa en este
          conjunto, escribe su correo para que vote desde la app; si no, la mesa registra su
          asistencia y sus votos en el salón.
        </p>
        <form [formGroup]="poder" (ngSubmit)="otorgar()" class="flex flex-col">
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="w-40">
              <mat-label>Unidad</mat-label>
              <mat-select formControlName="unidadId">
                @for (m of unidadesSinPoder(); track m.unidadId) {
                  <mat-option [value]="m.unidadId">{{ m.unidad }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Nombre del apoderado</mat-label>
              <input matInput formControlName="nombre" maxlength="200" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>Documento del apoderado</mat-label>
              <input matInput formControlName="documento" maxlength="20" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Correo del apoderado (opcional)</mat-label>
              <input matInput type="email" formControlName="correo" maxlength="254" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <button mat-flat-button type="submit" [disabled]="ocupado()">Dar poder</button>
          </div>
        </form>
      </section>
    }

    @if (esAdmin() && abierta()) {
      <section class="mt-4 max-w-3xl" aria-labelledby="titulo-poder-papel">
        <h3 id="titulo-poder-papel" class="tc-titulo-seccion">Registrar un poder en papel</h3>
        <form [formGroup]="papel" (ngSubmit)="registrarPapel()" class="flex flex-col">
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="w-40">
              <mat-label>Unidad</mat-label>
              <mat-select formControlName="unidadId">
                @for (u of unidadesLibres(); track u.id) {
                  <mat-option [value]="u.id">{{ etiqueta(u) }}</mat-option>
                }
              </mat-select>
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Nombre del apoderado</mat-label>
              <input matInput formControlName="nombre" maxlength="200" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <div class="flex flex-wrap gap-x-3">
            <mat-form-field class="min-w-48 flex-1">
              <mat-label>Documento del apoderado</mat-label>
              <input matInput formControlName="documento" maxlength="20" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
            <mat-form-field class="min-w-56 flex-1">
              <mat-label>Correo del apoderado (opcional)</mat-label>
              <input matInput type="email" formControlName="correo" maxlength="254" />
              <mat-error tcErrorCampo></mat-error>
            </mat-form-field>
          </div>
          <tc-campo-archivo
            etiqueta="Poder firmado"
            accept="application/pdf,image/jpeg,image/png"
            [obligatorio]="true"
            [(archivo)]="archivo"
          />
          <div class="mt-2 flex justify-end">
            <button mat-flat-button type="submit" [disabled]="ocupado()">Registrar poder</button>
          </div>
        </form>
      </section>
    }

    <section class="mt-4" aria-labelledby="titulo-poderes">
      <h3 id="titulo-poderes" class="tc-titulo-seccion">
        {{ d.esControl ? 'Poderes registrados' : 'Poderes de tus unidades' }}
      </h3>
      @if (d.esControl && d.asamblea.cerradaEn) {
        <p class="tc-secundario mt-0 max-w-3xl text-sm" data-testid="plazo-impugnacion">
          @if (d.escaneosSoloAdminDesde; as desde) {
            @if (plazoVencido()) {
              Venció el plazo de impugnación (dos meses desde que se adjuntó el acta, Ley 675, art.
              49): las copias escaneadas de los poderes solo las descarga la administración y cada
              descarga queda registrada.
            } @else {
              Hasta el {{ desde | date: 'dd/MM/yyyy' }} corre el plazo de impugnación (dos meses
              desde que se adjuntó el acta); después, las copias escaneadas de los poderes solo las
              descargará la administración.
            }
          } @else {
            El plazo de impugnación (dos meses, Ley 675, art. 49) empieza cuando se adjunte el acta;
            mientras tanto, las copias escaneadas siguen disponibles como hasta ahora.
          }
          @if (d.asamblea.poderesDepuradosEn) {
            Las copias y los documentos de los apoderados se borraron el
            {{ d.asamblea.poderesDepuradosEn | date: 'dd/MM/yyyy' }} al cumplirse los
            {{ d.asamblea.aniosRetencionPoderes }} años de retención de esta asamblea.
          }
        </p>
      }
      @if (d.poderes.length === 0) {
        <tc-vacio icono="assignment_ind">No hay poderes vigentes.</tc-vacio>
      } @else {
        <tc-barra-tabla [tabla]="tabla" etiqueta="Buscar unidad, apoderado o documento" />
        <div class="tc-tabla-contenedor" role="region" aria-label="Poderes" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col" tcColumna="unidad" [tabla]="tabla">Unidad</th>
                <th scope="col" tcColumna="apoderado" [tabla]="tabla">Apoderado</th>
                <th scope="col" tcColumna="origen" [tabla]="tabla">Origen</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (p of tabla.filas(); track p.id) {
                <tr>
                  <td>{{ p.unidad }}</td>
                  <td>
                    {{ p.apoderadoNombre }}
                    <br /><span class="tc-secundario text-sm">
                      @if (p.apoderadoDocumento) {
                        Doc. {{ p.apoderadoDocumento }}
                      } @else {
                        Documento borrado por retención
                      }
                      @if (p.apoderadoTieneCuenta) {
                        · vota desde la app
                      }
                    </span>
                  </td>
                  <td>
                    {{ origen(p) }}
                    <br /><span class="tc-secundario text-sm">{{
                      p.registradoEn | date: 'dd/MM/yyyy HH:mm'
                    }}</span>
                  </td>
                  <td>
                    <div class="flex flex-wrap items-center justify-end gap-1">
                      @if (d.esControl) {
                        @switch (p.estadoEscaneo) {
                          @case ('DISPONIBLE') {
                            <button mat-button type="button" (click)="verDocumento(p)">
                              Ver poder
                            </button>
                          }
                          @case ('SOLO_ADMIN') {
                            @if (esAdmin()) {
                              <button
                                mat-button
                                type="button"
                                (click)="verDocumento(p)"
                                [attr.aria-label]="
                                  'Ver el poder de la unidad ' + p.unidad + ' (queda registrado)'
                                "
                              >
                                Ver poder
                              </button>
                            } @else {
                              <span class="tc-secundario text-sm">Solo la administración</span>
                            }
                          }
                          @case ('ELIMINADO') {
                            <span class="tc-secundario text-sm">Copia borrada</span>
                          }
                        }
                      }
                      @if (abierta() && puedeRevocar(p)) {
                        <button
                          mat-button
                          type="button"
                          [disabled]="ocupado()"
                          (click)="revocar(p)"
                          [attr.aria-label]="'Revocar el poder de la unidad ' + p.unidad"
                        >
                          Revocar
                        </button>
                      }
                    </div>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
})
export class PanelPoderes {
  readonly detalle = input.required<DetalleAsamblea>();
  readonly esAdmin = input(false);
  /** Unidades del conjunto (solo la administración las carga, para los poderes en papel). */
  readonly unidades = input<Unidad[]>([]);
  readonly cambio = output<void>();

  private readonly api = inject(AsambleasApi);
  private readonly aviso = inject(MatSnackBar);
  private readonly fb = inject(NonNullableFormBuilder);
  protected readonly archivo = signal<File | null>(null);

  protected readonly ocupado = signal(false);
  protected readonly poderes = computed<readonly PoderAsamblea[]>(() => this.detalle().poderes);
  protected readonly tabla = new FiltroTabla<PoderAsamblea>(
    this.poderes,
    [
      { clave: 'unidad', titulo: 'Unidad', valor: (p) => p.unidad, filtro: 'texto' },
      { clave: 'apoderado', titulo: 'Apoderado', valor: (p) => p.apoderadoNombre, filtro: 'texto' },
      { clave: 'origen', titulo: 'Origen', valor: (p) => this.origen(p) },
    ],
    (p) => p.apoderadoDocumento ?? '',
  );
  protected readonly abierta = computed(() => this.detalle().asamblea.estado === 'CONVOCADA');
  /** Venció el plazo de impugnación (dos meses desde el acta, lo calcula el servidor). */
  protected readonly plazoVencido = computed(() => {
    const desde = this.detalle().escaneosSoloAdminDesde;
    return desde !== null && Date.parse(desde) <= Date.now();
  });
  protected readonly unidadesSinPoder = computed(() =>
    this.detalle().misUnidades.filter(
      (m) => m.representacion === 'PROPIETARIO' && !m.poderOtorgadoId,
    ),
  );
  protected readonly unidadesLibres = computed(() => {
    const conPoder = new Set(this.detalle().poderes.map((p) => p.unidadId));
    return this.unidades().filter((u) => u.activa && !conPoder.has(u.id));
  });

  private formularioApoderado() {
    return this.fb.group({
      unidadId: ['', Validators.required],
      nombre: ['', [Validators.required, Validators.maxLength(200)]],
      documento: ['', [Validators.required, Validators.pattern(DOCUMENTO)]],
      correo: ['', [Validators.email, Validators.maxLength(254)]],
    });
  }

  protected readonly poder = this.formularioApoderado();
  protected readonly papel = this.formularioApoderado();

  protected etiqueta(u: Unidad): string {
    return `${u.torreBloque} ${u.numero}`.trim();
  }

  protected origen(p: PoderAsamblea): string {
    return p.enPapel ? 'En papel' : 'Por ' + (p.otorgadoPor ?? 'el propietario');
  }

  protected puedeRevocar(p: PoderAsamblea): boolean {
    return (
      this.esAdmin() ||
      this.detalle().misUnidades.some(
        (m) => m.unidadId === p.unidadId && m.representacion === 'PROPIETARIO',
      )
    );
  }

  private async ejecutar(accion: () => Promise<unknown>, mensaje: string): Promise<boolean> {
    this.ocupado.set(true);
    try {
      await accion();
      this.aviso.open(mensaje, 'Cerrar', { duration: 4000 });
      this.cambio.emit();
      return true;
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
      return false;
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async otorgar(): Promise<void> {
    this.poder.markAllAsTouched();
    if (this.poder.invalid) return;
    const v = this.poder.getRawValue();
    const listo = await this.ejecutar(
      () =>
        this.api.otorgarPoder(this.detalle().asamblea.id, {
          unidadId: v.unidadId,
          apoderadoNombre: v.nombre.trim(),
          apoderadoDocumento: v.documento.trim(),
          apoderadoCorreo: v.correo.trim() || null,
        }),
      'Poder registrado',
    );
    if (listo) this.poder.reset();
  }

  protected async registrarPapel(): Promise<void> {
    this.papel.markAllAsTouched();
    const documento = this.archivo();
    if (!documento) {
      this.aviso.open('Adjunta el poder firmado.', 'Cerrar', AVISO_ERROR);
      return;
    }
    if (this.papel.invalid) return;
    const v = this.papel.getRawValue();
    const listo = await this.ejecutar(
      () =>
        this.api.registrarPoderEnPapel(this.detalle().asamblea.id, {
          unidadId: v.unidadId,
          apoderadoNombre: v.nombre,
          apoderadoDocumento: v.documento,
          apoderadoCorreo: v.correo,
          documento,
        }),
      'Poder en papel registrado',
    );
    if (listo) {
      this.papel.reset();
      this.archivo.set(null);
    }
  }

  protected revocar(p: PoderAsamblea): Promise<boolean> {
    return this.ejecutar(
      () => this.api.revocarPoder(this.detalle().asamblea.id, p.id),
      `Se revocó el poder de la unidad ${p.unidad}`,
    );
  }

  protected async verDocumento(p: PoderAsamblea): Promise<void> {
    try {
      await abrirDescarga(
        async () => (await this.api.documentoPoder(this.detalle().asamblea.id, p.id)).url,
      );
    } catch (error) {
      this.aviso.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
