import type { Devolucion, TramoDevolucion } from '../../core/api/tipos';
import { pesos, porcentajeTexto } from '../../shared/formato';

/** Devolución que correspondería al cancelar ahora (el servidor hace el cálculo definitivo). */
export interface EstimacionDevolucion {
  readonly porcentaje: number;
  readonly valor: number;
}

const MS_HORA = 3_600_000;

/**
 * Aplica el tramo de más horas mínimas que alcanza la anticipación entre `ahora` y el inicio de
 * la reserva, y redondea a pesos enteros la mitad hacia arriba, como el servidor. Sin un tramo
 * aplicable (política vacía) devuelve `null`.
 */
export function estimarDevolucion(
  tramos: readonly TramoDevolucion[],
  valor: number,
  inicio: Date,
  ahora: Date,
): EstimacionDevolucion | null {
  const horas = (inicio.getTime() - ahora.getTime()) / MS_HORA;
  const aplicables = tramos.filter((t) => t.horasMinimas <= horas);
  if (aplicables.length === 0) return null;
  const tramo = aplicables.reduce((mayor, t) => (t.horasMinimas > mayor.horasMinimas ? t : mayor));
  return { porcentaje: tramo.porcentaje, valor: Math.round((valor * tramo.porcentaje) / 100) };
}

/** Política en una frase: «100 % con 72 h o más; 50 % con 24 h o más; 0 % con menos». */
export function describirPolitica(tramos: readonly TramoDevolucion[]): string {
  return [...tramos]
    .sort((a, b) => b.horasMinimas - a.horasMinimas)
    .map((t) =>
      t.horasMinimas === 0
        ? `${porcentajeTexto(t.porcentaje)} con menos anticipación`
        : `${porcentajeTexto(t.porcentaje)} con ${t.horasMinimas} h o más`,
    )
    .join('; ');
}

/** Estado de la devolución de una reserva cancelada, para el residente y la administración. */
export function textoDevolucion(d: Devolucion): string {
  switch (d.estado) {
    case 'SIN_DEVOLUCION':
      return d.horasAnticipacion
        ? `Sin devolución (${porcentajeTexto(d.porcentaje)} al cancelar con ${d.horasAnticipacion} h de anticipación)`
        : 'Sin devolución';
    case 'PENDIENTE':
      return `Devolución pendiente de ${pesos(d.valor)} (${porcentajeTexto(d.porcentaje)})`;
    case 'PAGADA':
      return `Devolución de ${pesos(d.valor)} pagada`;
  }
}
