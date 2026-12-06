import { describe, expect, it } from 'vitest';
import type { Devolucion } from '../../core/api/tipos';
import { describirPolitica, estimarDevolucion, textoDevolucion } from './devolucion';

const POLITICA = [
  { horasMinimas: 0, porcentaje: 0 },
  { horasMinimas: 72, porcentaje: 100 },
  { horasMinimas: 24, porcentaje: 50 },
];
const INICIO = new Date(2026, 11, 20, 18, 0);

function antes(horas: number): Date {
  return new Date(INICIO.getTime() - horas * 3_600_000);
}

describe('devolución de reservas', () => {
  it('aplica el tramo de más horas que alcanza la anticipación', () => {
    expect(estimarDevolucion(POLITICA, 150_000, INICIO, antes(72))).toEqual({
      porcentaje: 100,
      valor: 150_000,
    });
    expect(estimarDevolucion(POLITICA, 150_000, INICIO, antes(30))).toEqual({
      porcentaje: 50,
      valor: 75_000,
    });
    expect(estimarDevolucion(POLITICA, 150_000, INICIO, antes(2))).toEqual({
      porcentaje: 0,
      valor: 0,
    });
  });

  it('redondea a pesos la mitad hacia arriba', () => {
    expect(
      estimarDevolucion([{ horasMinimas: 0, porcentaje: 50 }], 99_999, INICIO, antes(1))?.valor,
    ).toBe(50_000);
  });

  it('sin tramo aplicable no estima', () => {
    expect(
      estimarDevolucion([{ horasMinimas: 24, porcentaje: 50 }], 1000, INICIO, antes(1)),
    ).toBeNull();
  });

  it('describe la política de la más generosa a la menos', () => {
    expect(describirPolitica(POLITICA)).toBe(
      '100 % con 72 h o más; 50 % con 24 h o más; 0 % con menos anticipación',
    );
  });

  it('resume el estado de la devolución', () => {
    const base: Devolucion = {
      estado: 'PENDIENTE',
      valorPagado: 150_000,
      porcentaje: 50,
      valor: 75_000,
      motivo: 'Cambio de planes',
      horasAnticipacion: '30.00',
      horasMinimasTramo: 24,
      creadaEn: '2026-12-07T12:00:00-05:00',
      medio: null,
      fechaPago: null,
      referencia: null,
      tieneSoporte: false,
      pagadaEn: null,
      pagadaPorNombre: null,
    };
    expect(textoDevolucion(base)).toBe('Devolución pendiente de $75.000 (50 %)');
    expect(textoDevolucion({ ...base, estado: 'PAGADA' })).toBe('Devolución de $75.000 pagada');
    expect(textoDevolucion({ ...base, estado: 'SIN_DEVOLUCION', valor: 0, porcentaje: 0 })).toBe(
      'Sin devolución (0 % al cancelar con 30.00 h de anticipación)',
    );
  });
});
