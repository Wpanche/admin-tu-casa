import type {
  ContactoComercio,
  EstadoEmprendimiento,
  EstadoPauta,
  EstadoReporte,
  EstadoTienda,
  OrigenEmprendimiento,
  TipoDocumentoTienda,
} from '../../core/api/tipos';

export const NOMBRE_ESTADO_EMPRENDIMIENTO: Record<EstadoEmprendimiento, string> = {
  PENDIENTE: 'Por revisar',
  PUBLICADO: 'Publicado',
  RECHAZADO: 'Rechazado',
  PAUSADO: 'Pausado',
  RETIRADO: 'Retirado',
};

export const CLASE_ESTADO_EMPRENDIMIENTO: Record<EstadoEmprendimiento, string> = {
  PENDIENTE: 'tc-espera',
  PUBLICADO: 'tc-ok',
  RECHAZADO: 'tc-mal',
  PAUSADO: 'tc-info',
  RETIRADO: '',
};

export const NOMBRE_ORIGEN: Record<OrigenEmprendimiento, string> = {
  CONJUNTO: 'Del conjunto',
  VECINDARIO: 'Del vecindario',
};

export const NOMBRE_ESTADO_TIENDA: Record<EstadoTienda, string> = {
  BORRADOR: 'Sin verificar',
  VERIFICADA: 'Verificada',
  SUSPENDIDA: 'Suspendida',
};

export const CLASE_ESTADO_TIENDA: Record<EstadoTienda, string> = {
  BORRADOR: 'tc-espera',
  VERIFICADA: 'tc-ok',
  SUSPENDIDA: 'tc-mal',
};

export const NOMBRE_TIPO_DOCUMENTO: Record<TipoDocumentoTienda, string> = {
  NIT: 'NIT',
  CEDULA: 'Cédula',
};

export const NOMBRE_ESTADO_PAUTA: Record<EstadoPauta, string> = {
  PENDIENTE_PAGO: 'Pendiente de pago',
  PAGADA: 'Pagada',
  ANULADA: 'Anulada',
};

export const CLASE_ESTADO_PAUTA: Record<EstadoPauta, string> = {
  PENDIENTE_PAGO: 'tc-espera',
  PAGADA: 'tc-ok',
  ANULADA: '',
};

export const NOMBRE_ESTADO_REPORTE: Record<EstadoReporte, string> = {
  ABIERTO: 'Abierto',
  ATENDIDO: 'Atendido',
  DESCARTADO: 'Descartado',
};

/** Una forma de contactar: WhatsApp, llamada o sitio web, con su enlace. */
export interface EnlaceContacto {
  readonly tipo: 'whatsapp' | 'telefono' | 'web';
  readonly texto: string;
  readonly icono: string;
  readonly url: string;
}

/** Enlaces de contacto directo, en el orden en que se ofrecen. */
export function enlacesDeContacto(contacto: ContactoComercio): EnlaceContacto[] {
  const enlaces: EnlaceContacto[] = [];
  if (contacto.whatsapp) {
    enlaces.push({
      tipo: 'whatsapp',
      texto: 'WhatsApp',
      icono: 'chat',
      url: `https://wa.me/${contacto.whatsapp.replace(/\D/g, '')}`,
    });
  }
  if (contacto.telefono) {
    enlaces.push({
      tipo: 'telefono',
      texto: 'Llamar',
      icono: 'call',
      url: `tel:${contacto.telefono}`,
    });
  }
  if (contacto.sitioWeb) {
    enlaces.push({ tipo: 'web', texto: 'Sitio web', icono: 'language', url: contacto.sitioWeb });
  }
  return enlaces;
}

/** Distancia en kilómetros con una cifra decimal (o en metros si es menos de 1 km). */
export function distancia(km: string): string {
  const valor = Number(km);
  if (valor < 1) return `${Math.round(valor * 1000)} m`;
  return `${valor.toLocaleString('es-CO', { maximumFractionDigits: 1 })} km`;
}
