import type { EstadoLicitacion, EstadoRegistro } from '../../core/api/tipos';

export const NOMBRE_ESTADO_LICITACION: Record<EstadoLicitacion, string> = {
  BORRADOR: 'Borrador',
  ABIERTA: 'Abierta',
  EN_JUSTIFICACION: 'Justificación ante el consejo',
  ADJUDICADA: 'Adjudicada',
  DESIERTA: 'Desierta',
  CANCELADA: 'Cancelada',
};

export const CLASE_ESTADO_LICITACION: Record<EstadoLicitacion, string> = {
  BORRADOR: 'tc-info',
  ABIERTA: 'tc-espera',
  EN_JUSTIFICACION: 'tc-espera',
  ADJUDICADA: 'tc-ok',
  DESIERTA: 'tc-mal',
  CANCELADA: 'tc-mal',
};

export const NOMBRE_ESTADO_REGISTRO: Record<EstadoRegistro, string> = {
  PENDIENTE: 'Por revisar',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
};

export const CLASE_ESTADO_REGISTRO: Record<EstadoRegistro, string> = {
  PENDIENTE: 'tc-espera',
  APROBADO: 'tc-ok',
  RECHAZADO: 'tc-mal',
};
