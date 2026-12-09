import type { Anuncio, EstadoAnuncio, TipoAnuncio } from '../../core/api/tipos';
import { NOMBRE_TIPO_UNIDAD } from '../../shared/etiquetas';
import { pesos } from '../../shared/formato';

/** Igual que el máximo de la API (``MAX_FOTOS_ANUNCIO``). */
export const MAX_FOTOS_ANUNCIO = 8;

export const NOMBRE_TIPO_ANUNCIO: Record<TipoAnuncio, string> = {
  ARRIENDO: 'Arriendo',
  VENTA: 'Venta',
};

export const NOMBRE_ESTADO_ANUNCIO: Record<EstadoAnuncio, string> = {
  PENDIENTE: 'Por revisar',
  APROBADO: 'Publicado',
  RECHAZADO: 'Necesita cambios',
  RETIRADO: 'Retirado',
};

export const CLASE_ESTADO_ANUNCIO: Record<EstadoAnuncio, string> = {
  PENDIENTE: 'tc-espera',
  APROBADO: 'tc-ok',
  RECHAZADO: 'tc-mal',
  RETIRADO: 'tc-info',
};

/** «Apartamento · 3 habitaciones · 2 baños · 78,5 m²»: solo lo que el anuncio trae. */
export function caracteristicas(a: Anuncio): string {
  const partes = [NOMBRE_TIPO_UNIDAD[a.tipoUnidad]];
  if (a.habitaciones != null) partes.push(`${a.habitaciones} hab.`);
  if (a.banos != null) partes.push(`${a.banos} baños`);
  if (a.parqueaderos != null) partes.push(`${a.parqueaderos} parq.`);
  if (a.areaM2 != null) partes.push(`${a.areaM2.toLocaleString('es-CO')} m²`);
  return partes.join(' · ');
}

/** Precio con su periodo: el arriendo es mensual. */
export function precio(a: Anuncio): string {
  return a.tipo === 'ARRIENDO' ? `${pesos(a.precio)} al mes` : pesos(a.precio);
}
