import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NonNullableFormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ConfiguracionApi } from '../../core/api/configuracion-api';
import type { CambioPropuesto, Configuracion, Solicitud } from '../../core/api/tipos';
import { CONFIGURACION } from '../../core/config/configuracion';
import { SesionService } from '../../core/sesion/sesion.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { mensajeDeError } from '../../shared/errores';
import { VALIDACION } from '../../shared/validacion';
import { MatTooltipModule } from '@angular/material/tooltip';

const PREFIJO = 'recaudo.';
const SECRETOS = 'recaudo.wompi_secretos';

type CanalCuotas = 'WOMPI' | 'LLAVE_BRE_B' | 'COMPROBANTE';
type ModoWompi = 'PRUEBAS' | 'PRODUCCION';
type TipoLlaveBreB = 'NIT' | 'CELULAR' | 'CORREO' | 'ALFANUMERICA';
type Campo =
  | 'canales_cuotas'
  | 'wompi_activo'
  | 'wompi_modo'
  | 'wompi_llave_publica'
  | 'breb_activo'
  | 'breb_tipo_llave'
  | 'breb_llave'
  | 'breb_banco'
  | 'breb_titular'
  | 'breb_nit_titular';

const CAMPOS: readonly Campo[] = [
  'canales_cuotas',
  'wompi_activo',
  'wompi_modo',
  'wompi_llave_publica',
  'breb_activo',
  'breb_tipo_llave',
  'breb_llave',
  'breb_banco',
  'breb_titular',
  'breb_nit_titular',
];
const TEXTOS: ReadonlySet<Campo> = new Set([
  'wompi_llave_publica',
  'breb_llave',
  'breb_banco',
  'breb_titular',
  'breb_nit_titular',
]);

const CANALES: readonly { valor: CanalCuotas; texto: string }[] = [
  { valor: 'WOMPI', texto: 'Wompi' },
  { valor: 'LLAVE_BRE_B', texto: 'Llave Bre-B' },
  { valor: 'COMPROBANTE', texto: 'Comprobante de consignación' },
];
const TIPOS_LLAVE: readonly { valor: TipoLlaveBreB; texto: string; ayuda: string }[] = [
  { valor: 'CELULAR', texto: 'Celular', ayuda: '10 dígitos, empieza por 3.' },
  {
    valor: 'NIT',
    texto: 'NIT',
    ayuda: 'Solo números, con o sin dígito de verificación (900123456-7).',
  },
  { valor: 'CORREO', texto: 'Correo electrónico', ayuda: 'Una dirección de correo válida.' },
  {
    valor: 'ALFANUMERICA',
    texto: 'Alfanumérica',
    ayuda: 'De 3 a 40 caracteres; puede empezar por @.',
  },
];
/** Prefijos que Wompi usa en cada modo; el backend valida lo mismo. */
const PREFIJOS: Record<
  ModoWompi,
  { publica: string; privada: string; eventos: string; integridad: string }
> = {
  PRUEBAS: {
    publica: 'pub_test_',
    privada: 'prv_test_',
    eventos: 'test_events_',
    integridad: 'test_integrity_',
  },
  PRODUCCION: {
    publica: 'pub_prod_',
    privada: 'prv_prod_',
    eventos: 'prod_events_',
    integridad: 'prod_integrity_',
  },
};
const VALOR_WOMPI = /^[A-Za-z0-9_]{10,200}$/;

/** Recaudo: canales de pago de cuotas, cuenta Wompi (secretos de solo escritura) y llave Bre-B. */
@Component({
  selector: 'tc-seccion-recaudo',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatButtonToggleModule,
    MatCheckboxModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    VALIDACION,
    MatTooltipModule,
  ],
  template: `
    <form
      [formGroup]="formulario"
      (ngSubmit)="proponer()"
      class="flex max-w-2xl flex-col gap-1 pt-4"
    >
      @if (enOperacion()) {
        <p class="tc-aviso m-0">
          El conjunto está en operación: los cambios de recaudo se envían al consejo y se aplican
          solo con la aprobación de todos los consejeros. Mientras tanto siguen vigentes las llaves
          actuales.
        </p>
      }

      <h2 class="text-lg">Canales de pago de cuotas</h2>
      <mat-button-toggle-group
        multiple
        formControlName="canales_cuotas"
        aria-label="Canales de pago de cuotas"
        class="flex-wrap self-start"
      >
        @for (c of canales; track c.valor) {
          <mat-button-toggle [value]="c.valor">{{ c.texto }}</mat-button-toggle>
        }
      </mat-button-toggle-group>
      <p class="m-0 mt-1 text-sm">
        Wompi y la llave Bre-B deben estar habilitados para ofrecerlos como canal.
      </p>

      <h2 class="mt-4 text-lg">Wompi</h2>
      <mat-checkbox formControlName="wompi_activo">{{ etiqueta('wompi_activo') }}</mat-checkbox>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('wompi_modo') }}</mat-label>
        <mat-select formControlName="wompi_modo">
          <mat-option value="PRUEBAS">Pruebas (sandbox)</mat-option>
          <mat-option value="PRODUCCION">Producción</mat-option>
        </mat-select>
        <mat-hint
          >Al cambiar de modo, registra también la llave pública y los secretos del nuevo
          modo.</mat-hint
        >
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field class="mt-2">
        <mat-label>{{ etiqueta('wompi_llave_publica') }}</mat-label>
        <input
          matInput
          formControlName="wompi_llave_publica"
          autocomplete="off"
          spellcheck="false"
        />
        <mat-hint>Empieza por {{ prefijos().publica }}</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>

      <fieldset
        class="mt-3 flex flex-col gap-1 rounded-lg border border-solid p-3"
        [formGroup]="secretos"
      >
        <legend class="px-1 font-medium">Llave privada y secretos de Wompi</legend>
        <p class="m-0 text-sm">
          @if (pista(); as p) {
            Llave registrada: <code>{{ p }}</code>.
          } @else {
            No hay secretos registrados.
          }
          Los secretos nunca se muestran. Para cambiarlos escribe los tres valores nuevos; si dejas
          los campos vacíos se conservan los actuales.
        </p>
        <mat-form-field class="mt-2">
          <mat-label>Llave privada</mat-label>
          <input
            matInput
            type="password"
            formControlName="llavePrivada"
            autocomplete="new-password"
            spellcheck="false"
          />
          <mat-hint>Empieza por {{ prefijos().privada }}</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="mt-2">
          <mat-label>Secreto de eventos</mat-label>
          <input
            matInput
            type="password"
            formControlName="secretoEventos"
            autocomplete="new-password"
            spellcheck="false"
          />
          <mat-hint>Empieza por {{ prefijos().eventos }}</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="mt-2">
          <mat-label>Secreto de integridad</mat-label>
          <input
            matInput
            type="password"
            formControlName="secretoIntegridad"
            autocomplete="new-password"
            spellcheck="false"
          />
          <mat-hint>Empieza por {{ prefijos().integridad }}</mat-hint>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </fieldset>

      <div class="mt-3">
        <p id="webhook-titulo" class="m-0 text-sm font-medium">
          URL de eventos para registrar en Wompi
        </p>
        <p class="m-0 text-sm">
          En el panel de Wompi (Desarrolladores → Seguimiento de transacciones) registra esta URL
          para que los pagos se confirmen automáticamente.
        </p>
        <div class="mt-1 flex items-center gap-1">
          <code class="break-all">{{ urlWebhook() }}</code>
          <button
            mat-icon-button
            type="button"
            (click)="copiarWebhook()"
            aria-label="Copiar la URL de eventos" matTooltip="Copiar la URL de eventos"
          >
            <mat-icon>content_copy</mat-icon>
          </button>
        </div>
      </div>

      <h2 class="mt-4 text-lg">Llave Bre-B</h2>
      <mat-checkbox formControlName="breb_activo">{{ etiqueta('breb_activo') }}</mat-checkbox>
      <div class="mt-2 flex flex-wrap gap-3">
        <mat-form-field class="w-full sm:w-48">
          <mat-label>{{ etiqueta('breb_tipo_llave') }}</mat-label>
          <mat-select formControlName="breb_tipo_llave">
            <mat-option [value]="null">Sin definir</mat-option>
            @for (t of tiposLlave; track t.valor) {
              <mat-option [value]="t.valor">{{ t.texto }}</mat-option>
            }
          </mat-select>
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
        <mat-form-field class="min-w-0 flex-1">
          <mat-label>{{ etiqueta('breb_llave') }}</mat-label>
          <input matInput formControlName="breb_llave" maxlength="100" autocomplete="off" />
          @if (ayudaLlave(); as a) {
            <mat-hint>{{ a }}</mat-hint>
          }
          <mat-error tcErrorCampo></mat-error>
        </mat-form-field>
      </div>
      <mat-form-field>
        <mat-label>{{ etiqueta('breb_banco') }}</mat-label>
        <input matInput formControlName="breb_banco" maxlength="80" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>{{ etiqueta('breb_titular') }}</mat-label>
        <input matInput formControlName="breb_titular" maxlength="120" />
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>
      <mat-form-field>
        <mat-label>{{ etiqueta('breb_nit_titular') }}</mat-label>
        <input matInput formControlName="breb_nit_titular" maxlength="15" inputmode="numeric" />
        <mat-hint>Opcional. Solo números, con o sin dígito de verificación.</mat-hint>
        <mat-error tcErrorCampo></mat-error>
      </mat-form-field>

      @if (pendientes().size > 0) {
        <p class="m-0 text-sm">
          Hay solicitudes pendientes para algunos de estos datos; no se pueden editar todavía.
        </p>
      }
      @if (error()) {
        <p class="tc-error" role="alert">{{ error() }}</p>
      }
      @if (!soloLectura()) {
        <div class="mt-2">
          <button mat-flat-button type="submit" [disabled]="bloqueado() || ocupado()">
            {{ enOperacion() ? 'Enviar al consejo' : 'Guardar cambios' }}
          </button>
        </div>
      }
    </form>
  `,
})
export class SeccionRecaudo {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  private readonly api = inject(ConfiguracionApi);
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly apiUrl = inject(CONFIGURACION).apiUrl;
  private readonly sesion = inject(SesionService);
  private readonly fb = inject(NonNullableFormBuilder);

  protected readonly canales = CANALES;
  protected readonly tiposLlave = TIPOS_LLAVE;
  protected readonly ocupado = signal(false);
  protected readonly error = signal('');

  protected readonly formulario = this.fb.group({
    canales_cuotas: this.fb.control<CanalCuotas[]>([]),
    wompi_activo: [false],
    wompi_modo: this.fb.control<ModoWompi>('PRUEBAS'),
    wompi_llave_publica: [''],
    breb_activo: [false],
    breb_tipo_llave: this.fb.control<TipoLlaveBreB | null>(null),
    breb_llave: [''],
    breb_banco: [''],
    breb_titular: [''],
    breb_nit_titular: [''],
  });
  protected readonly secretos = this.fb.group({
    llavePrivada: ['', [Validators.pattern(VALOR_WOMPI)]],
    secretoEventos: ['', [Validators.pattern(VALOR_WOMPI)]],
    secretoIntegridad: ['', [Validators.pattern(VALOR_WOMPI)]],
  });

  private readonly modo = toSignal(this.formulario.controls.wompi_modo.valueChanges, {
    initialValue: this.formulario.controls.wompi_modo.value,
  });
  private readonly tipoLlave = toSignal(this.formulario.controls.breb_tipo_llave.valueChanges, {
    initialValue: this.formulario.controls.breb_tipo_llave.value,
  });
  protected readonly prefijos = computed(() => PREFIJOS[this.modo()]);
  protected readonly ayudaLlave = computed(
    () => TIPOS_LLAVE.find((t) => t.valor === this.tipoLlave())?.ayuda ?? '',
  );

  protected readonly enOperacion = computed(() => this.configuracion().etapa === 'EN_OPERACION');
  protected readonly bloqueado = computed(
    () => this.soloLectura() || this.configuracion().solicitudOperacion !== null,
  );
  private readonly parametros = computed(
    () => this.configuracion().secciones.find((s) => s.seccion === 'RECAUDO')?.parametros ?? [],
  );
  protected readonly pendientes = computed(
    () =>
      new Set(
        this.parametros()
          .filter((p) => p.pendiente)
          .map((p) => p.parametro),
      ),
  );
  protected readonly pista = computed(() => {
    const valor = this.parametros().find((p) => p.parametro === SECRETOS)?.valor;
    if (typeof valor !== 'object' || valor === null || Array.isArray(valor)) return null;
    const pista = (valor as Record<string, unknown>)['pista'];
    return typeof pista === 'string' ? pista : null;
  });
  protected readonly urlWebhook = computed(
    () => `${this.apiUrl}/webhooks/wompi/${this.sesion.conjuntoActivoId() ?? ''}`,
  );

  constructor() {
    effect(() => {
      const bloqueado = this.bloqueado();
      const pendientes = this.pendientes();
      for (const p of this.parametros()) {
        if (p.parametro === SECRETOS) continue;
        const campo = p.parametro.replace(PREFIJO, '') as Campo;
        const control = this.formulario.controls[campo];
        if (!control) continue;
        control.setValue(this.aFormulario(campo, p.valor) as never);
        if (bloqueado || pendientes.has(p.parametro)) control.disable();
        else control.enable();
      }
      this.secretos.reset();
      if (bloqueado || pendientes.has(SECRETOS)) this.secretos.disable();
      else this.secretos.enable();
    });
  }

  protected etiqueta(campo: Campo): string {
    return this.parametros().find((p) => p.parametro === `${PREFIJO}${campo}`)?.etiqueta ?? campo;
  }

  private aFormulario(campo: Campo, valor: unknown): unknown {
    if (campo === 'canales_cuotas') return Array.isArray(valor) ? valor.map(String) : [];
    if (campo === 'wompi_activo' || campo === 'breb_activo') return valor === true;
    if (TEXTOS.has(campo)) return typeof valor === 'string' ? valor : '';
    if (campo === 'breb_tipo_llave') return typeof valor === 'string' ? valor : null;
    return valor;
  }

  private aApi(campo: Campo, valor: unknown): unknown {
    if (campo === 'canales_cuotas') {
      const elegidos = new Set(valor as string[]);
      return CANALES.map((c) => c.valor).filter((c) => elegidos.has(c));
    }
    if (TEXTOS.has(campo)) {
      const texto = String(valor ?? '').trim();
      return texto === '' ? null : texto;
    }
    return valor;
  }

  /** `null` si no se escribieron secretos; error si quedaron incompletos. */
  private secretosNuevos():
    | { llavePrivada: string; secretoEventos: string; secretoIntegridad: string }
    | null
    | 'incompletos' {
    if (this.secretos.disabled) return null;
    const v = this.secretos.getRawValue();
    const valores = {
      llavePrivada: v.llavePrivada.trim(),
      secretoEventos: v.secretoEventos.trim(),
      secretoIntegridad: v.secretoIntegridad.trim(),
    };
    const llenos = Object.values(valores).filter((x) => x !== '').length;
    if (llenos === 0) return null;
    if (llenos < 3) return 'incompletos';
    return valores;
  }

  protected async proponer(): Promise<void> {
    if (this.secretos.invalid) {
      this.error.set(
        'Los secretos de Wompi solo admiten letras, números y guion bajo (mínimo 10 caracteres).',
      );
      return;
    }
    const secretos = this.secretosNuevos();
    if (secretos === 'incompletos') {
      this.error.set('Para cambiar los secretos de Wompi escribe los tres valores.');
      return;
    }
    const cambios: CambioPropuesto[] = [];
    for (const p of this.parametros()) {
      if (p.parametro === SECRETOS) continue;
      const campo = p.parametro.replace(PREFIJO, '') as Campo;
      if (!CAMPOS.includes(campo)) continue;
      const control = this.formulario.controls[campo];
      if (control.disabled) continue;
      const nuevo = this.aApi(campo, control.value);
      const anterior = this.aApi(campo, this.aFormulario(campo, p.valor));
      if (JSON.stringify(nuevo) !== JSON.stringify(anterior)) {
        cambios.push({ parametro: p.parametro, valor: nuevo as CambioPropuesto['valor'] });
      }
    }
    if (secretos) cambios.push({ parametro: SECRETOS, valor: secretos });
    if (cambios.length === 0) {
      this.error.set('No hay cambios para guardar.');
      return;
    }
    const motivo = await pedirTexto(this.dialogo, {
      titulo: this.enOperacion() ? 'Enviar al consejo' : 'Guardar cambios',
      etiqueta: 'Motivo del cambio',
      accion: this.enOperacion() ? 'Enviar' : 'Guardar',
    });
    if (motivo === null) return;
    this.ocupado.set(true);
    this.error.set('');
    try {
      const solicitud = await this.api.proponer(motivo, cambios);
      this.secretos.reset();
      this.propuesta.emit(solicitud);
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.ocupado.set(false);
    }
  }

  protected async copiarWebhook(): Promise<void> {
    try {
      await navigator.clipboard.writeText(this.urlWebhook());
      this.avisos.open('URL copiada.', 'Cerrar', { duration: 3000 });
    } catch {
      this.avisos.open('No se pudo copiar; selecciona la URL y cópiala manualmente.', 'Cerrar', {
        duration: 5000,
      });
    }
  }
}
