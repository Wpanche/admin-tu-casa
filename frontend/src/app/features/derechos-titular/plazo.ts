import type { DetalleSolicitudTitular } from '../../core/api/tipos';

/** Texto del plazo de una solicitud abierta, en días hábiles (negativo: ya vencida). */
export function textoPlazo(d: DetalleSolicitudTitular): string {
  const estado = d.solicitud.estado;
  if (estado !== 'RADICADA' && estado !== 'EN_TRAMITE') return '';
  const dias = d.diasHabilesRestantes;
  if (dias < 0) return `Vencida hace ${-dias} ${dias === -1 ? 'día hábil' : 'días hábiles'}`;
  if (dias === 0) return 'Vence hoy';
  return `Vence en ${dias} ${dias === 1 ? 'día hábil' : 'días hábiles'}`;
}

/** Clase de la pastilla del plazo: en alerta si está por vencer o vencida. */
export function clasePlazo(d: DetalleSolicitudTitular): string {
  if (d.diasHabilesRestantes < 0) return 'tc-pastilla tc-mal';
  return d.porVencer ? 'tc-pastilla tc-espera' : 'tc-pastilla';
}
