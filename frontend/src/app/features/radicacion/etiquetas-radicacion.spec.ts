import { contarDias } from './etiquetas-radicacion';

describe('contarDias', () => {
  it('cuenta los días hasta el vencimiento o desde que venció', () => {
    expect(contarDias('2026-12-04', '2026-12-04')).toBe('Vence hoy');
    expect(contarDias('2026-12-04', '2026-12-05')).toBe('Vence mañana');
    expect(contarDias('2026-12-04', '2026-12-10')).toBe('Vence en 6 días');
    expect(contarDias('2026-12-04', '2026-12-03')).toBe('Venció ayer');
    expect(contarDias('2026-12-04', '2026-11-30')).toBe('Venció hace 4 días');
  });
});
