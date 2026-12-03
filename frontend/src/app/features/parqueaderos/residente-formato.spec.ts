import { describe, expect, it } from 'vitest';
import {
  describirEstadoPago,
  errorHastaPrestamo,
  formatearMinutos,
  formatearPesos,
  leerMinutosLlegada,
} from './residente-formato';

describe('residente-formato', () => {
  it('formatea pesos colombianos con punto de miles y sin decimales', () => {
    expect(formatearPesos(6000)).toBe('$6.000');
    expect(formatearPesos(0)).toBe('$0');
    expect(formatearPesos(1234567)).toBe('$1.234.567');
  });

  it('formatea duraciones en horas y minutos', () => {
    expect(formatearMinutos(45)).toBe('45 min');
    expect(formatearMinutos(120)).toBe('2 h');
    expect(formatearMinutos(125)).toBe('2 h 5 min');
  });

  it('describe el estado del pago según el método', () => {
    expect(describirEstadoPago({ metodo: 'LLAVE_BRE_B', estado: 'POR_CONCILIAR' })).toBe('Transferencia por verificar');
    expect(describirEstadoPago({ metodo: 'WOMPI_OTRO', estado: 'PENDIENTE' })).toBe('Pago en proceso');
    expect(describirEstadoPago({ metodo: 'EFECTIVO', estado: 'PENDIENTE' })).toBe('Pendiente');
  });

  it('acepta minutos de llegada vacíos o entre 1 y 180', () => {
    expect(leerMinutosLlegada('')).toEqual({ minutos: null });
    expect(leerMinutosLlegada(' 15 ')).toEqual({ minutos: 15 });
    expect(leerMinutosLlegada('180')).toEqual({ minutos: 180 });
    expect('error' in leerMinutosLlegada('0')).toBe(true);
    expect('error' in leerMinutosLlegada('181')).toBe(true);
    expect('error' in leerMinutosLlegada('2.5')).toBe(true);
  });

  it('limita el préstamo a un instante futuro dentro de 24 horas', () => {
    const ahora = new Date(2026, 11, 3, 10, 0);
    expect(errorHastaPrestamo(new Date(2026, 11, 3, 18, 0), ahora)).toBeNull();
    expect(errorHastaPrestamo(new Date(2026, 11, 4, 10, 0), ahora)).toBeNull();
    expect(errorHastaPrestamo(new Date(2026, 11, 4, 10, 1), ahora)).toContain('24 horas');
    expect(errorHastaPrestamo(new Date(2026, 11, 3, 9, 59), ahora)).toContain('posterior');
    expect(errorHastaPrestamo(new Date(Number.NaN), ahora)).not.toBeNull();
  });
});
