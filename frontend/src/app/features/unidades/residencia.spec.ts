import { describe, expect, it } from 'vitest';
import { motivoDePeriodo, rangoFechaEfectiva } from './residencia';

describe('motivoDePeriodo', () => {
  it('usa el motivo escrito por la administración', () => {
    expect(motivoDePeriodo({ origen: 'ADMIN', motivo: 'Se mudó a otra ciudad' })).toBe('Se mudó a otra ciudad');
  });

  it('sin motivo, explica el origen del periodo', () => {
    expect(motivoDePeriodo({ origen: 'ARRIENDO', motivo: null })).toBe('Arriendo de la unidad');
    expect(motivoDePeriodo({ origen: 'HOGAR', motivo: '  ' })).toBe('Siguió al titular de su hogar');
  });
});

describe('rangoFechaEfectiva', () => {
  it('va desde el periodo vigente hasta hoy', () => {
    expect(rangoFechaEfectiva('2026-12-06', { desde: '2026-01-15' })).toEqual({ min: '2026-01-15', max: '2026-12-06' });
  });

  it('sin periodo registrado no limita el inicio', () => {
    expect(rangoFechaEfectiva('2026-12-06', undefined)).toEqual({ min: null, max: '2026-12-06' });
  });
});
