import type { Configuracion } from '../../core/api/tipos';
import { NOMBRE_CUOTA, planAplicarCuota } from './aplicar-cuota';

type Parametro = Configuracion['secciones'][number]['parametros'][number];

function parametro(nombre: string, valor: unknown, pendiente = false): Parametro {
  return { parametro: nombre, etiqueta: nombre, valor: valor as Parametro['valor'], pendiente };
}

function configuracion(parametros: Parametro[]): Configuracion {
  return {
    etapa: 'EN_OPERACION',
    sumaCoeficientes: '100.0000',
    coeficientesCompletos: true,
    secciones: [{ seccion: 'CARTERA', parametros }],
    solicitudOperacion: null,
  } as Configuracion;
}

const ADMINISTRACION = 'cartera.concepto.00000000-0000-4000-8000-000000000001';
const concepto = (cambios: object = {}) => ({
  nombre: 'Administración',
  tipo: 'ORDINARIA',
  porCoeficiente: true,
  valorBase: 18_000_000,
  activo: true,
  ...cambios,
});

describe('planAplicarCuota', () => {
  it('actualiza el valor base del concepto ordinario por coeficiente', () => {
    const plan = planAplicarCuota(
      configuracion([
        parametro(ADMINISTRACION, concepto()),
        parametro('cartera.concepto.x', concepto({ tipo: 'EXTRAORDINARIA' })),
        parametro('cartera.porcentaje_fondo_imprevistos', '1.00'),
      ]),
      20_000_000,
      '1',
    );
    expect(plan).toEqual({
      cambios: [{ parametro: ADMINISTRACION, valor: concepto({ valorBase: 20_000_000 }) }],
      concepto: 'Administración',
      crea: false,
    });
  });

  it('crea la cuota si no hay concepto ordinario y ajusta el fondo si cambió', () => {
    const plan = planAplicarCuota(
      configuracion([
        parametro(ADMINISTRACION, concepto({ activo: false })),
        parametro('cartera.porcentaje_fondo_imprevistos', '1.00'),
      ]),
      20_000_000,
      '2.5',
    );
    expect(plan).toEqual({
      cambios: [
        {
          parametro: 'cartera.concepto.nuevo.cuota-de-administracion',
          valor: {
            nombre: NOMBRE_CUOTA,
            tipo: 'ORDINARIA',
            porCoeficiente: true,
            valorBase: 20_000_000,
          },
        },
        { parametro: 'cartera.porcentaje_fondo_imprevistos', valor: '2.5' },
      ],
      concepto: NOMBRE_CUOTA,
      crea: true,
    });
  });

  it('no adivina entre varios conceptos ordinarios por coeficiente', () => {
    const plan = planAplicarCuota(
      configuracion([
        parametro(ADMINISTRACION, concepto()),
        parametro('cartera.concepto.otro', concepto({ nombre: 'Vigilancia' })),
      ]),
      20_000_000,
      '1',
    );
    expect('error' in plan && plan.error).toContain('varios conceptos');
  });

  it('no propone si ya hay una solicitud pendiente sobre la cuota', () => {
    const plan = planAplicarCuota(
      configuracion([parametro(ADMINISTRACION, concepto(), true)]),
      20_000_000,
      '1',
    );
    expect('error' in plan && plan.error).toContain('solicitud pendiente');
  });
});
