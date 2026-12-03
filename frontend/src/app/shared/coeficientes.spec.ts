import { aDiezmilesimas, CIEN_POR_CIENTO, formatearCoeficiente } from './coeficientes';

describe('coeficientes', () => {
  it('acepta coma o punto decimal con hasta 4 decimales', () => {
    expect(aDiezmilesimas('12,3456')).toBe(123_456);
    expect(aDiezmilesimas('0.1')).toBe(1_000);
    expect(aDiezmilesimas('100')).toBe(CIEN_POR_CIENTO);
  });

  it('rechaza valores fuera de rango o con más decimales', () => {
    expect(aDiezmilesimas('0')).toBeNull();
    expect(aDiezmilesimas('100.0001')).toBeNull();
    expect(aDiezmilesimas('1.23456')).toBeNull();
    expect(aDiezmilesimas('abc')).toBeNull();
  });

  it('suma sin errores de redondeo', () => {
    const suma = ['33.3333', '33.3333', '33.3334'].map((v) => aDiezmilesimas(v) ?? 0).reduce((a, b) => a + b, 0);
    expect(formatearCoeficiente(suma)).toBe('100.0000');
  });
});
