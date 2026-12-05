import type {
  DireccionEventoDomicilios,
  DomicilioEsperado,
  EstadoAppDomicilios,
  EstadoDomicilio,
  EstadoEventoDomicilios,
} from '../../core/api/tipos';

export const NOMBRE_ESTADO_DOMICILIO: Record<EstadoDomicilio, string> = {
  ESPERADO: 'Esperado',
  INGRESO: 'Adentro',
  SALIDA: 'Salió',
  CANCELADO: 'Cancelado',
  VENCIDO: 'Vencido',
};

export const NOMBRE_ESTADO_APP: Record<EstadoAppDomicilios, string> = {
  ACTIVO: 'Activa',
  SUSPENDIDO: 'Suspendida',
};

export const NOMBRE_DIRECCION_EVENTO: Record<DireccionEventoDomicilios, string> = {
  ENTRANTE: 'Recibido',
  SALIENTE: 'Enviado',
};

export const NOMBRE_ESTADO_EVENTO: Record<EstadoEventoDomicilios, string> = {
  RECIBIDO: 'Recibido',
  PROCESADO: 'Procesado',
  RECHAZADO: 'Rechazado',
  PENDIENTE_ENVIO: 'Por enviar',
  ENVIADO: 'Enviado',
  FALLIDO: 'Fallido',
};

/** «Rappi · Pizzería», «Rappi», «Pizzería» o el texto genérico si el residente no dijo nada. */
export function descripcionDomicilio(d: Pick<DomicilioEsperado, 'aplicacion' | 'comercio'>): string {
  const partes = [d.aplicacion, d.comercio].filter((p): p is string => !!p);
  return partes.length > 0 ? partes.join(' · ') : 'Domicilio';
}
