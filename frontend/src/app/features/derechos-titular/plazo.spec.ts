import { describe, expect, it } from 'vitest';
import type { DetalleSolicitudTitular, EstadoSolicitudTitular } from '../../core/api/tipos';
import { clasePlazo, textoPlazo } from './plazo';

function detalle(
  dias: number,
  porVencer: boolean,
  estado: EstadoSolicitudTitular = 'RADICADA',
): DetalleSolicitudTitular {
  return {
    solicitud: { estado } as DetalleSolicitudTitular['solicitud'],
    alcance: null,
    diasHabilesRestantes: dias,
    porVencer,
  };
}

describe('plazo de las solicitudes de los titulares', () => {
  it('describe los días hábiles que faltan o los de retraso', () => {
    expect(textoPlazo(detalle(10, false))).toBe('Vence en 10 días hábiles');
    expect(textoPlazo(detalle(1, true))).toBe('Vence en 1 día hábil');
    expect(textoPlazo(detalle(0, true))).toBe('Vence hoy');
    expect(textoPlazo(detalle(-1, true))).toBe('Vencida hace 1 día hábil');
    expect(textoPlazo(detalle(-3, true))).toBe('Vencida hace 3 días hábiles');
  });

  it('no muestra plazo en las solicitudes cerradas', () => {
    expect(textoPlazo(detalle(-3, false, 'RESUELTA'))).toBe('');
  });

  it('marca en alerta las que están por vencer y las vencidas', () => {
    expect(clasePlazo(detalle(10, false))).toBe('tc-pastilla');
    expect(clasePlazo(detalle(2, true))).toBe('tc-pastilla tc-espera');
    expect(clasePlazo(detalle(-1, true))).toBe('tc-pastilla tc-mal');
  });
});
