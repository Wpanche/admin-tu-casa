import type {
  DecisionVoto,
  EstadoEgreso,
  EstadoFactura,
  EstadoNotaCredito,
  EstadoHallazgo,
  EstadoTurnoAuditoria,
  FormatoContable,
  MedioPagoEgreso,
  SeveridadHallazgo,
  TipoAlertaControl,
  TipoEvidencia,
  TipoInforme,
} from '../../core/api/tipos';

export const NOMBRE_ESTADO_EGRESO: Record<EstadoEgreso, string> = {
  BORRADOR: 'Borrador',
  PENDIENTE_APROBACION: 'Pendiente de aprobación',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
  PAGADO: 'Pagado',
  PENDIENTE_RATIFICACION: 'Pendiente de ratificación',
  RATIFICADO: 'Ratificado',
  NO_RATIFICADO: 'No ratificado',
  ANULADO: 'Anulado',
};

export const NOMBRE_MEDIO_PAGO_EGRESO: Record<MedioPagoEgreso, string> = {
  TRANSFERENCIA: 'Transferencia',
  CHEQUE: 'Cheque',
  EFECTIVO: 'Efectivo',
  CONSIGNACION: 'Consignación',
  DEBITO_AUTOMATICO: 'Débito automático',
};

export const NOMBRE_DECISION: Record<DecisionVoto, string> = {
  APROBAR: 'Aprueba',
  RECHAZAR: 'Rechaza',
};

export const NOMBRE_ALERTA: Record<TipoAlertaControl, string> = {
  PAGO_SIN_RESPALDO: 'Pago sin respaldo bancario',
  SOPORTE_DUPLICADO: 'Soporte duplicado',
  EXONERACION_ALTA: 'Exoneración de parqueadero alta',
  DIFERENCIA_CAJA: 'Diferencia en caja',
  CAMBIO_CONFIGURACION: 'Cambio de configuración sensible',
  DEBITO_SIN_EGRESO: 'Débito sin egreso',
  EGRESO_NO_RATIFICADO: 'Egreso urgente no ratificado',
  PRESUPUESTO_EXCEDIDO: 'Presupuesto excedido',
};

export const NOMBRE_ESTADO_TURNO: Record<EstadoTurnoAuditoria, string> = {
  ASIGNADO: 'Por aceptar',
  ACEPTADO: 'En curso',
  DECLINADO: 'Declinado',
  CERRADO: 'Cerrado',
  SIN_CIERRE: 'Sin informe de cierre',
  REVOCADO: 'Revocado',
};

export const NOMBRE_SEVERIDAD: Record<SeveridadHallazgo, string> = {
  OBSERVACION: 'Observación',
  ALERTA: 'Alerta',
  CRITICO: 'Crítico',
};

export const NOMBRE_ESTADO_HALLAZGO: Record<EstadoHallazgo, string> = {
  ABIERTO: 'Abierto',
  RESPONDIDO: 'Respondido',
  CERRADO: 'Cerrado',
};

export const NOMBRE_EVIDENCIA: Record<TipoEvidencia, string> = {
  PAGO_CUOTA: 'Pago de cuota',
  EGRESO: 'Egreso',
  MOVIMIENTO_BANCARIO: 'Movimiento bancario',
  COBRO_PARQUEADERO: 'Cobro de parqueadero',
  TURNO_CAJA: 'Turno de caja',
  CUENTA_COBRO: 'Cuenta de cobro',
  SOLICITUD_CONFIGURACION: 'Solicitud de configuración',
  RADICADO: 'Factura o cuenta de cobro radicada',
  CONTRATO: 'Contrato de proveedor',
  ASAMBLEA: 'Asamblea',
};

export const NOMBRE_FORMATO_CONTABLE: Record<FormatoContable, string> = {
  CSV_GENERICO: 'CSV genérico',
  SIIGO: 'Siigo',
  WORLD_OFFICE: 'World Office',
  HELISA: 'Helisa',
};

export const NOMBRE_ESTADO_FACTURA: Record<EstadoFactura, string> = {
  PENDIENTE: 'Pendiente de emitir',
  ENVIADA: 'En validación DIAN',
  ACEPTADA: 'Aceptada por la DIAN',
  RECHAZADA: 'Rechazada',
  ANULADA: 'Anulada',
};

export const NOMBRE_ESTADO_NOTA_CREDITO: Record<EstadoNotaCredito, string> = {
  PENDIENTE: 'Nota crédito pendiente',
  ENVIADA: 'Nota crédito en validación',
  ACEPTADA: 'Nota crédito aceptada',
  RECHAZADA: 'Nota crédito rechazada',
};

export const NOMBRE_TIPO_INFORME: Record<TipoInforme, string> = {
  MENSUAL: 'Mensual',
  ANUAL_ASAMBLEA: 'Anual para la asamblea',
};

/** Fecha y hora legibles en Colombia. */
export function fechaHora(iso: string): string {
  return new Date(iso).toLocaleString('es-CO', { dateStyle: 'medium', timeStyle: 'short' });
}

/** Fecha (AAAA-MM-DD) legible sin desplazarla por la zona horaria. */
export function fecha(iso: string): string {
  const [anio, mes, dia] = iso.slice(0, 10).split('-').map(Number);
  return new Date(anio, mes - 1, dia).toLocaleDateString('es-CO', { dateStyle: 'medium' });
}
