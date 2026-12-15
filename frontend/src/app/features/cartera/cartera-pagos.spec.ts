import { describe, expect, it } from 'vitest';
import type { PagoCuota } from '../../core/api/tipos';
import { rangoInicial, totalAprobado } from './cartera-pagos';

describe('rangoInicial', () => {
  it('va del primer día de hace dos meses hasta hoy', () => {
    expect(rangoInicial(new Date(2026, 11, 15))).toEqual({
      desde: '2026-10-01',
      hasta: '2026-12-15',
    });
  });

  it('cruza el cambio de año', () => {
    expect(rangoInicial(new Date(2027, 0, 9))).toEqual({
      desde: '2026-11-01',
      hasta: '2027-01-09',
    });
  });
});

describe('totalAprobado', () => {
  const pago = (monto: number, estado: PagoCuota['estado']) => ({ monto, estado }) as PagoCuota;

  it('suma solo los pagos aprobados', () => {
    expect(totalAprobado([pago(100, 'APROBADO'), pago(50, 'ANULADO'), pago(30, 'APROBADO')])).toBe(
      130,
    );
  });
});
