import type {
  EstadoParaProveedor,
  EstadoRadicado,
  TipoDocumentoProveedor,
} from '../../core/api/tipos';

export const NOMBRE_TIPO_DOCUMENTO: Record<TipoDocumentoProveedor, string> = {
  FACTURA_ELECTRONICA: 'Factura',
  CUENTA_COBRO: 'Cuenta de cobro',
};

export const NOMBRE_ESTADO_RADICADO: Record<EstadoRadicado, string> = {
  RADICADO: 'Por gestionar',
  EN_EGRESO: 'En egreso',
  DEVUELTO: 'Devuelto',
};

export const NOMBRE_ESTADO_PROVEEDOR: Record<EstadoParaProveedor, string> = {
  RECIBIDO: 'Recibido',
  EN_TRAMITE: 'En trámite de pago',
  PAGADO: 'Pagado',
  DEVUELTO: 'Devuelto',
};

const DIA_MS = 86_400_000;

/** «vence hoy», «vence en 3 días», «venció hace 2 días» entre dos fechas AAAA-MM-DD. */
export function contarDias(hoy: string, vence: string): string {
  const dias = Math.round((Date.parse(vence) - Date.parse(hoy)) / DIA_MS);
  if (dias === 0) return 'Vence hoy';
  if (dias === 1) return 'Vence mañana';
  if (dias > 1) return `Vence en ${dias} días`;
  return dias === -1 ? 'Venció ayer' : `Venció hace ${-dias} días`;
}
