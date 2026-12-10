import type { Presupuesto, ProyectoPresupuesto } from '../../core/api/tipos';
import { pasosPresupuesto } from './asistente-presupuesto';

function proyecto(totalGastos: number, totalIngresos = 0): ProyectoPresupuesto {
  const aRepartir = totalGastos - totalIngresos;
  const cuotaMensual = Math.ceil(aRepartir / 12);
  return {
    gastos: [],
    ingresos: [],
    totalGastos,
    totalIngresos,
    aRepartir,
    cuotaMensual,
    porcentajeFondo: '1.00',
    fondoMensual: Math.round(cuotaMensual / 100),
  };
}

function vista(cambios: Partial<Presupuesto> = {}): Presupuesto {
  return {
    anio: 2026,
    borrador: proyecto(0),
    borradorDifiere: true,
    versiones: [],
    cuotaVigente: null,
    ...cambios,
  };
}

const estados = (v: Presupuesto) => pasosPresupuesto(v).map((p) => p.estado);

describe('pasosPresupuesto', () => {
  it('sin gastos todo está pendiente y lo dice', () => {
    const pasos = pasosPresupuesto(vista());
    expect(estados(vista())).toEqual([
      'OPCIONAL',
      'PENDIENTE',
      'OPCIONAL',
      'PENDIENTE',
      'PENDIENTE',
      'PENDIENTE',
      'OPCIONAL',
    ]);
    expect(pasos[1].situacion).toBe('Todavía ninguna categoría tiene presupuesto.');
    expect(pasos[5].situacion).toBe('Se habilita cuando registres la aprobación de la asamblea.');
  });

  it('con gastos e ingresos marca hechos los tres primeros pasos', () => {
    const v = vista({ borrador: proyecto(60_000_000, 2_400_000) });
    expect(estados(v).slice(1, 4)).toEqual(['HECHO', 'HECHO', 'HECHO']);
    expect(pasosPresupuesto(v)[1].situacion).toContain('al mes');
  });

  it('aprobado y facturado: la aprobación y la cuota quedan hechas', () => {
    const p = proyecto(60_000_000);
    const v = vista({
      borrador: p,
      borradorDifiere: false,
      cuotaVigente: p.cuotaMensual,
      versiones: [
        {
          version: 1,
          fechaAsamblea: '2026-03-15',
          proyecto: p,
          observaciones: null,
          aprobadoPor: 'Ana',
          aprobadoEn: '2026-03-16T00:00:00Z',
        },
      ],
    });
    const pasos = pasosPresupuesto(v);
    expect(pasos[4].estado).toBe('HECHO');
    expect(pasos[4].situacion).toBe('Aprobado por la asamblea del 15/03/2026.');
    expect(pasos[5].estado).toBe('HECHO');
  });

  it('si el borrador cambió tras aprobarse, la aprobación vuelve a pendiente', () => {
    const p = proyecto(60_000_000);
    const v = vista({
      borrador: proyecto(66_000_000),
      borradorDifiere: true,
      cuotaVigente: 4_000_000,
      versiones: [
        {
          version: 1,
          fechaAsamblea: '2026-03-15',
          proyecto: p,
          observaciones: null,
          aprobadoPor: 'Ana',
          aprobadoEn: '2026-03-16T00:00:00Z',
        },
      ],
    });
    const pasos = pasosPresupuesto(v);
    expect(pasos[4].estado).toBe('PENDIENTE');
    expect(pasos[4].situacion).toContain('el borrador cambió');
    expect(pasos[5].estado).toBe('PENDIENTE');
  });
});
