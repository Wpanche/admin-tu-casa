import { HttpClient, HttpParams } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { CONFIGURACION } from '../config/configuracion';
import type {
  ActivoEntrada,
  ActivoMantenimiento,
  Conducta,
  Contrato,
  Descarga,
  Ejecucion,
  EstadoSancion,
  Expediente,
  PlanEntrada,
  PlanMantenimiento,
  Poliza,
  Proceso,
  ProcesoEntrada,
  Proveedor,
  ProveedorEntrada,
  RestriccionZonas,
  Tablero,
  TipoPoliza,
} from './tipos';

/** Arma un FormData omitiendo los valores vacíos. */
function formulario(
  campos: Record<string, string | number | boolean | File | null | undefined>,
): FormData {
  const datos = new FormData();
  for (const [clave, valor] of Object.entries(campos)) {
    if (valor === null || valor === undefined || valor === '') continue;
    datos.append(clave, valor instanceof File ? valor : String(valor));
  }
  return datos;
}

/** Convivencia, proveedores, contratos, pólizas, mantenimientos e indicadores del tablero. */
@Injectable({ providedIn: 'root' })
export class GestionApi {
  private readonly http = inject(HttpClient);
  private readonly api = inject(CONFIGURACION).apiUrl;

  private proceso(id: string, accion = ''): string {
    return `${this.api}/convivencia/procesos/${encodeURIComponent(id)}${accion ? `/${accion}` : ''}`;
  }

  tablero(): Promise<Tablero> {
    return firstValueFrom(this.http.get<Tablero>(`${this.api}/tablero`));
  }

  // -- convivencia -------------------------------------------------------------------------

  conductas(): Promise<Conducta[]> {
    return firstValueFrom(this.http.get<Conducta[]>(`${this.api}/convivencia/conductas`));
  }

  procesos(estado: EstadoSancion | null = null): Promise<Proceso[]> {
    const params = estado ? new HttpParams().set('estado', estado) : undefined;
    return firstValueFrom(this.http.get<Proceso[]>(`${this.api}/convivencia/procesos`, { params }));
  }

  /** Restricciones de zonas comunes vigentes o por empezar (Ley 675, art. 59, num. 3). */
  restricciones(): Promise<RestriccionZonas[]> {
    return firstValueFrom(
      this.http.get<RestriccionZonas[]>(`${this.api}/convivencia/restricciones`),
    );
  }

  abrirProceso(entrada: ProcesoEntrada): Promise<Proceso> {
    return firstValueFrom(this.http.post<Proceso>(`${this.api}/convivencia/procesos`, entrada));
  }

  expediente(id: string): Promise<Expediente> {
    return firstValueFrom(this.http.get<Expediente>(this.proceso(id)));
  }

  citar(id: string, texto: string): Promise<Expediente> {
    return firstValueFrom(this.http.post<Expediente>(this.proceso(id, 'citacion'), { texto }));
  }

  pasarADecision(id: string): Promise<Expediente> {
    return firstValueFrom(this.http.post<Expediente>(this.proceso(id, 'decision'), {}));
  }

  votar(id: string, sancionar: boolean, comentario: string | null): Promise<Expediente> {
    return firstValueFrom(
      this.http.post<Expediente>(this.proceso(id, 'votos'), { sancionar, comentario }),
    );
  }

  decisionAsamblea(
    id: string,
    sancionar: boolean,
    texto: string,
    actaDocumentoId: string,
  ): Promise<Expediente> {
    return firstValueFrom(
      this.http.post<Expediente>(this.proceso(id, 'decision-asamblea'), {
        sancionar,
        texto,
        actaDocumentoId,
      }),
    );
  }

  /** Proceso pendiente de instancia: vuelve a convocar al consejo (409 si sigue sin él). */
  reabrirVotacion(id: string, texto: string): Promise<Expediente> {
    return firstValueFrom(this.http.post<Expediente>(this.proceso(id, 'reapertura'), { texto }));
  }

  /** Proceso pendiente de instancia: registra la decisión de la asamblea con su acta. */
  remitirAAsamblea(
    id: string,
    decision: {
      sancionar: boolean;
      fechaAsamblea: string;
      motivo: string;
      texto: string;
      valorMulta: number | null;
      diasRestriccion: number | null;
    },
    acta: File,
  ): Promise<Expediente> {
    return firstValueFrom(
      this.http.post<Expediente>(
        this.proceso(id, 'remision-asamblea'),
        formulario({ ...decision, acta }),
      ),
    );
  }

  archivar(id: string, texto: string): Promise<Expediente> {
    return firstValueFrom(this.http.post<Expediente>(this.proceso(id, 'archivo'), { texto }));
  }

  /** Descargos, pruebas o recurso: texto con un soporte opcional. */
  actuar(
    id: string,
    accion: 'descargos' | 'pruebas' | 'recurso',
    texto: string,
    adjunto: File | null,
  ): Promise<Expediente> {
    return firstValueFrom(
      this.http.post<Expediente>(this.proceso(id, accion), formulario({ texto, adjunto })),
    );
  }

  adjuntoActuacion(id: string, actuacionId: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        this.proceso(id, `actuaciones/${encodeURIComponent(actuacionId)}/adjunto`),
      ),
    );
  }

  documentoProceso(id: string, documento: 'citacion' | 'decision'): Promise<Descarga> {
    return firstValueFrom(this.http.get<Descarga>(this.proceso(id, documento)));
  }

  // -- proveedores, contratos y pólizas ----------------------------------------------------

  proveedores(): Promise<Proveedor[]> {
    return firstValueFrom(this.http.get<Proveedor[]>(`${this.api}/proveedores`));
  }

  crearProveedor(entrada: ProveedorEntrada): Promise<Proveedor> {
    return firstValueFrom(this.http.post<Proveedor>(`${this.api}/proveedores`, entrada));
  }

  actualizarProveedor(id: string, entrada: ProveedorEntrada): Promise<Proveedor> {
    return firstValueFrom(
      this.http.put<Proveedor>(`${this.api}/proveedores/${encodeURIComponent(id)}`, entrada),
    );
  }

  contratos(): Promise<Contrato[]> {
    return firstValueFrom(this.http.get<Contrato[]>(`${this.api}/contratos`));
  }

  crearContrato(
    entrada: {
      proveedorId: string;
      objeto: string;
      inicio: string;
      fin: string;
      renovacionAutomatica: boolean;
      diasAlerta: number;
      valorMensual: number | null;
      cotizaciones: number | null;
    },
    documento: File,
  ): Promise<Contrato> {
    return firstValueFrom(
      this.http.post<Contrato>(`${this.api}/contratos`, formulario({ ...entrada, documento })),
    );
  }

  terminarContrato(id: string): Promise<Contrato> {
    return firstValueFrom(
      this.http.post<Contrato>(`${this.api}/contratos/${encodeURIComponent(id)}/terminar`, {}),
    );
  }

  documentoContrato(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/contratos/${encodeURIComponent(id)}/documento`),
    );
  }

  polizas(): Promise<Poliza[]> {
    return firstValueFrom(this.http.get<Poliza[]>(`${this.api}/polizas`));
  }

  crearPoliza(
    entrada: {
      tipo: TipoPoliza;
      aseguradora: string;
      numero: string;
      valorAsegurado: number;
      inicio: string;
      vence: string;
      reemplazaAId: string | null;
    },
    documento: File,
  ): Promise<Poliza> {
    return firstValueFrom(
      this.http.post<Poliza>(`${this.api}/polizas`, formulario({ ...entrada, documento })),
    );
  }

  documentoPoliza(id: string): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(`${this.api}/polizas/${encodeURIComponent(id)}/documento`),
    );
  }

  // -- mantenimientos ----------------------------------------------------------------------

  activos(): Promise<ActivoMantenimiento[]> {
    return firstValueFrom(
      this.http.get<ActivoMantenimiento[]>(`${this.api}/mantenimientos/activos`),
    );
  }

  crearActivo(entrada: ActivoEntrada): Promise<ActivoMantenimiento> {
    return firstValueFrom(
      this.http.post<ActivoMantenimiento>(`${this.api}/mantenimientos/activos`, entrada),
    );
  }

  actualizarActivo(id: string, entrada: ActivoEntrada): Promise<ActivoMantenimiento> {
    return firstValueFrom(
      this.http.put<ActivoMantenimiento>(
        `${this.api}/mantenimientos/activos/${encodeURIComponent(id)}`,
        entrada,
      ),
    );
  }

  planes(): Promise<PlanMantenimiento[]> {
    return firstValueFrom(this.http.get<PlanMantenimiento[]>(`${this.api}/mantenimientos/planes`));
  }

  crearPlan(entrada: PlanEntrada): Promise<PlanMantenimiento> {
    return firstValueFrom(
      this.http.post<PlanMantenimiento>(`${this.api}/mantenimientos/planes`, entrada),
    );
  }

  actualizarPlan(id: string, entrada: PlanEntrada): Promise<PlanMantenimiento> {
    return firstValueFrom(
      this.http.put<PlanMantenimiento>(
        `${this.api}/mantenimientos/planes/${encodeURIComponent(id)}`,
        entrada,
      ),
    );
  }

  ejecuciones(planId: string): Promise<Ejecucion[]> {
    return firstValueFrom(
      this.http.get<Ejecucion[]>(
        `${this.api}/mantenimientos/planes/${encodeURIComponent(planId)}/ejecuciones`,
      ),
    );
  }

  registrarEjecucion(
    planId: string,
    entrada: {
      fecha: string;
      proveedorId: string | null;
      observaciones: string | null;
      certificadoVence: string | null;
    },
    soporte: File | null,
    certificado: File | null,
  ): Promise<Ejecucion> {
    return firstValueFrom(
      this.http.post<Ejecucion>(
        `${this.api}/mantenimientos/planes/${encodeURIComponent(planId)}/ejecuciones`,
        formulario({ ...entrada, soporte, certificado }),
      ),
    );
  }

  archivoEjecucion(planId: string, ejecucionId: string, certificado: boolean): Promise<Descarga> {
    return firstValueFrom(
      this.http.get<Descarga>(
        `${this.api}/mantenimientos/planes/${encodeURIComponent(planId)}/ejecuciones/${encodeURIComponent(ejecucionId)}/archivo`,
        { params: new HttpParams().set('certificado', String(certificado)) },
      ),
    );
  }
}
