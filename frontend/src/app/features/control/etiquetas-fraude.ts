import type {
  EstadoRevisionIA,
  EstadoSenal,
  FrecuenciaRevision,
  OrigenSenal,
  SeveridadSenal,
  TipoSenal,
} from '../../core/api/tipos';

export const NOMBRE_TIPO_SENAL: Record<TipoSenal, string> = {
  EGRESO_NO_RATIFICADO: 'Egreso urgente no ratificado',
  SOPORTE_REPETIDO: 'Soporte repetido',
  FACTURA_REPETIDA: 'Factura repetida',
  PAGO_SIN_MOVIMIENTO: 'Pagos sin movimiento bancario',
  ANULACIONES_REPETIDAS: 'Anulaciones repetidas',
  GASTO_CATEGORIA_ATIPICO: 'Gasto atípico en una categoría',
  PROVEEDOR_NUEVO_PAGO_ALTO: 'Proveedor nuevo con pago alto',
  FRACCIONAMIENTO: 'Posible fraccionamiento',
  EXONERACIONES_CONCENTRADAS: 'Exoneraciones concentradas',
  DIFERENCIAS_CAJA_CONCENTRADAS: 'Faltantes de caja concentrados',
  SOPORTE_NO_COINCIDE: 'El soporte no coincide con el registro',
  COMPROBANTE_SOSPECHOSO: 'Comprobante de pago sospechoso',
  FACTURA_POSTERIOR_AL_PAGO: 'Factura posterior al pago',
  CONCEPTO_NO_CORRESPONDE: 'El concepto no corresponde al gasto',
  PATRON_COMBINADO: 'Varias anomalías combinadas',
};

export const NOMBRE_ORIGEN_SENAL: Record<OrigenSenal, string> = {
  REGLA: 'Regla',
  ESTADISTICA: 'Estadística',
  IA: 'IA',
};

export const NOMBRE_SEVERIDAD_SENAL: Record<SeveridadSenal, string> = {
  BAJA: 'Baja',
  MEDIA: 'Media',
  ALTA: 'Alta',
};

export const NOMBRE_ESTADO_SENAL: Record<EstadoSenal, string> = {
  NUEVA: 'Nueva',
  EN_REVISION: 'En revisión',
  DESCARTADA: 'Descartada',
  CONVERTIDA_EN_HALLAZGO: 'Convertida en hallazgo',
};

export const NOMBRE_ESTADO_REVISION: Record<EstadoRevisionIA, string> = {
  EN_COLA: 'En cola',
  EN_PROCESO: 'En proceso',
  COMPLETADA: 'Completada',
  FALLIDA: 'Fallida',
};

export const NOMBRE_FRECUENCIA: Record<FrecuenciaRevision, string> = {
  SEMANAL: 'Semanal',
  MENSUAL: 'Mensual',
};
