import { describe, expect, it } from 'vitest';
import { rangoFinArriendo } from './dialogo-fin-arriendo';

describe('rangoFinArriendo', () => {
  it('va desde hoy hasta diez años después del inicio', () => {
    expect(rangoFinArriendo('2026-12-14', '2026-01-15')).toEqual({
      min: '2026-12-14',
      max: '2036-01-15',
    });
  });

  it('si el arriendo aún no empieza, no termina antes de su inicio', () => {
    expect(rangoFinArriendo('2026-12-14', '2027-02-01')).toEqual({
      min: '2027-02-01',
      max: '2037-02-01',
    });
  });

  it('el 29 de febrero pasa al 28 si el año del tope no es bisiesto', () => {
    expect(rangoFinArriendo('2028-03-01', '2028-02-29').max).toBe('2038-02-28');
  });
});
