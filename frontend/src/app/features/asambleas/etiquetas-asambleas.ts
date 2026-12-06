import type {
  EstadoAsamblea,
  EstadoVotacion,
  MayoriaVotacion,
  ModalidadAsamblea,
  OrigenAsistencia,
  Representacion,
  RetiroAsistencia,
  SistemaVotacion,
  TipoAsamblea,
} from '../../core/api/tipos';

export const NOMBRE_TIPO_ASAMBLEA: Record<TipoAsamblea, string> = {
  ORDINARIA: 'Ordinaria',
  EXTRAORDINARIA: 'Extraordinaria',
};

export const NOMBRE_MODALIDAD: Record<ModalidadAsamblea, string> = {
  PRESENCIAL: 'Presencial',
  VIRTUAL: 'Virtual',
  MIXTA: 'Mixta (presencial y virtual)',
};

export const NOMBRE_ESTADO_ASAMBLEA: Record<EstadoAsamblea, string> = {
  CONVOCADA: 'Convocada',
  EN_CURSO: 'En curso',
  CERRADA: 'Cerrada',
  SIN_QUORUM: 'Sin quórum',
  CANCELADA: 'Cancelada',
};

export const CLASE_ESTADO_ASAMBLEA: Record<EstadoAsamblea, string> = {
  CONVOCADA: 'tc-info',
  EN_CURSO: 'tc-espera',
  CERRADA: 'tc-ok',
  SIN_QUORUM: 'tc-mal',
  CANCELADA: 'tc-mal',
};

export const NOMBRE_SISTEMA: Record<SistemaVotacion, string> = {
  COEFICIENTE: 'Por coeficiente de copropiedad',
  UNIDAD: 'Un voto por unidad',
};

export const NOMBRE_MAYORIA: Record<MayoriaVotacion, string> = {
  SIMPLE: 'Mayoría simple (más de la mitad de lo representado)',
  CALIFICADA_70: 'Mayoría calificada (70 % del total)',
};

export const NOMBRE_ESTADO_VOTACION: Record<EstadoVotacion, string> = {
  PREPARADA: 'Preparada',
  ABIERTA: 'Abierta',
  CERRADA: 'Cerrada',
};

export const NOMBRE_REPRESENTACION: Record<Representacion, string> = {
  PROPIETARIO: 'Propietario',
  APODERADO: 'Apoderado',
};

export const NOMBRE_ORIGEN: Record<OrigenAsistencia, string> = {
  APP: 'Desde la app',
  MESA: 'En el salón',
};

export const NOMBRE_RETIRO: Record<RetiroAsistencia, string> = {
  ASISTENTE: 'se retiró',
  MESA: 'la mesa registró su retiro',
  CIERRE: 'cierre de la asamblea',
};

const NUMERO = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 2 });

/** Porcentaje con hasta dos decimales y coma decimal: «52,5 %». */
export function formatearPorcentaje(valor: number): string {
  return `${NUMERO.format(valor)} %`;
}

/** Peso de un voto o de lo representado según el sistema: coeficiente o unidades. */
export function formatearPeso(valor: number, sistema: SistemaVotacion): string {
  if (sistema === 'UNIDAD') return valor === 1 ? '1 unidad' : `${NUMERO.format(valor)} unidades`;
  return formatearPorcentaje(valor);
}

/** Parte de un total en porcentaje, para dibujar barras (0 si el total es 0). */
export function proporcion(parte: number, total: number): number {
  return total > 0 ? Math.min(100, (parte * 100) / total) : 0;
}

/** Puntos del orden del día escritos uno por línea. */
export function puntosDelOrden(texto: string): string[] {
  return texto
    .split('\n')
    .map((linea) => linea.trim())
    .filter((linea) => linea.length > 0);
}
