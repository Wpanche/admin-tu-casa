import { describe, expect, it } from 'vitest';
import { contar, periodo, pesos, porcentaje } from './formato';

describe('formato', () => {
  it('formatea pesos con punto de miles y signo antes del símbolo', () => {
    expect(pesos(0)).toBe('$0');
    expect(pesos(6000)).toBe('$6.000');
    expect(pesos(1234567.4)).toBe('$1.234.567');
    expect(pesos(-2500)).toBe('-$2.500');
    expect(pesos(-0.2)).toBe('$0');
  });

  it('formatea porcentajes con coma decimal', () => {
    expect(porcentaje(12.5)).toBe('12,5 %');
    expect(porcentaje(100)).toBe('100 %');
    expect(porcentaje(33.333, 2)).toBe('33,33 %');
  });

  it('nombra el periodo contable', () => {
    expect(periodo('2026-03')).toBe('marzo de 2026');
    expect(periodo('2026-12')).toBe('diciembre de 2026');
    expect(periodo('2026-13')).toBe('2026-13');
    expect(periodo('marzo')).toBe('marzo');
  });

  it('concuerda el sustantivo con la cantidad', () => {
    expect(contar(1, 'póliza vencida', 'pólizas vencidas')).toBe('1 póliza vencida');
    expect(contar(0, 'póliza vencida', 'pólizas vencidas')).toBe('0 pólizas vencidas');
    expect(contar(3, 'contrato', 'contratos')).toBe('3 contratos');
  });
});
