import { tiempoRestante } from './tiempo-restante';

describe('tiempo restante', () => {
  const s = 1000;
  const min = 60 * s;
  const h = 60 * min;
  const d = 24 * h;

  it('muestra días, horas, minutos y segundos', () => {
    expect(tiempoRestante(6 * d + 23 * h + 5 * min + 12 * s)).toBe('6 d 23 h 05 min 12 s');
    expect(tiempoRestante(4 * h + 5 * min)).toBe('4 h 05 min 00 s');
  });

  it('en corto solo las dos unidades mayores', () => {
    expect(tiempoRestante(6 * d + 23 * h + 5 * min, true)).toBe('6 d 23 h');
    expect(tiempoRestante(3 * min + 10 * s, true)).toBe('3 min 10 s');
  });

  it('vencido cuando ya pasó', () => {
    expect(tiempoRestante(0)).toBe('Vencido');
  });
});
