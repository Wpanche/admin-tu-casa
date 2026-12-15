import { describe, expect, it } from 'vitest';
import { leerMonto, periodoDe, requiereDevolucion } from './formato-cartera';

describe('formato-cartera', () => {
  it('calcula el periodo AAAA-MM de una fecha local', () => {
    expect(periodoDe(new Date(2026, 0, 31))).toBe('2026-01');
    expect(periodoDe(new Date(2026, 11, 1))).toBe('2026-12');
  });

  it('lee montos en pesos con o sin separador de miles', () => {
    expect(leerMonto('606.000')).toBe(606000);
    expect(leerMonto('$ 1.250.000')).toBe(1250000);
    expect(leerMonto('150000')).toBe(150000);
    expect(leerMonto('0')).toBeNull();
    expect(leerMonto('12,5')).toBeNull();
    expect(leerMonto('abc')).toBeNull();
  });

  it('exige declarar la devolución solo al anular pagos en línea o de recaudo bancario', () => {
    expect(requiereDevolucion('WOMPI')).toBe(true);
    expect(requiereDevolucion('RECAUDO_BANCARIO')).toBe(true);
    expect(requiereDevolucion('EFECTIVO')).toBe(false);
    expect(requiereDevolucion('COMPROBANTE')).toBe(false);
    expect(requiereDevolucion('LLAVE_BRE_B')).toBe(false);
  });
});
