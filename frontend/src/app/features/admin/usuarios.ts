import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar } from '@angular/material/snack-bar';
import { MatTableModule } from '@angular/material/table';
import { ConjuntoApi, type AccionMembresia } from '../../core/api/conjunto-api';
import type { Miembro } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { NOMBRE_ROL, NOMBRE_TIPO_RESIDENTE } from '../../shared/etiquetas';
import { firstValueFrom } from 'rxjs';
import { DialogoGuarda } from './dialogo-guarda';
import { MatTooltipModule } from '@angular/material/tooltip';
import { FiltroTabla, TABLA_FILTRABLE } from '../../shared/tabla';
import { Vacio } from '../../shared/vacio';
import { confirmar, type DatosConfirmacion } from '../../shared/dialogo-confirmacion';

/** Roles que el ADMIN gestiona desde aquí (el backend responde 403 `ROL_NO_GESTIONABLE` al resto). */
const ROLES_GESTIONABLES: ReadonlySet<Miembro['rol']> = new Set(['GUARD', 'RESIDENT']);

/** Acciones que piden confirmación antes de ejecutarse: qué pasa y el botón que confirma. */
function pedirConfirmacion(miembro: Miembro, accion: AccionMembresia): DatosConfirmacion | null {
  const nombre = miembro.nombreCompleto;
  if (accion === 'desactivar') {
    return {
      titulo: `¿Desactivar a ${nombre}?`,
      mensaje:
        miembro.rol === 'RESIDENT'
          ? 'Perderá el acceso de inmediato. Como ocupante, también salen su hogar, sus visitas y trasteos pendientes, sus vehículos y su puesto en el consejo, si lo tiene.'
          : 'Perderá el acceso de inmediato y no podrá volver a entrar hasta que lo reactives.',
      accion: 'Desactivar',
    };
  }
  if (accion === 'restablecer-mfa') {
    return {
      titulo: '¿Restablecer la verificación en dos pasos?',
      mensaje: `${nombre} deberá configurar de nuevo su aplicación de verificación la próxima vez que entre. Hazlo solo si la persona te lo pidió.`,
      accion: 'Restablecer',
    };
  }
  return null;
}

/**
 * Mensaje tras invitar un guarda. Una persona que ya tenía cuenta conserva su nombre (es suyo y se
 * ve en sus otros conjuntos): se avisa con cuál quedó.
 */
export function mensajeInvitacion(invitado: Miembro, nombreEscrito: string): string {
  const igual = invitado.nombreCompleto.trim().toLocaleLowerCase('es') === nombreEscrito.trim().toLocaleLowerCase('es');
  return igual
    ? 'Invitación enviada.'
    : `Invitación enviada. Esta persona ya tenía cuenta; se conservó su nombre: ${invitado.nombreCompleto}.`;
}

const CONFIRMACION: Record<AccionMembresia, string> = {
  'reenviar-invitacion': 'Invitación reenviada.',
  'restablecer-contrasena': 'Se envió un código para restablecer la contraseña.',
  'restablecer-mfa': 'La verificación en dos pasos se restableció.',
  'quitar-supresion-correo': 'El correo volverá a recibir mensajes.',
  desactivar: 'Acceso desactivado.',
  reactivar: 'Acceso reactivado.',
};

/** Estados de cuenta de Cognito en palabras del usuario. */
const ESTADO_CUENTA: Record<string, string> = {
  FORCE_CHANGE_PASSWORD: 'invitación sin aceptar',
  CONFIRMED: 'cuenta activa',
  RESET_REQUIRED: 'debe restablecer la contraseña',
  UNCONFIRMED: 'sin confirmar',
};

/**
 * ADMIN: usuarios del conjunto y gestión de sus cuentas. Con `soloGuardas` (dato de la ruta
 * «Personal de seguridad») muestra y gestiona solo a los guardas de portería.
 */
@Component({
  selector: 'tc-usuarios',
  imports: [MatTableModule, MatButtonModule, MatIconModule, MatMenuModule, MatProgressBarModule, MatTooltipModule, Vacio, TABLA_FILTRABLE],
  template: `
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h1 class="text-2xl">{{ soloGuardas() ? 'Personal de seguridad' : 'Usuarios del conjunto' }}</h1>
      @if (soloGuardas()) {
        <button mat-flat-button type="button" (click)="invitarGuarda()"><mat-icon aria-hidden="true">person_add</mat-icon> Invitar guarda</button>
      } @else {
        <button mat-stroked-button type="button" (click)="invitarGuarda()">Invitar guarda</button>
      }
    </div>
    @if (soloGuardas()) {
      <p class="max-w-3xl text-sm">
        Cada guarda entra con su propio correo y contraseña, y solo ve lo de portería: minuta,
        visitantes, correspondencia y trasteos. Si un guarda deja de trabajar en el conjunto,
        desactívalo para que no pueda volver a entrar.
      </p>
    } @else {
      <p class="text-sm">Los residentes se invitan desde la ficha de cada unidad.</p>
    }
    @if (cargando()) {
      <mat-progress-bar aria-label="Cargando" mode="indeterminate" />
    }
    @if (error()) {
      <p class="tc-error" role="alert">{{ error() }}</p>
    }
    @if (!cargando() && !error() && visibles().length === 0) {
      @if (soloGuardas()) {
        <tc-vacio icono="security">Aún no hay guardas. Invita al primero con «Invitar guarda».</tc-vacio>
      } @else {
        <tc-vacio icono="group">No hay usuarios registrados.</tc-vacio>
      }
    }
    @if (visibles().length > 0) {
      <tc-barra-tabla [tabla]="tabla" [etiqueta]="soloGuardas() ? 'Buscar por nombre o correo' : 'Buscar por nombre, correo o unidad'" />
      <div class="tc-tabla-contenedor" role="region" [attr.aria-label]="soloGuardas() ? 'Personal de seguridad' : 'Usuarios del conjunto'" tabindex="0">
      <table mat-table [dataSource]="tabla.filas()">
        <ng-container matColumnDef="nombre">
          <th mat-header-cell *matHeaderCellDef tcColumna="nombre" [tabla]="tabla">Nombre</th>
          <td mat-cell *matCellDef="let m">{{ m.nombreCompleto }}<br /><span class="text-sm opacity-70">{{ m.email }}</span></td>
        </ng-container>
        <ng-container matColumnDef="rol">
          <th mat-header-cell *matHeaderCellDef tcColumna="rol" [tabla]="tabla">Rol</th>
          <td mat-cell *matCellDef="let m">{{ etiquetaRol(m) }}</td>
        </ng-container>
        <ng-container matColumnDef="estado">
          <th mat-header-cell *matHeaderCellDef tcColumna="estado" [tabla]="tabla">Estado</th>
          <td mat-cell *matCellDef="let m">
            {{ estado(m) }}
            @if (m.correoSuprimido) {
              <br /><span class="text-sm tc-error" matTooltip="Su correo rebotó o marcó un mensaje como spam: no se le envían correos.">Correo suprimido</span>
            }
          </td>
        </ng-container>
        <ng-container matColumnDef="acciones">
          <th mat-header-cell *matHeaderCellDef><span class="sr-only">Acciones</span></th>
          <td mat-cell *matCellDef="let m">
            <button mat-icon-button type="button" [matMenuTriggerFor]="menu" [attr.aria-label]="'Acciones de ' + m.nombreCompleto" matTooltip="Acciones">
              <mat-icon>more_vert</mat-icon>
            </button>
            <mat-menu #menu="matMenu">
              <button mat-menu-item type="button" (click)="verCuenta(m)">Estado de la cuenta</button>
              @if (m.correoSuprimido) {
                <button mat-menu-item type="button" (click)="ejecutar(m, 'quitar-supresion-correo')">Volver a enviarle correos</button>
              }
              @if (!gestionable(m)) {
                <p class="m-0 max-w-64 px-4 py-2 text-sm opacity-70">
                  Los administradores, consejeros, auditores y revisores los gestiona tuCasa.
                </p>
              } @else if (m.activo) {
                <button mat-menu-item type="button" (click)="ejecutar(m, 'reenviar-invitacion')">Reenviar invitación</button>
                <button mat-menu-item type="button" (click)="ejecutar(m, 'restablecer-contrasena')">Restablecer contraseña</button>
                <button mat-menu-item type="button" (click)="ejecutar(m, 'restablecer-mfa')">Restablecer verificación en dos pasos</button>
                <button mat-menu-item type="button" (click)="ejecutar(m, 'desactivar')">Desactivar</button>
              } @else {
                <button mat-menu-item type="button" (click)="ejecutar(m, 'reactivar')">Reactivar</button>
              }
            </mat-menu>
          </td>
        </ng-container>
        <tr mat-header-row *matHeaderRowDef="columnas()"></tr>
        <tr mat-row *matRowDef="let fila; columns: columnas()"></tr>
      </table>
      </div>
    }
  `,
})
export class Usuarios {
  private readonly api = inject(ConjuntoApi);
  private readonly sesion = inject(SesionService);
  private readonly avisos = inject(MatSnackBar);
  private readonly dialogo = inject(MatDialog);

  /** Solo los guardas de portería (ruta «Personal de seguridad»). */
  readonly soloGuardas = input(false);

  protected readonly columnas = computed(() =>
    this.soloGuardas() ? ['nombre', 'estado', 'acciones'] : ['nombre', 'rol', 'estado', 'acciones'],
  );
  protected readonly miembros = signal<Miembro[]>([]);
  protected readonly visibles = computed(() =>
    this.soloGuardas() ? this.miembros().filter((m) => m.rol === 'GUARD') : this.miembros(),
  );
  protected readonly tabla = new FiltroTabla<Miembro>(
    this.visibles,
    [
      { clave: 'nombre', titulo: 'Nombre', valor: (m) => m.nombreCompleto, filtro: 'texto' },
      { clave: 'rol', titulo: 'Rol', valor: (m) => this.nombreRol(m) },
      { clave: 'estado', titulo: 'Estado', valor: (m) => this.estado(m) },
    ],
    (m) => `${m.email} ${m.unidad ?? ''}`,
  );
  protected readonly cargando = signal(false);
  protected readonly error = signal('');

  constructor() {
    effect(() => {
      if (this.sesion.conjuntoActivoId()) void this.cargar();
    });
  }

  protected etiquetaRol(miembro: Miembro): string {
    const rol = this.nombreRol(miembro);
    return miembro.unidad ? `${rol} · ${miembro.unidad}` : rol;
  }

  private nombreRol(miembro: Miembro): string {
    return miembro.tipoResidente ? NOMBRE_TIPO_RESIDENTE[miembro.tipoResidente] : NOMBRE_ROL[miembro.rol];
  }

  protected estado(miembro: Miembro): string {
    if (!miembro.activo) return 'Inactivo';
    return miembro.cuentaActiva ? 'Activo' : 'Cuenta deshabilitada';
  }

  protected async invitarGuarda(): Promise<void> {
    const ref = this.dialogo.open<DialogoGuarda, void, Miembro>(DialogoGuarda, { width: '28rem' });
    // Se toma antes de cerrar: al cerrarse el diálogo su componentInstance queda en null.
    const instancia = ref.componentInstance;
    const invitado = await firstValueFrom(ref.afterClosed());
    if (invitado) {
      this.avisos.open(mensajeInvitacion(invitado, instancia.nombreEscrito()), 'Cerrar', {
        duration: 8000,
      });
      await this.cargar();
    }
  }

  protected async verCuenta(miembro: Miembro): Promise<void> {
    try {
      const cuenta = await this.api.estadoCuenta(miembro.membresiaId);
      const estado = ESTADO_CUENTA[cuenta.estado] ?? cuenta.estado;
      const texto = `${miembro.nombreCompleto}: ${estado}${cuenta.habilitada ? '' : ', deshabilitada'}, verificación en dos pasos ${cuenta.mfa ? 'activa' : 'inactiva'}.`;
      this.avisos.open(texto, 'Cerrar', { duration: 8000 });
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }

  private async cargar(): Promise<void> {
    this.cargando.set(true);
    this.error.set('');
    try {
      this.miembros.set(await this.api.miembros());
    } catch (error) {
      this.error.set(mensajeDeError(error));
    } finally {
      this.cargando.set(false);
    }
  }

  protected gestionable(miembro: Miembro): boolean {
    return ROLES_GESTIONABLES.has(miembro.rol);
  }

  protected async ejecutar(miembro: Miembro, accion: AccionMembresia): Promise<void> {
    const confirmacion = pedirConfirmacion(miembro, accion);
    if (confirmacion && !(await confirmar(this.dialogo, confirmacion))) return;
    try {
      await this.api.accionSobreMembresia(miembro.membresiaId, accion);
      this.avisos.open(CONFIRMACION[accion], 'Cerrar', { duration: 4000 });
      await this.cargar();
    } catch (error) {
      this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
    }
  }
}
