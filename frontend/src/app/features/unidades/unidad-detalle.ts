import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { type MatSlideToggleChange, MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConjuntoApi } from '../../core/api/conjunto-api';
import { RegistrosApi } from '../../core/api/registros-api';
import type {
  Mascota,
  Ocupante,
  PeriodoResidencia,
  ResidenciaUnidad,
  TipoAdjuntoMascota,
  TipoResidente,
  TipoVehiculo,
  Unidad,
  Vehiculo,
} from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { unidadesHabitadas } from '../visitas/unidades-propias';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_TIPO_RESIDENTE, NOMBRE_TIPO_UNIDAD, NOMBRE_TIPO_VEHICULO } from '../../shared/etiquetas';
import {
  CLASE_ESTADO_VEHICULO,
  DialogoDocumentosVehiculo,
  NOMBRE_ESTADO_VEHICULO,
  type DatosDocumentosVehiculo,
} from '../registros/dialogo-documentos-vehiculo';
import { DialogoMascota, type DatosDialogoMascota } from './dialogo-mascota';
import { DialogoOcupante, type DatosDialogoOcupante } from './dialogo-ocupante';
import { DialogoTraspaso, type DatosDialogoTraspaso } from './dialogo-traspaso';
import { confirmar } from '../../shared/dialogo-confirmacion';
import { DialogoResidencia, type DatosDialogoResidencia } from './dialogo-residencia';
import { motivoDePeriodo } from './residencia';
import { MatTooltipModule } from '@angular/material/tooltip';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { coeficienteLegible } from '../../shared/coeficientes';

/** Una unidad: sus ocupantes, quién vive en ella (con el historial), sus vehículos y sus mascotas. */
@Component({
  selector: 'tc-unidad-detalle',
  imports: [
    DatePipe,
    FormsModule,
    RouterLink,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatSlideToggleModule,
    MatTooltipModule,
    TABLA_FILTRABLE,
  ],
  template: `
    <a mat-button routerLink="/unidades"><mat-icon>arrow_back</mat-icon> Unidades</a>
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (unidad(); as u) {
      <h1 class="text-2xl">{{ u.torreBloque }} {{ u.numero }}</h1>
      <p>{{ tiposUnidad[u.tipo] }} · coeficiente {{ coeficiente(u.coeficiente) }}</p>

      <section class="mt-4" aria-labelledby="ocupantes">
        <div class="flex items-center justify-between gap-2">
          <h2 id="ocupantes" class="text-lg">Ocupantes</h2>
          <div class="flex flex-wrap gap-2">
            @if (esAdmin() && propietariosVigentes() > 0) {
              <button mat-stroked-button type="button" (click)="traspasar()">Traspasar propiedad</button>
            }
            @if (tiposInvitables().length > 0) {
              <button mat-stroked-button type="button" (click)="invitar()">Invitar ocupante</button>
            }
          </div>
        </div>
        <div class="tc-tabla-contenedor" tabindex="0">
          <table class="tc-tabla w-full">
            <thead>
              <tr>
                <th scope="col">Nombre</th>
                <th scope="col">Tipo</th>
                <th scope="col">Periodo</th>
                <th scope="col">Ve finanzas</th>
                <th scope="col"><span class="sr-only">Acciones</span></th>
              </tr>
            </thead>
            <tbody>
              @for (o of ocupantes(); track o.membresiaId) {
                <tr>
                  <td>{{ o.nombreCompleto }}<br /><span class="text-sm opacity-70">{{ o.email }}</span></td>
                  <td>
                    {{ tiposResidente[o.tipoResidente!] }}
                    @if (o.tipoResidente === 'PROPIETARIO' && !o.resideEnUnidad) {
                      (no reside)
                    }
                    @if (periodoPorConfirmar(o.membresiaId)) {
                      <span class="tc-pastilla tc-espera">Residencia por confirmar</span>
                    }
                    @if (o.hogarDeId) {
                      <br /><span class="text-sm opacity-70">Hogar de {{ nombreTitular(o.hogarDeId) }}</span>
                    }
                  </td>
                  <td>
                    {{ o.fechaInicio | date: 'dd/MM/yyyy' }}
                    @if (o.fechaFin) {
                      – {{ o.fechaFin | date: 'dd/MM/yyyy' }}
                    }
                  </td>
                  <td>
                    @if (o.tipoResidente === 'FAMILIAR') {
                      <mat-slide-toggle
                        [checked]="o.veFinanzas"
                        [disabled]="!esTitularDe(o)"
                        (change)="cambiarVeFinanzas(o, $event.checked)"
                        [aria-label]="'Ver información financiera: ' + o.nombreCompleto"
                      />
                    }
                  </td>
                  <td class="whitespace-nowrap">
                    @if (esAdmin() && o.tipoResidente === 'PROPIETARIO') {
                      <button mat-button type="button" (click)="cambiarResidencia(o)">Cambiar residencia</button>
                    }
                    @if (puedeTerminar(o)) {
                      <button mat-button type="button" (click)="terminar(o)">
                        {{ o.tipoResidente === 'ARRENDATARIO' ? 'Terminar arriendo' : 'Retirar' }}
                      </button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </section>

      @if (residencia(); as r) {
        <section class="mt-6" aria-labelledby="residencia">
          <h2 id="residencia" class="text-lg">Residencia</h2>
          @for (p of r.porConfirmar; track p.id) {
            <div class="tc-aviso mb-2 flex flex-wrap items-center justify-between gap-2" role="note">
              <span>Terminó el arriendo: confirma si {{ p.nombreCompleto }} vuelve a vivir en la unidad.</span>
              @if (esAdmin() && ocupantePorMembresia(p.membresiaId); as o) {
                <button mat-stroked-button type="button" (click)="cambiarResidencia(o)">Confirmar residencia</button>
              }
            </div>
          }
          <h3 class="text-base">Viven ahora</h3>
          <ul class="m-0 list-none p-0">
            @for (o of r.residentes; track o.membresiaId) {
              <li>
                {{ o.nombreCompleto }} · {{ tiposResidente[o.tipoResidente!] }}
                @if (o.hogarDeId) {
                  <span class="text-sm opacity-70">(hogar de {{ nombreTitular(o.hogarDeId) }})</span>
                }
              </li>
            } @empty {
              <li>Nadie figura como residente.</li>
            }
          </ul>
          <h3 class="mt-4 text-base">Historial de residencia</h3>
          @if (r.historial.length > 0) {
            <tc-barra-tabla [tabla]="tablaHistorial" etiqueta="Buscar persona o motivo" />
          }
          <div class="tc-tabla-contenedor" tabindex="0">
            <table class="tc-tabla w-full">
              <thead>
                <tr>
                  <th scope="col" tcColumna="persona" [tabla]="tablaHistorial">Persona</th>
                  <th scope="col" tcColumna="estado" [tabla]="tablaHistorial">Estado</th>
                  <th scope="col" tcColumna="desde" [tabla]="tablaHistorial">Desde</th>
                  <th scope="col" tcColumna="hasta" [tabla]="tablaHistorial">Hasta</th>
                  <th scope="col" tcColumna="motivo" [tabla]="tablaHistorial">Motivo</th>
                </tr>
              </thead>
              <tbody>
                @for (p of tablaHistorial.filas(); track p.id) {
                  <tr>
                    <td>{{ p.nombreCompleto }}<br /><span class="text-sm opacity-70">{{ tiposResidente[p.tipoResidente] }}</span></td>
                    <td>{{ p.reside ? 'Vive en la unidad' : 'No reside' }}</td>
                    <td>{{ p.desde | date: 'dd/MM/yyyy' }}</td>
                    <td>{{ p.hasta ? (p.hasta | date: 'dd/MM/yyyy') : 'Vigente' }}</td>
                    <td>{{ motivo(p) }}</td>
                  </tr>
                } @empty {
                  @if (r.historial.length === 0) {
                    <tr>
                      <td colspan="5">Sin cambios de residencia registrados.</td>
                    </tr>
                  }
                }
              </tbody>
            </table>
          </div>
        </section>
      }

      <section class="mt-6" aria-labelledby="vehiculos">
        <h2 id="vehiculos" class="text-lg">Vehículos</h2>
        <ul class="m-0 list-none p-0">
          @for (v of vehiculos(); track v.id) {
            <li class="flex flex-wrap items-center gap-2">
              <strong>{{ v.placa }}</strong> · {{ tiposVehiculo[v.tipo] }}
              @if (v.marcaColor) {
                · {{ v.marcaColor }}
              }
              <span class="tc-pastilla" [class]="clasesEstadoVehiculo[v.estado]">{{ estadosVehiculo[v.estado] }}</span>
              @if (puedeRegistrarVehiculo()) {
                <mat-slide-toggle
                  [checked]="v.solicitaParqueadero"
                  (change)="solicitarParqueadero(v, $event)"
                  [aria-label]="'Inscribir ' + v.placa + ' en el sorteo de parqueaderos'"
                  >En el sorteo</mat-slide-toggle
                >
              } @else if (v.solicitaParqueadero) {
                <span class="tc-pastilla tc-info">En el sorteo</span>
              }
              <button mat-button type="button" (click)="documentosVehiculo(v)" [attr.aria-label]="'Documentos de ' + v.placa">
                <mat-icon aria-hidden="true">folder_open</mat-icon>
                Documentos
              </button>
              @if (puedeEditar()) {
                <button mat-icon-button type="button" (click)="retirarVehiculo(v)" [attr.aria-label]="'Retirar ' + v.placa" [matTooltip]="'Retirar ' + v.placa">
                  <mat-icon>delete</mat-icon>
                </button>
              }
            </li>
          } @empty {
            <li>Sin vehículos registrados.</li>
          }
        </ul>
        @if (puedeRegistrarVehiculo()) {
          <p class="mb-0 mt-2 text-sm" role="note">
            Después de registrarlo, sube sus documentos en «Documentos»: la administración lo revisa y
            solo los vehículos aprobados participan en el sorteo de parqueaderos. Activa «En el
            sorteo» en los que pidan celda: cada unidad inscribe hasta el cupo de cada tipo que fijan
            la administración y el consejo.
          </p>
          <form class="mt-2 flex flex-wrap items-start gap-2" (ngSubmit)="registrarVehiculo()" aria-label="Registrar vehículo">
            <mat-form-field class="w-36">
              <mat-label>Placa</mat-label>
              <input matInput name="placa" [(ngModel)]="nuevoVehiculo.placa" required maxlength="10" />
            </mat-form-field>
            <mat-form-field class="w-36">
              <mat-label>Tipo</mat-label>
              <mat-select name="tipo" [(ngModel)]="nuevoVehiculo.tipo">
                @for (t of listaTiposVehiculo; track t[0]) {
                  <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
                }
              </mat-select>
            </mat-form-field>
            <mat-form-field class="w-56">
              <mat-label>Marca y color</mat-label>
              <input matInput name="marcaColor" [(ngModel)]="nuevoVehiculo.marcaColor" maxlength="200" />
            </mat-form-field>
            <button mat-stroked-button type="submit">Registrar</button>
          </form>
        } @else if (puedeEditar()) {
          <p class="mt-2 text-sm" role="note">
            El registro de vehículos es para quien vive en la unidad: si no vives en ella, quien la
            habita registra los suyos.
          </p>
        }
      </section>

      <section class="mt-6" aria-labelledby="mascotas">
        <div class="flex items-center justify-between gap-2">
          <h2 id="mascotas" class="text-lg">Mascotas</h2>
          @if (puedeEditar()) {
            <button mat-stroked-button type="button" (click)="editarMascota(null)">Registrar mascota</button>
          }
        </div>
        <div class="grid gap-3 md:grid-cols-2">
          @for (m of mascotas(); track m.id) {
            <mat-card appearance="outlined">
              <mat-card-header>
                <mat-card-title>{{ m.nombre }}</mat-card-title>
                <mat-card-subtitle>
                  {{ m.especie }}{{ m.raza ? ' · ' + m.raza : '' }}
                  @if (m.potencialmentePeligrosa) {
                    · potencialmente peligrosa
                  }
                </mat-card-subtitle>
              </mat-card-header>
              <mat-card-content>
                <p class="m-0">Vacunas vigentes hasta: {{ (m.vacunasVigentesHasta | date: 'dd/MM/yyyy') ?? '—' }}</p>
                @if (m.potencialmentePeligrosa) {
                  <p class="m-0">Póliza vence: {{ (m.polizaVence | date: 'dd/MM/yyyy') ?? '—' }}</p>
                }
                <div class="mt-2 flex flex-wrap gap-2">
                  @for (adj of adjuntos(m); track adj.tipo) {
                    @if (adj.archivo) {
                      <button mat-button type="button" (click)="descargar(m, adj.tipo)">Ver {{ adj.nombre }}</button>
                    }
                    @if (puedeEditar()) {
                      <label class="tc-archivo inline-flex cursor-pointer items-center gap-1 rounded px-1 text-sm">
                        <mat-icon>upload</mat-icon> {{ adj.archivo ? 'Reemplazar' : 'Subir' }} {{ adj.nombre }}
                        <input type="file" class="sr-only" accept="application/pdf,image/jpeg,image/png" (change)="adjuntar(m, adj.tipo, $event)" />
                      </label>
                    }
                  }
                </div>
              </mat-card-content>
              @if (puedeEditar()) {
                <mat-card-actions align="end">
                  <button mat-button type="button" (click)="editarMascota(m)">Editar</button>
                  <button mat-button type="button" (click)="retirarMascota(m)">Retirar</button>
                </mat-card-actions>
              }
            </mat-card>
          } @empty {
            <p>Sin mascotas registradas.</p>
          }
        </div>
      </section>
    }
  `,
})
export class UnidadDetalle {
  protected readonly coeficiente = coeficienteLegible;
  readonly unidadId = input.required<string>();

  private readonly conjuntoApi = inject(ConjuntoApi);
  private readonly registrosApi = inject(RegistrosApi);
  private readonly sesion = inject(SesionService);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tiposUnidad = NOMBRE_TIPO_UNIDAD;
  protected readonly tiposResidente = NOMBRE_TIPO_RESIDENTE;
  protected readonly tiposVehiculo = NOMBRE_TIPO_VEHICULO;
  protected readonly listaTiposVehiculo = Object.entries(NOMBRE_TIPO_VEHICULO) as [TipoVehiculo, string][];
  protected readonly unidad = signal<Unidad | null>(null);
  protected readonly ocupantes = signal<Ocupante[]>([]);
  /** Solo para la administración y los propietarios de la unidad. */
  protected readonly residencia = signal<ResidenciaUnidad | null>(null);
  private readonly historial = computed<PeriodoResidencia[]>(() => this.residencia()?.historial ?? []);
  protected readonly tablaHistorial = new FiltroTabla<PeriodoResidencia>(
    this.historial,
    [
      { clave: 'persona', titulo: 'Persona', valor: (p) => p.nombreCompleto, filtro: 'texto' },
      { clave: 'estado', titulo: 'Estado', valor: (p) => (p.reside ? 'Vive en la unidad' : 'No reside') },
      { clave: 'desde', titulo: 'Desde', valor: (p) => p.desde, filtro: 'ninguno' },
      { clave: 'hasta', titulo: 'Hasta', valor: (p) => p.hasta, filtro: 'ninguno' },
      { clave: 'motivo', titulo: 'Motivo', valor: (p) => this.motivo(p) },
    ],
    (p) => this.tiposResidente[p.tipoResidente],
  );
  protected readonly vehiculos = signal<Vehiculo[]>([]);
  protected readonly mascotas = signal<Mascota[]>([]);
  protected readonly cargando = signal(false);
  protected readonly error = signal('');
  protected nuevoVehiculo: { placa: string; tipo: TipoVehiculo; marcaColor: string } = {
    placa: '',
    tipo: 'CARRO',
    marcaColor: '',
  };

  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly estadosVehiculo = NOMBRE_ESTADO_VEHICULO;
  protected readonly clasesEstadoVehiculo = CLASE_ESTADO_VEHICULO;
  private readonly usuarioId = computed(() => this.sesion.perfil()?.usuario.id ?? null);
  /** Mis membresías de residente en esta unidad. */
  private readonly propias = computed(() => this.ocupantes().filter((o) => o.usuarioId === this.usuarioId()));
  private readonly titularPropio = computed(() =>
    this.propias().find(
      (o) => o.tipoResidente === 'ARRENDATARIO' || (o.tipoResidente === 'PROPIETARIO' && o.resideEnUnidad),
    ),
  );
  private readonly esPropietario = computed(() => this.propias().some((o) => o.tipoResidente === 'PROPIETARIO'));
  protected readonly puedeEditar = computed(() => this.esAdmin() || this.propias().length > 0);
  private readonly habitadas = unidadesHabitadas();
  /** Los vehículos los registra quien vive en la unidad (o la administración). */
  protected readonly puedeRegistrarVehiculo = computed(
    () => this.esAdmin() || this.habitadas().some((u) => u.id === this.unidadId()),
  );

  protected readonly tiposInvitables = computed<TipoResidente[]>(() => {
    if (this.esAdmin()) return ['PROPIETARIO', 'ARRENDATARIO', 'FAMILIAR'];
    const tipos: TipoResidente[] = [];
    if (this.esPropietario()) tipos.push('ARRENDATARIO');
    if (this.titularPropio()) tipos.push('FAMILIAR');
    return tipos;
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar(this.unidadId());
    });
  }

  private async cargar(unidadId: string): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      const [unidad, ocupantes, vehiculos, mascotas] = await Promise.all([
        this.conjuntoApi.unidad(unidadId),
        this.conjuntoApi.ocupantes(unidadId),
        this.registrosApi.vehiculos(unidadId),
        this.registrosApi.mascotas(unidadId),
      ]);
      this.unidad.set(unidad);
      this.ocupantes.set(ocupantes);
      const usuarioId = this.usuarioId();
      const esPropietario = ocupantes.some((o) => o.usuarioId === usuarioId && o.tipoResidente === 'PROPIETARIO');
      this.residencia.set(this.esAdmin() || esPropietario ? await this.conjuntoApi.residencia(unidadId) : null);
      this.vehiculos.set(vehiculos);
      this.mascotas.set(mascotas);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  private recargar(): Promise<void> {
    return this.cargar(this.unidadId());
  }

  protected nombreTitular(membresiaId: string): string {
    return this.ocupantes().find((o) => o.membresiaId === membresiaId)?.nombreCompleto ?? '—';
  }

  protected ocupantePorMembresia(membresiaId: string): Ocupante | undefined {
    return this.ocupantes().find((o) => o.membresiaId === membresiaId);
  }

  protected periodoPorConfirmar(membresiaId: string): boolean {
    return this.residencia()?.porConfirmar.some((p) => p.membresiaId === membresiaId) ?? false;
  }

  protected motivo(p: PeriodoResidencia): string {
    return motivoDePeriodo(p);
  }

  protected async cambiarResidencia(o: Ocupante): Promise<void> {
    const periodoVigente = this.residencia()?.historial.find((p) => p.membresiaId === o.membresiaId && !p.hasta);
    const ref = this.dialogo.open<DialogoResidencia, DatosDialogoResidencia, boolean>(DialogoResidencia, {
      data: { propietario: o, periodoVigente },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Residencia actualizada.', 'Cerrar', { duration: 4000 });
      await this.recargar();
    }
  }

  protected esTitularDe(o: Ocupante): boolean {
    const titular = this.titularPropio();
    return !!titular && titular.tipoResidente === 'PROPIETARIO' && o.hogarDeId === titular.membresiaId;
  }

  /** Toda unidad conserva al menos un propietario: el último solo sale con un traspaso. */
  protected readonly propietariosVigentes = computed(
    () => this.ocupantes().filter((o) => o.tipoResidente === 'PROPIETARIO').length,
  );

  protected puedeTerminar(o: Ocupante): boolean {
    if (o.tipoResidente === 'PROPIETARIO') {
      return (this.esAdmin() || this.esPropietario()) && this.propietariosVigentes() > 1;
    }
    if (this.esAdmin()) return true;
    const propios = new Set(this.propias().map((p) => p.membresiaId));
    return (
      propios.has(o.membresiaId) ||
      (o.tipoResidente === 'ARRENDATARIO' && this.esPropietario()) ||
      (o.tipoResidente === 'FAMILIAR' && !!o.hogarDeId && propios.has(o.hogarDeId))
    );
  }

  protected async invitar(): Promise<void> {
    const hogares = this.ocupantes().filter(
      (o) => o.tipoResidente === 'ARRENDATARIO' || (o.tipoResidente === 'PROPIETARIO' && o.resideEnUnidad),
    );
    const ref = this.dialogo.open<DialogoOcupante, DatosDialogoOcupante, Ocupante>(DialogoOcupante, {
      data: { unidadId: this.unidadId(), tipos: this.tiposInvitables(), hogares, esAdmin: this.esAdmin() },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Invitación enviada.', 'Cerrar', { duration: 4000 });
      await this.recargar();
    }
  }

  protected async terminar(o: Ocupante): Promise<void> {
    const hogar = this.ocupantes().filter((h) => h.hogarDeId === o.membresiaId);
    const conHogar = hogar.length > 0 ? ` Con ${o.nombreCompleto} salen también: ${hogar.map((h) => h.nombreCompleto).join(', ')}.` : '';
    const arriendo = o.tipoResidente === 'ARRENDATARIO';
    const confirmado = await confirmar(this.dialogo, {
      titulo: arriendo ? 'Terminar arriendo' : `Retirar a ${o.nombreCompleto}`,
      mensaje:
        `${o.nombreCompleto} deja de ser ${this.tiposResidente[o.tipoResidente!].toLowerCase()} de la unidad desde hoy.` +
        conHogar +
        ' Se desactivan los vehículos que registró y pierde el acceso si no tiene otra unidad.',
      accion: arriendo ? 'Terminar arriendo' : 'Retirar',
    });
    if (!confirmado) return;
    await this.accion(() => this.conjuntoApi.terminarOcupante(o.membresiaId), 'Ocupante retirado.');
  }

  protected async traspasar(): Promise<void> {
    const unidad = this.unidad();
    if (!unidad) return;
    const ref = this.dialogo.open<DialogoTraspaso, DatosDialogoTraspaso, Ocupante[]>(DialogoTraspaso, {
      data: { unidadId: this.unidadId(), etiquetaUnidad: `${unidad.torreBloque} ${unidad.numero}`, ocupantes: this.ocupantes() },
      width: '44rem',
      maxWidth: 'calc(100vw - 2rem)',
    });
    if (await firstValueFrom(ref.afterClosed())) {
      this.avisos.open('Traspaso registrado: se invitó a los nuevos propietarios.', 'Cerrar', { duration: 5000 });
      await this.recargar();
    }
  }

  protected async cambiarVeFinanzas(o: Ocupante, valor: boolean): Promise<void> {
    await this.accion(() => this.conjuntoApi.cambiarVeFinanzas(o.membresiaId, valor), 'Permiso actualizado.');
  }

  protected async registrarVehiculo(): Promise<void> {
    const { placa, tipo, marcaColor } = this.nuevoVehiculo;
    if (!placa.trim()) return;
    await this.accion(async () => {
      await this.registrosApi.registrarVehiculo(this.unidadId(), {
        placa: placa.trim(),
        tipo,
        marcaColor: marcaColor.trim() || null,
      });
      this.nuevoVehiculo = { placa: '', tipo, marcaColor: '' };
    }, 'Vehículo registrado.');
  }

  protected async documentosVehiculo(v: Vehiculo): Promise<void> {
    const ref = this.dialogo.open<DialogoDocumentosVehiculo, DatosDocumentosVehiculo, Vehiculo>(
      DialogoDocumentosVehiculo,
      {
        data: { vehiculo: v, revisa: this.esAdmin(), edita: this.puedeRegistrarVehiculo() },
        width: '44rem',
        maxWidth: 'calc(100vw - 2rem)',
      },
    );
    const actualizado = await firstValueFrom(ref.afterClosed());
    if (actualizado) this.vehiculos.update((lista) => lista.map((x) => (x.id === actualizado.id ? actualizado : x)));
  }

  protected async solicitarParqueadero(v: Vehiculo, cambio: MatSlideToggleChange): Promise<void> {
    const solicita = cambio.checked;
    try {
      const actualizado = await this.registrosApi.solicitarParqueadero(v.id, solicita);
      this.vehiculos.update((lista) => lista.map((x) => (x.id === actualizado.id ? actualizado : x)));
      this.avisos.open(
        solicita ? `${v.placa} quedó inscrito en el sorteo.` : `${v.placa} salió del sorteo.`,
        'Cerrar',
        { duration: 4000 },
      );
    } catch (error) {
      // El vehículo no cambió: el interruptor vuelve a como estaba.
      cambio.source.checked = !solicita;
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected async retirarVehiculo(v: Vehiculo): Promise<void> {
    await this.accion(() => this.registrosApi.retirarVehiculo(v.id), 'Vehículo retirado.');
  }

  protected adjuntos(m: Mascota): { tipo: TipoAdjuntoMascota; nombre: string; archivo: unknown }[] {
    const lista: { tipo: TipoAdjuntoMascota; nombre: string; archivo: unknown }[] = [
      { tipo: 'VACUNAS', nombre: 'carné de vacunas', archivo: m.carneVacunas },
    ];
    if (m.potencialmentePeligrosa) lista.push({ tipo: 'POLIZA', nombre: 'póliza', archivo: m.poliza });
    return lista;
  }

  protected async editarMascota(mascota: Mascota | null): Promise<void> {
    const ref = this.dialogo.open<DialogoMascota, DatosDialogoMascota, Mascota>(DialogoMascota, {
      data: { unidadId: this.unidadId(), mascota },
      width: '30rem',
    });
    if (await firstValueFrom(ref.afterClosed())) await this.recargar();
  }

  protected async retirarMascota(m: Mascota): Promise<void> {
    await this.accion(() => this.registrosApi.retirarMascota(m.id), 'Mascota retirada.');
  }

  protected async adjuntar(m: Mascota, tipo: TipoAdjuntoMascota, evento: Event): Promise<void> {
    const archivo = (evento.target as HTMLInputElement).files?.[0];
    if (!archivo) return;
    await this.accion(() => this.registrosApi.adjuntarAMascota(m.id, tipo, archivo), 'Soporte cargado.');
  }

  protected async descargar(m: Mascota, tipo: TipoAdjuntoMascota): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.registrosApi.descargaAdjuntoMascota(m.id, tipo)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async accion(ejecutar: () => Promise<unknown>, mensaje: string): Promise<void> {
    try {
      await ejecutar();
      this.avisos.open(mensaje, 'Cerrar', { duration: 4000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
    await this.recargar();
  }
}
