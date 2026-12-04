import {
  formatearPeso,
  formatearPorcentaje,
  proporcion,
  puntosDelOrden,
} from './etiquetas-asambleas';

describe('etiquetas de asambleas', () => {
  it('formatea porcentajes y pesos según el sistema de votación', () => {
    expect(formatearPorcentaje(52.5)).toBe('52,5 %');
    expect(formatearPeso(30, 'COEFICIENTE')).toBe('30 %');
    expect(formatearPeso(1, 'UNIDAD')).toBe('1 unidad');
    expect(formatearPeso(3, 'UNIDAD')).toBe('3 unidades');
  });

  it('calcula la proporción sin pasar de 100 ni dividir por cero', () => {
    expect(proporcion(25, 50)).toBe(50);
    expect(proporcion(10, 0)).toBe(0);
    expect(proporcion(120, 100)).toBe(100);
  });

  it('toma un punto del orden del día por línea, sin las vacías', () => {
    expect(puntosDelOrden(' Verificación del quórum \n\nInforme de gestión\n')).toEqual([
      'Verificación del quórum',
      'Informe de gestión',
    ]);
  });
});
