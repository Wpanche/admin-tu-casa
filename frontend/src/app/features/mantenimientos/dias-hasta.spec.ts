import { describe, expect, it } from 'vitest';
import { diasHasta } from './contratos-polizas';

describe('diasHasta', () => {
  it('cuenta días calendario entre fechas locales', () => {
    expect(diasHasta('2026-12-10', '2026-12-03')).toBe(7);
    expect(diasHasta('2026-12-03', '2026-12-03')).toBe(0);
    expect(diasHasta('2026-11-30', '2026-12-03')).toBe(-3);
  });

  it('no se descuadra en cambios de mes y año', () => {
    expect(diasHasta('2027-01-01', '2026-12-31')).toBe(1);
  });
});
