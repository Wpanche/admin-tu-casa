import { DatePipe, KeyValuePipe } from '@angular/common';
import { Component, computed, effect, inject, signal, untracked } from '@angular/core';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import type { CanalPagoCuota, DetalleInforme, Informe, TipoInforme } from '../../core/api/tipos';
import { TransparenciaApi } from '../../core/api/transparencia-api';
import { SesionService } from '../../core/sesion/sesion.service';
import { abrirDescarga } from '../../shared/descargas';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { formatearPesos, NOMBRE_CANAL } from '../cartera/formato-cartera';
import {
  NOMBRE_ALERTA,
  NOMBRE_ESTADO_EGRESO,
  NOMBRE_ESTADO_HALLAZGO,
  NOMBRE_ESTADO_TURNO,
  NOMBRE_SEVERIDAD,
  NOMBRE_TIPO_INFORME,
} from './etiquetas-transparencia';
import { VALIDACION } from '../../shared/validacion';
import { porcentajeTexto } from '../../shared/formato';

/** Cifras agregadas de un informe, tal como las publica el servidor. */
interface DatosInforme {
  readonly desde: string;
  readonly hasta: string;
  readonly recaudo: {
    readonly facturado: number;
    readonly recaudado: number;
    readonly porcentaje: string | null;
    readonly meses: readonly { periodo: string; facturado: number; recaudado: number }[];
    readonly canales: readonly { canal: CanalPagoCuota; pagos: number; total: number }[];
  };
  readonly cartera: {
    readonly vencida: number;
    readonly unidadesEnMora: number;
    readonly unidades: number;
    readonly fondoImprevistos: number;
  };
  readonly egresos: {
    readonly total: number;
    readonly categorias: readonly {
      categoria: string;
      pagado: number;
      egresos: number;
      presupuestoAnual: number | null;
      ejecucion: string | null;
    }[];
    readonly aprobacion: Readonly<Record<string, number>>;
  };
  readonly control: {
    readonly alertas: Readonly<Record<string, number>>;
    readonly hallazgos: Readonly<Record<string, number>>;
    readonly hallazgosPublicados: readonly {
      numero: number;
      titulo: string;
      severidad: keyof typeof NOMBRE_SEVERIDAD;
      estado: keyof typeof NOMBRE_ESTADO_HALLAZGO;
    }[];
    readonly turnosAuditoria: Readonly<Record<string, number>>;
    /** Solo con la vigilancia antifraude encendida en el conjunto (complemento de tuCasa). */
    readonly revisionFraude?: {
      readonly senalesRevisadas: number;
      readonly senalesConvertidas: number;
    };
  };
}

function esDatosInforme(datos: unknown): datos is DatosInforme {
  if (typeof datos !== 'object' || datos === null) return false;
  return ['recaudo', 'cartera', 'egresos', 'control'].every((clave) => clave in datos);
}

/** Último mes cerrado. */
function mesAnterior(): string {
  const hoy = new Date();
  const mes = new Date(hoy.getFullYear(), hoy.getMonth() - 1, 1);
  return `${mes.getFullYear()}-${String(mes.getMonth() + 1).padStart(2, '0')}`;
}

/**
 * Informes de transparencia para los propietarios: cifras agregadas de recaudo, cartera,
 * egresos y control, sin datos personales. Se publican solos cada mes; la administración
 * publica el anual para la asamblea.
 */
@Component({
  selector: 'tc-transparencia',
  imports: [
    DatePipe,
    KeyValuePipe,
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
  ],
  template: `
    <h1 class="text-2xl">Informes de transparencia</h1>
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (esAdmin()) {
      <form
        [formGroup]="formulario"
        (ngSubmit)="publicar()"
        class="mb-4 flex flex-wrap items-center gap-3"
      >
        <mat-form-field subscriptSizing="dynamic">
          <mat-label>Informe</mat-label>
          <mat-select formControlName="tipo">
            @for (t of tipos; track t[0]) {
              <mat-option [value]="t[0]">{{ t[1] }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field subscriptSizing="dynamic">
          <mat-label>{{
            formulario.controls.tipo.value === 'MENSUAL' ? 'Mes (AAAA-MM)' : 'Año (AAAA)'
          }}</mat-label>
          <input matInput formControlName="periodo" />
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <button mat-flat-button type="submit" [disabled]="ocupado()">
          Publicar y enviar a los propietarios
        </button>
      </form>
    }
    <div class="grid grid-cols-1 gap-6 lg:grid-cols-[18rem_1fr]">
      <nav aria-label="Informes publicados">
        <ul class="m-0 list-none p-0">
          @for (i of informes(); track i.id) {
            <li>
              <button
                mat-button
                type="button"
                [class.font-bold]="i.id === seleccionado()?.id"
                (click)="ver(i.id)"
              >
                {{ tipo[i.tipo] }} {{ i.periodo }}
              </button>
            </li>
          } @empty {
            <li>Aún no hay informes publicados.</li>
          }
        </ul>
      </nav>
      @if (seleccionado(); as s) {
        <article class="max-w-4xl">
          <div class="flex flex-wrap items-center gap-3">
            <h2 class="m-0 flex-1 text-lg">{{ tipo[s.tipo] }} {{ s.periodo }}</h2>
            <button mat-stroked-button type="button" (click)="pdf(s.id)">Descargar PDF</button>
          </div>
          <p class="text-sm">Publicado el {{ s.publicadoEn | date: 'dd/MM/yyyy HH:mm' }}.</p>
          @if (datos(); as d) {
            <h3 class="text-base">Recaudo</h3>
            <p>
              Facturado {{ pesos(d.recaudo.facturado) }} · recaudado
              {{ pesos(d.recaudo.recaudado) }}
              @if (d.recaudo.porcentaje !== null) {
                ({{ pct(d.recaudo.porcentaje) }})
              }
            </p>
            @if (d.recaudo.meses.length > 0) {
              <div class="tc-tabla-contenedor" role="region" aria-label="Recaudo" tabindex="0">
                <table class="tc-tabla w-full">
                  <thead>
                    <tr>
                      <th scope="col">Mes</th>
                      <th scope="col" class="text-right tc-num">Facturado</th>
                      <th scope="col" class="text-right tc-num">Recaudado</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (m of d.recaudo.meses; track m.periodo) {
                      <tr>
                        <td>{{ m.periodo }}</td>
                        <td class="tc-num">{{ pesos(m.facturado) }}</td>
                        <td class="tc-num">{{ pesos(m.recaudado) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
            @if (d.recaudo.canales.length > 0) {
              <ul>
                @for (c of d.recaudo.canales; track c.canal) {
                  <li>{{ canal[c.canal] }}: {{ c.pagos }} pagos por {{ pesos(c.total) }}</li>
                }
              </ul>
            }
            <h3 class="text-base">Cartera</h3>
            <p>
              Cartera vencida {{ pesos(d.cartera.vencida) }} en {{ d.cartera.unidadesEnMora }} de
              {{ d.cartera.unidades }} unidades · fondo de imprevistos
              <span [class.tc-error]="d.cartera.fondoImprevistos < 0">
                {{ pesos(d.cartera.fondoImprevistos) }}
                @if (d.cartera.fondoImprevistos < 0) {
                  (en negativo)
                }
              </span>
            </p>
            <h3 class="text-base">Egresos pagados: {{ pesos(d.egresos.total) }}</h3>
            <div class="tc-tabla-contenedor" role="region" aria-label="Cartera" tabindex="0">
              <table class="tc-tabla w-full">
                <thead>
                  <tr>
                    <th scope="col">Categoría</th>
                    <th scope="col" class="text-right">Egresos</th>
                    <th scope="col" class="text-right tc-num">Pagado</th>
                    <th scope="col" class="text-right">Presupuesto anual</th>
                    <th scope="col" class="text-right">Ejecución</th>
                  </tr>
                </thead>
                <tbody>
                  @for (c of d.egresos.categorias; track c.categoria) {
                    <tr>
                      <td>{{ c.categoria }}</td>
                      <td class="text-right">{{ c.egresos }}</td>
                      <td class="tc-num">{{ pesos(c.pagado) }}</td>
                      <td class="text-right">
                        {{ c.presupuestoAnual === null ? '—' : pesos(c.presupuestoAnual) }}
                      </td>
                      <td class="text-right">
                        {{ c.ejecucion === null ? '—' : pct(c.ejecucion) }}
                      </td>
                    </tr>
                  } @empty {
                    <tr>
                      <td colspan="5">Sin egresos pagados en el periodo.</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            @if ((d.egresos.aprobacion | keyvalue).length > 0) {
              <p>
                Aprobación:
                @for (a of d.egresos.aprobacion | keyvalue; track a.key; let ultimo = $last) {
                  {{ nombreEstadoEgreso(a.key) }} {{ a.value }}{{ ultimo ? '' : ' · ' }}
                }
              </p>
            }
            <h3 class="text-base">Control</h3>
            <ul>
              @for (a of d.control.alertas | keyvalue; track a.key) {
                <li>{{ nombreAlerta(a.key) }}: {{ a.value }}</li>
              }
              @for (t of d.control.turnosAuditoria | keyvalue; track t.key) {
                <li>Turnos de propietarios auditores {{ nombreTurno(t.key) }}: {{ t.value }}</li>
              }
              @for (h of d.control.hallazgos | keyvalue; track h.key) {
                <li>Hallazgos {{ nombreHallazgo(h.key) }}: {{ h.value }}</li>
              }
            </ul>
            @if (d.control.revisionFraude; as ia) {
              <p data-testid="revision-fraude">
                Vigilancia antifraude con IA: señales revisadas por el consejo, el auditor o el
                revisor fiscal: {{ ia.senalesRevisadas }}; convertidas en hallazgo:
                {{ ia.senalesConvertidas }}.
              </p>
            }
            @if (d.control.hallazgosPublicados.length > 0) {
              <h4 class="text-sm">Hallazgos publicados a los propietarios</h4>
              <ul>
                @for (h of d.control.hallazgosPublicados; track h.numero) {
                  <li>
                    {{ h.numero }}. {{ h.titulo }} ({{ severidad[h.severidad] }},
                    {{ estadoHallazgo[h.estado] }})
                  </li>
                }
              </ul>
            }
          }
        </article>
      }
    </div>
  `,
})
export class Transparencia {
  protected readonly pct = porcentajeTexto;
  private readonly api = inject(TransparenciaApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);

  protected readonly tipo = NOMBRE_TIPO_INFORME;
  protected readonly tipos = Object.entries(NOMBRE_TIPO_INFORME) as [TipoInforme, string][];
  protected readonly canal = NOMBRE_CANAL;
  protected readonly severidad = NOMBRE_SEVERIDAD;
  protected readonly estadoHallazgo = NOMBRE_ESTADO_HALLAZGO;
  protected readonly pesos = formatearPesos;
  protected readonly esAdmin = computed(() => this.sesion.tieneRol('ADMIN'));
  protected readonly informes = signal<Informe[]>([]);
  protected readonly seleccionado = signal<DetalleInforme | null>(null);
  protected readonly datos = computed(() => {
    const datos = this.seleccionado()?.datos;
    return esDatosInforme(datos) ? datos : null;
  });
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');
  protected readonly formulario = inject(NonNullableFormBuilder).group({
    tipo: ['MENSUAL' as TipoInforme, Validators.required],
    periodo: [mesAnterior(), [Validators.required, Validators.pattern(/^\d{4}(-\d{2})?$/)]],
  });

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) untracked(() => void this.cargar());
    });
  }

  private async cargar(): Promise<void> {
    this.error.set('');
    try {
      const informes = await this.api.informes();
      this.informes.set(informes);
      if (informes.length > 0 && !this.seleccionado()) await this.ver(informes[0].id);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async ver(id: string): Promise<void> {
    try {
      this.seleccionado.set(await this.api.informe(id));
    } catch (error) {
      this.error.set(mensajeDeError(error));
    }
  }

  protected async publicar(): Promise<void> {
    const { tipo, periodo } = this.formulario.getRawValue();
    this.ocupado.set(true);
    try {
      const informe = await this.api.publicarInforme(tipo, periodo.trim());
      this.avisos.open(
        informe.enviadoAPropietarios
          ? 'Informe publicado y enviado a los propietarios.'
          : 'Informe publicado.',
        'Cerrar',
        { duration: 5000 },
      );
      this.seleccionado.set(null);
      await this.cargar();
      await this.ver(informe.id);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async pdf(id: string): Promise<void> {
    try {
      await abrirDescarga(async () => (await this.api.pdfInforme(id)).url);
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  protected nombreAlerta(clave: string): string {
    return NOMBRE_ALERTA[clave as keyof typeof NOMBRE_ALERTA] ?? clave;
  }

  protected nombreTurno(clave: string): string {
    return (NOMBRE_ESTADO_TURNO[clave as keyof typeof NOMBRE_ESTADO_TURNO] ?? clave).toLowerCase();
  }

  protected nombreHallazgo(clave: string): string {
    return (
      NOMBRE_ESTADO_HALLAZGO[clave as keyof typeof NOMBRE_ESTADO_HALLAZGO] ?? clave
    ).toLowerCase();
  }

  /** Cómo se aprobaron los egresos pagados: por el consejo, o urgentes según su ratificación. */
  protected nombreEstadoEgreso(clave: string): string {
    if (clave === 'APROBADO_CONSEJO') return 'Aprobados por el consejo';
    const estado = NOMBRE_ESTADO_EGRESO[clave as keyof typeof NOMBRE_ESTADO_EGRESO] ?? clave;
    return `Urgentes ${estado.toLowerCase()}`;
  }
}
