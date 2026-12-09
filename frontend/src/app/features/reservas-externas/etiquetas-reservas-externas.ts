import type {
  EstadoPagoExterno,
  EstadoReservaExterna,
  ReservaExterna,
  ReservaExternaPublica,
} from '../../core/api/tipos';

export const NOMBRE_ESTADO_RESERVA_EXTERNA: Record<EstadoReservaExterna, string> = {
  SOLICITADA: 'Por revisar',
  APROBADA: 'Esperando el pago',
  PAGO_EN_REVISION: 'Pago por verificar',
  CONFIRMADA: 'Confirmada',
  RECHAZADA: 'Rechazada',
  CANCELADA: 'Cancelada',
  VENCIDA: 'Vencida',
};

/** Clase de la pastilla de estado (``tc-ok`` para lo vigente y confirmado). */
export const CLASE_ESTADO_RESERVA_EXTERNA: Record<EstadoReservaExterna, string> = {
  SOLICITADA: 'tc-pastilla',
  APROBADA: 'tc-pastilla',
  PAGO_EN_REVISION: 'tc-pastilla',
  CONFIRMADA: 'tc-pastilla tc-ok',
  RECHAZADA: 'tc-pastilla',
  CANCELADA: 'tc-pastilla',
  VENCIDA: 'tc-pastilla',
};

export const NOMBRE_ESTADO_PAGO_EXTERNO: Record<EstadoPagoExterno, string> = {
  PENDIENTE: 'Pendiente',
  EN_REVISION: 'Por verificar',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
  ANULADO: 'Anulado',
};

const FECHA = new Intl.DateTimeFormat('es-CO', { dateStyle: 'long' });

function fechaLarga(fecha: string): string {
  // «2026-12-10» es una fecha del conjunto, sin hora: se lee como local.
  const [anio, mes, dia] = fecha.split('-').map(Number);
  return FECHA.format(new Date(anio, mes - 1, dia));
}

/** «Salón social · 10 de diciembre de 2026, 10:00 a 14:00 · 20 personas». */
export function franjaReservaExterna(r: ReservaExterna | ReservaExternaPublica): string {
  const partes = [r.recursoNombre];
  if (r.recurso === 'ZONA') {
    const horas =
      r.horaInicio && r.horaFin ? `, ${r.horaInicio.slice(0, 5)} a ${r.horaFin.slice(0, 5)}` : '';
    partes.push(`${fechaLarga(r.fecha)}${horas}`);
    if (r.asistentes) partes.push(`${r.asistentes} ${r.asistentes === 1 ? 'persona' : 'personas'}`);
  } else {
    const dias = r.dias ?? 1;
    partes.push(`desde el ${fechaLarga(r.fecha)}, ${dias} ${dias === 1 ? 'día' : 'días'}`);
    if (r.placa) partes.push(`placa ${r.placa}`);
  }
  return partes.join(' · ');
}
