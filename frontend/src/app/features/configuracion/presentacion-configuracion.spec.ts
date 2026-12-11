import type { Solicitud } from '../../core/api/tipos';
import { presentarConfiguracion, valorDato } from './presentacion-configuracion';

type Cambio = Solicitud['cambios'][number];

function cambio(
  seccion: Cambio['seccion'],
  parametro: string,
  etiqueta: string,
  nuevo: unknown,
): Cambio {
  return { seccion, parametro, etiqueta, anterior: nuevo, nuevo };
}

describe('presentación de la configuración', () => {
  it('las unidades salen en fichas con su coeficiente y la suma', () => {
    const [unidades] = presentarConfiguracion([
      cambio('COEFICIENTES', 'unidad.a.coeficiente', 'Coeficiente de Torre 1 102', '49.5000'),
      cambio('COEFICIENTES', 'unidad.a.activa', 'Torre 1 102 activa', true),
      cambio('COEFICIENTES', 'unidad.b.coeficiente', 'Coeficiente de Torre 1 101', '50.5000'),
      cambio('COEFICIENTES', 'unidad.b.activa', 'Torre 1 101 activa', false),
    ]);
    expect(unidades.datos).toEqual([]);
    const grupo = unidades.grupos[0];
    expect(grupo.fichas.map((f) => [f.titulo, f.destacado])).toEqual([
      ['Torre 1 101', '50,50 %'],
      ['Torre 1 102', '49,50 %'],
    ]);
    expect(grupo.fichas[0].pastillas[0].texto).toBe('Inactiva');
    expect(grupo.resumen).toContainEqual({ etiqueta: 'Activas', valor: '1' });
  });

  it('las fichas llevan el icono del tipo de unidad y de vehículo', () => {
    const [unidades, parqueaderos] = presentarConfiguracion(
      [
        cambio('COEFICIENTES', 'unidad.a.coeficiente', 'Coeficiente de Local 1', '10'),
        cambio('PARQUEADEROS', 'parqueaderos.celda.1', 'Celda M-01', {
          codigo: 'M-01',
          categoria: 'COMUNAL',
          tipoVehiculo: 'MOTO',
          activo: true,
        }),
      ],
      new Map([['a', 'LOCAL']]),
    );
    expect(unidades.grupos[0].fichas[0]).toMatchObject({ icono: 'storefront', tipo: 'Local' });
    expect(unidades.grupos[0].resumen).toContainEqual({ etiqueta: 'Locales', valor: '1' });
    expect(parqueaderos.grupos[0].fichas[0]).toMatchObject({ icono: 'two_wheeler', tipo: 'Moto' });
  });

  it('las celdas, zonas, conceptos y categorías dejan de verse como JSON', () => {
    const secciones = presentarConfiguracion([
      cambio('PARQUEADEROS', 'parqueaderos.celda.1', 'Celda B-01', {
        zona: 'Bicicletero',
        activo: true,
        codigo: 'B-01',
        categoria: 'COMUNAL',
        tipoVehiculo: 'BICICLETA',
        unidadPrivadaId: null,
        reservableExternos: false,
      }),
      cambio('EGRESOS', 'egresos.categoria.1', 'Categoría de egreso: Aseo', {
        activa: true,
        nombre: 'Aseo',
        presupuestos: { '2026': 24000000 },
      }),
      cambio('CARTERA', 'cartera.concepto.1', 'Concepto: Cuota', {
        tipo: 'ORDINARIA',
        activo: true,
        nombre: 'Cuota de administración',
        valorBase: 12516667,
        porCoeficiente: true,
      }),
    ]);
    const texto = JSON.stringify(secciones);
    expect(texto).not.toContain('tipoVehiculo');
    expect(texto).toContain('Bicicleta · Comunal · Bicicletero');
    expect(texto).toContain('$24.000.000');
    expect(texto).toContain('$12.516.667 al mes');
  });

  it('los datos sueltos se leen en palabras', () => {
    expect(valorDato(cambio('PARQUEADEROS', 'parqueaderos.modalidad', 'Modalidad', 'MIXTO'))).toBe(
      'Mixtos (privados y comunales)',
    );
    expect(valorDato(cambio('EGRESOS', 'egresos.tope_urgente', 'Tope', 5000000))).toBe(
      '$5.000.000',
    );
    expect(
      valorDato(cambio('PARQUEADEROS', 'parqueaderos.metodos_permitidos', 'Métodos', ['EFECTIVO'])),
    ).toBe('Efectivo');
    expect(valorDato(cambio('PORTERIA', 'porteria.trasteo_dias', 'Días', [1, 6]))).toBe('Lun, Sáb');
    expect(
      valorDato(
        cambio('ZONAS_COMUNES', 'zonas.tramos_devolucion', 'Devolución', [
          { porcentaje: 100, horasMinimas: 0 },
        ]),
      ),
    ).toBe('100 % en cualquier momento');
  });
});
