import { haceCuanto } from './campana';

describe('haceCuanto', () => {
  const ahora = Date.parse('2026-12-10T12:00:00Z');
  const antes = (segundos: number) => new Date(ahora - segundos * 1000).toISOString();

  it('describe el tiempo transcurrido en palabras', () => {
    expect(haceCuanto(antes(20), ahora)).toBe('hace un momento');
    expect(haceCuanto(antes(5 * 60), ahora)).toBe('hace 5 minutos');
    expect(haceCuanto(antes(3 * 3600), ahora)).toBe('hace 3 horas');
    expect(haceCuanto(antes(86_400), ahora)).toBe('ayer');
    expect(haceCuanto(antes(40 * 86_400), ahora)).toBe('el mes pasado');
  });
});
