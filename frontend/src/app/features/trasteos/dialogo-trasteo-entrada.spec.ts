import { describe, expect, it } from 'vitest';
import { rangoTrasteoEntrada } from './dialogo-trasteo-entrada';

describe('rangoTrasteoEntrada', () => {
  it('va desde siete días antes del inicio hasta el fin del arriendo', () => {
    expect(rangoTrasteoEntrada('2026-12-01', '2027-01-03', '2027-12-31')).toEqual({
      min: '2026-12-27',
      max: '2027-12-31',
    });
  });

  it('nunca empieza antes de hoy', () => {
    expect(rangoTrasteoEntrada('2026-12-15', '2026-12-18', null)).toEqual({
      min: '2026-12-15',
      max: null,
    });
  });
});
