import { calendarioCuota } from './calendario-cuota';

const cuenta = (periodo: string, fechaVencimiento: string, saldoPendiente: number) => ({
  periodo,
  fechaVencimiento,
  saldoPendiente,
});

describe('calendarioCuota', () => {
  it('sin cuentas, antes del día límite, toca pagar este mes', () => {
    expect(calendarioCuota(1, 10, [], '2026-12-05')).toEqual({
      diaEmision: 1,
      diaLimitePago: 10,
      proximoPago: '2026-12-10',
      vencida: false,
    });
  });

  it('pasado el día límite y al día, toca pagar el mes siguiente (cambia de año)', () => {
    expect(calendarioCuota(1, 10, [], '2026-12-11').proximoPago).toBe('2027-01-10');
  });

  it('si ya pagó la cuenta del mes, el próximo pago es el del mes siguiente', () => {
    const pagada = cuenta('2026-12', '2026-12-10', 0);
    expect(calendarioCuota(1, 10, [pagada], '2026-12-03').proximoPago).toBe('2027-01-10');
  });

  it('con cuentas pendientes manda la fecha límite más antigua', () => {
    const cuentas = [cuenta('2026-12', '2026-12-10', 500), cuenta('2026-11', '2026-11-10', 300)];
    expect(calendarioCuota(1, 10, cuentas, '2026-12-11')).toMatchObject({
      proximoPago: '2026-11-10',
      vencida: true,
    });
  });

  it('una cuenta que vence hoy todavía no está vencida', () => {
    const cuentas = [cuenta('2026-12', '2026-12-11', 500)];
    expect(calendarioCuota(1, 10, cuentas, '2026-12-11').vencida).toBe(false);
  });
});
