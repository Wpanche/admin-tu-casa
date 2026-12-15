import { inject, Injectable } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { LlamadasApi } from '../../core/api/llamadas-api';
import { PorteriaApi } from '../../core/api/porteria-api';
import type {
  Acceso,
  Correspondencia,
  MetodoValidacion,
  TipoCorrespondencia,
  UnidadPorteria,
  VisitaPorteria,
} from '../../core/api/tipos';
import { LlamadaEnCursoService } from '../../core/llamadas/llamada-en-curso.service';
import { pedirTexto } from '../../shared/dialogo-texto';
import { AVISO_ERROR, mensajeDeError } from '../../shared/errores';
import { DialogoAccesoManual } from './dialogo-acceso-manual';
import { DialogoCorrespondencia } from './dialogo-correspondencia';
import { DialogoSinAutorizacion } from './dialogo-sin-autorizacion';
import { DialogoVisita, type ResultadoDialogoVisita } from './dialogo-visita';

const ANCHO = { width: '100%', maxWidth: '560px' };

/** Acciones de portería compartidas por la pantalla principal y la ficha de la unidad. */
@Injectable()
export class AccionesPorteria {
  private readonly dialogo = inject(MatDialog);
  private readonly avisos = inject(MatSnackBar);
  private readonly api = inject(PorteriaApi);
  private readonly llamadas = inject(LlamadasApi);
  private readonly enCurso = inject(LlamadaEnCursoService);
  private readonly router = inject(Router);

  aviso(mensaje: string): void {
    this.avisos.open(mensaje, 'Cerrar', { duration: 4000 });
  }

  error(error: unknown): void {
    this.avisos.open(mensajeDeError(error), 'Cerrar', AVISO_ERROR);
  }

  /** Valida una visita; devuelve verdadero si se registró el ingreso. */
  async abrirVisita(visita: VisitaPorteria, metodo: MetodoValidacion): Promise<boolean> {
    const resultado = await firstValueFrom(
      this.dialogo
        .open<DialogoVisita, unknown, ResultadoDialogoVisita>(DialogoVisita, { ...ANCHO, data: { visita, metodo } })
        .afterClosed(),
    );
    if (resultado === 'llamar') {
      await this.llamar(visita.unidadId, visita.id);
      return false;
    }
    if (resultado) this.avisarIngreso(resultado);
    return resultado !== undefined;
  }

  /** Confirma el ingreso; si el visitante llegó en vehículo, ofrece asignarle celda. */
  private avisarIngreso(resultado: Acceso): void {
    const nombre = resultado.nombrePersona ?? 'el visitante';
    if (resultado.tipo === 'VISITANTE' && resultado.placa) {
      // El visitante llegó en vehículo: un toque lleva al mapa para asignarle celda.
      this.avisos
        .open(`Ingreso de ${nombre} registrado.`, 'Asignar parqueadero', { duration: 10000 })
        .onAction()
        .subscribe(() => void this.asignarParqueadero(resultado));
    } else {
      this.aviso(`Ingreso de ${nombre} registrado.`);
    }
  }

  /** Abre el mapa de parqueaderos con el diálogo de asignación para este ingreso. */
  asignarParqueadero(acceso: Acceso): Promise<boolean> {
    return this.router.navigate(['/parqueaderos/mapa'], {
      queryParams: { registroAccesoId: acceso.id, placa: acceso.placa ?? undefined },
    });
  }

  async llamar(unidadId: string, autorizacionId: string | null = null): Promise<void> {
    try {
      const conexion = await this.llamadas.llamar(unidadId, autorizacionId);
      this.enCurso.dejar(conexion);
      await this.router.navigate(['/llamadas', conexion.llamada.id]);
    } catch (error) {
      this.error(error);
    }
  }

  async visitanteSinAutorizacion(unidad: UnidadPorteria): Promise<boolean> {
    const resultado = await firstValueFrom(
      this.dialogo.open(DialogoSinAutorizacion, { ...ANCHO, data: unidad }).afterClosed(),
    );
    if (!resultado) return false;
    if ('horaEntrada' in resultado) {
      // Unidad sin residentes en la app: el ingreso ya quedó registrado por protocolo.
      this.avisarIngreso(resultado);
    } else {
      await this.abrirVisita(resultado, 'APROBACION_RESIDENTE');
    }
    return true;
  }

  async accesoManual(unidad: UnidadPorteria): Promise<boolean> {
    const acceso = await firstValueFrom(this.dialogo.open(DialogoAccesoManual, { ...ANCHO, data: unidad }).afterClosed());
    if (acceso) this.aviso('Ingreso registrado.');
    return acceso !== undefined;
  }

  async recibirCorrespondencia(unidad: UnidadPorteria, tipo: TipoCorrespondencia): Promise<boolean> {
    const registro = await firstValueFrom(
      this.dialogo.open(DialogoCorrespondencia, { ...ANCHO, data: { unidad, tipo } }).afterClosed(),
    );
    if (registro) this.aviso('Correspondencia registrada; se avisó a la unidad.');
    return registro !== undefined;
  }

  async entregarCorrespondencia(registro: Correspondencia): Promise<boolean> {
    const recibidoPor = await pedirTexto(this.dialogo, {
      titulo: `Entregar a ${registro.unidadEtiqueta}`,
      etiqueta: 'Nombre de quien recibe',
      accion: 'Entregar',
      obligatorio: true,
    });
    if (recibidoPor === null) return false;
    try {
      await this.api.entregar(registro.id, recibidoPor.trim());
      this.aviso('Entrega registrada.');
      return true;
    } catch (error) {
      this.error(error);
      return false;
    }
  }
}
