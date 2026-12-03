import { describe, expect, it } from 'vitest';
import { aFechaHoraLocal, aFechaLocal, desdeFechaHoraLocal, rangoDelDia } from './fechas';

describe('fechas', () => {
  it('formatea para datetime-local y vuelve a ISO sin perder el instante', () => {
    const fecha = new Date(2026, 11, 3, 9, 5);
    const local = aFechaHoraLocal(fecha);
    expect(local).toBe('2026-12-03T09:05');
    expect(new Date(desdeFechaHoraLocal(local)).getTime()).toBe(fecha.getTime());
  });

  it('el rango del día cubre 24 horas desde la medianoche local', () => {
    const { desde, hasta } = rangoDelDia('2026-12-03');
    expect(new Date(desde).getTime()).toBe(new Date(2026, 11, 3).getTime());
    expect(new Date(hasta).getTime() - new Date(desde).getTime()).toBe(86_400_000);
    expect(aFechaLocal(new Date(2026, 0, 7))).toBe('2026-01-07');
  });
});
