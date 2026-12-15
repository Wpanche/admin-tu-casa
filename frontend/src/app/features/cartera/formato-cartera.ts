import type {
  CanalPagoCuota,
  EstadoCertificado,
  EstadoCorreo,
  EstadoCuentaCobro,
  EstadoPagoCuota,
  FormatoExtracto,
  MetodoPagoCuota,
  TipoCertificado,
  TipoDocumentoGenerado,
  TipoMovimientoFondo,
} from '../../core/api/tipos';

export { formatearPesos } from '../parqueaderos/residente-formato';

export const NOMBRE_ESTADO_CUENTA: Record<EstadoCuentaCobro, string> = {
  PENDIENTE: 'Pendiente',
  PAGO_PARCIAL: 'Pago parcial',
  PAGADA: 'Pagada',
  VENCIDA: 'Vencida',
  ANULADA: 'Anulada',
};

export const NOMBRE_ESTADO_PAGO: Record<EstadoPagoCuota, string> = {
  PENDIENTE_PASARELA: 'En proceso en la pasarela',
  EN_REVISION: 'En revisión',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
  ANULADO: 'Anulado',
};

export const NOMBRE_CANAL: Record<CanalPagoCuota, string> = {
  WOMPI: 'Pago en línea',
  LLAVE_BRE_B: 'Llave Bre-B',
  COMPROBANTE: 'Comprobante',
  EFECTIVO: 'Efectivo',
  RECAUDO_BANCARIO: 'Recaudo bancario',
};

export const NOMBRE_METODO: Record<MetodoPagoCuota, string> = {
  PSE: 'PSE',
  NEQUI: 'Nequi',
  DAVIPLATA: 'Daviplata',
  TARJETA: 'Tarjeta',
  BRE_B: 'Bre-B',
  TRANSFERENCIA: 'Transferencia',
  CONSIGNACION: 'Consignación',
  EFECTIVO: 'Efectivo',
  OTRO: 'Otro',
};

export const NOMBRE_TIPO_CERTIFICADO: Record<TipoCertificado, string> = {
  PAZ_Y_SALVO: 'Paz y salvo',
  CERTIFICADO_DEUDA: 'Certificado de deuda',
};

export const NOMBRE_ESTADO_CERTIFICADO: Record<EstadoCertificado, string> = {
  SOLICITADO: 'Solicitado',
  EMITIDO: 'Emitido',
  RECHAZADO: 'Rechazado',
  ANULADO: 'Anulado',
};

export const NOMBRE_FORMATO_EXTRACTO: Record<FormatoExtracto, string> = {
  BANCOLOMBIA: 'Extracto Bancolombia (CSV o Excel)',
  DAVIVIENDA: 'Extracto Davivienda (CSV o Excel)',
  GENERICO_CSV: 'Otro banco (indicar columnas)',
  RECAUDO_REFERENCIADO: 'Recaudo referenciado (Asobancaria 2001)',
};

export const NOMBRE_MOVIMIENTO_FONDO: Record<TipoMovimientoFondo, string> = {
  APORTE: 'Aporte de la facturación',
  USO: 'Uso aprobado por la asamblea',
  RENDIMIENTO: 'Rendimiento financiero',
  AJUSTE: 'Ajuste',
};

export const NOMBRE_DOCUMENTO: Record<TipoDocumentoGenerado, string> = {
  CUENTA_COBRO: 'Cuenta de cobro',
  RECIBO_PAGO: 'Recibo de pago',
  PAZ_Y_SALVO: 'Paz y salvo',
  CERTIFICADO_DEUDA: 'Certificado de deuda',
  INFORME_RECAUDO: 'Informe de recaudo',
  CITACION_DESCARGOS: 'Citación a descargos',
  DECISION_SANCION: 'Decisión de convivencia',
  INFORME_TRANSPARENCIA: 'Informe de transparencia',
  FACTURA_SUSCRIPCION: 'Factura de suscripción',
};

/**
 * Si anular un pago de este canal exige declarar la devolución (fecha y soporte): el dinero de
 * la pasarela y del recaudo bancario se devuelve por fuera de tuCasa (`DEVOLUCION_REQUERIDA`).
 */
export function requiereDevolucion(canal: CanalPagoCuota): boolean {
  return canal === 'WOMPI' || canal === 'RECAUDO_BANCARIO';
}

/** Periodo AAAA-MM de una fecha local. */
export function periodoDe(fecha: Date): string {
  return `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, '0')}`;
}

/** Valida un monto en pesos escrito por el usuario: entero positivo, sin decimales. */
export function leerMonto(texto: string): number | null {
  const limpio = texto.replace(/[$\s.]/g, '');
  if (!/^\d+$/.test(limpio)) return null;
  const valor = Number(limpio);
  return valor > 0 && Number.isSafeInteger(valor) ? valor : null;
}

export const NOMBRE_ESTADO_CORREO: Record<EstadoCorreo, string> = {
  EN_COLA: 'En cola',
  ENVIANDO: 'Enviando',
  ENVIADO: 'Enviado',
  ENTREGADO: 'Entregado',
  REBOTADO: 'Rebotado',
  QUEJA: 'Marcado como spam',
  FALLIDO: 'Falló',
  SUPRIMIDO: 'No enviado: correo suprimido',
  DESCARTADO: 'Descartado: conjunto inactivo',
};

/** Estado público de un certificado verificado por su código. */
export const NOMBRE_VERIFICACION: Record<string, string> = {
  VIGENTE: 'Vigente',
  VENCIDO: 'Vencido',
  ANULADO: 'Anulado',
};
