import { valorLegible } from './etiquetas';
import { porcentajeTexto } from './formato';

describe('porcentajes para mostrar', () => {
  it('salen con máximo dos decimales, coma y signo', () => {
    expect(porcentajeTexto('2.2500')).toBe('2,25 %');
    expect(porcentajeTexto('1.00')).toBe('1 %');
    expect(porcentajeTexto(19)).toBe('19 %');
    expect(porcentajeTexto('2.12345')).toBe('2,12 %');
  });

  it('los parámetros de porcentaje de la configuración se leen como porcentaje', () => {
    expect(valorLegible('2.5000', 'unidad.abc.coeficiente')).toBe('2,50 %');
    expect(valorLegible('1.00', 'cartera.porcentaje_fondo_imprevistos')).toBe('1 %');
    expect(valorLegible('19', 'contabilidad.porcentaje_iva')).toBe('19 %');
    expect(
      valorLegible({ tasaMensual: '1.8500', vigenteDesde: '2026-01-01' }, 'cartera.tasa_mora'),
    ).toBe('1,85 % mensual desde el 01/01/2026');
    expect(valorLegible('2.5000', 'general.nombre')).toBe('2.5000');
  });
});
