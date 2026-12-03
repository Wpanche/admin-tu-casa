import type { EstadoCelda, EstadoCobro, MetodoPago, Pago } from '../../core/api/tipos';

/** Horas máximas que el residente puede prestar su celda (el backend también lo exige). */
export const MAX_HORAS_PRESTAMO = 24;
/** Rango de minutos aceptado para la hora estimada de llegada del aviso «Voy llegando». */
export const MIN_MINUTOS_LLEGADA = 1;
export const MAX_MINUTOS_LLEGADA = 180;

const pesos = new Intl.NumberFormat('es-CO', { maximumFractionDigits: 0 });

/** Valor en pesos colombianos sin decimales: `6000` → `$6.000`. */
export function formatearPesos(valor: number): string {
  return `$${pesos.format(valor)}`;
}

/** Duración legible: `45` → `45 min`, `125` → `2 h 5 min`. */
export function formatearMinutos(minutos: number): string {
  const total = Math.max(0, Math.round(minutos));
  const horas = Math.floor(total / 60);
  const resto = total % 60;
  if (horas === 0) return `${resto} min`;
  return resto === 0 ? `${horas} h` : `${horas} h ${resto} min`;
}

/** Estado de una celda propia, contado desde el punto de vista del residente. */
export const NOMBRE_ESTADO_MI_CELDA: Record<EstadoCelda, string> = {
  LIBRE: 'Libre',
  RESERVADA: 'Libre',
  OCUPADA_RESIDENTE: 'Ocupada por mi vehículo',
  OCUPADA_VISITANTE: 'Ocupada por un visitante',
  PRESTADA: 'Prestada: ocupada por un visitante',
  RESIDENTE_EN_CAMINO: 'Reservada: vas llegando',
  TIEMPO_EXCEDIDO: 'Ocupada por un visitante con tiempo excedido',
  FUERA_DE_SERVICIO: 'Fuera de servicio',
};

export const NOMBRE_ESTADO_COBRO: Record<EstadoCobro, string> = {
  PENDIENTE: 'Pendiente de pago',
  PAGADO: 'Pagado',
  EXONERADO: 'Exonerado (sin costo)',
  CARGADO_A_UNIDAD: 'Cargado a la cuenta de la unidad visitada',
};

export const NOMBRE_METODO_PAGO: Record<MetodoPago, string> = {
  EFECTIVO: 'Efectivo',
  WOMPI_NEQUI: 'Nequi (Wompi)',
  WOMPI_OTRO: 'Pago en línea (Wompi)',
  LLAVE_BRE_B: 'Transferencia con llave Bre-B',
};

/** Estado de un pago en palabras sencillas; depende del método (Wompi en curso, transferencia). */
export function describirEstadoPago(pago: Pick<Pago, 'metodo' | 'estado'>): string {
  switch (pago.estado) {
    case 'APROBADO':
      return 'Aprobado';
    case 'POR_CONCILIAR':
      return 'Transferencia por verificar';
    case 'PENDIENTE':
      return pago.metodo === 'WOMPI_NEQUI' || pago.metodo === 'WOMPI_OTRO' ? 'Pago en proceso' : 'Pendiente';
    case 'RECHAZADO':
      return 'Rechazado';
    case 'ANULADO':
      return 'Anulado';
  }
}

/** Minutos opcionales de «Voy llegando»: vacío → `null`; fuera de rango → mensaje de error. */
export function leerMinutosLlegada(texto: string): { minutos: number | null } | { error: string } {
  const limpio = texto.trim();
  if (limpio === '') return { minutos: null };
  const minutos = Number(limpio);
  if (!Number.isInteger(minutos) || minutos < MIN_MINUTOS_LLEGADA || minutos > MAX_MINUTOS_LLEGADA) {
    return { error: `Indica un número entero entre ${MIN_MINUTOS_LLEGADA} y ${MAX_MINUTOS_LLEGADA} minutos.` };
  }
  return { minutos };
}

/** Valida la hora de fin del préstamo: posterior a ahora y máximo 24 horas después. */
export function errorHastaPrestamo(hasta: Date, ahora: Date): string | null {
  if (Number.isNaN(hasta.getTime())) return 'Indica hasta cuándo prestas la celda.';
  if (hasta.getTime() <= ahora.getTime()) return 'La hora de fin debe ser posterior a ahora.';
  if (hasta.getTime() > ahora.getTime() + MAX_HORAS_PRESTAMO * 3_600_000) {
    return `Puedes prestar la celda máximo ${MAX_HORAS_PRESTAMO} horas.`;
  }
  return null;
}
