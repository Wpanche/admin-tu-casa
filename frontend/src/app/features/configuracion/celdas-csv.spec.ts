import { describe, expect, it } from 'vitest';
import { analizarCsvCeldas, type ContextoCeldas, leerCsv, validarCelda } from './celdas-csv';

const contexto = (cambios: Partial<ContextoCeldas> = {}): ContextoCeldas => ({
  modalidad: 'MIXTO',
  codigosUsados: new Set(['V-01']),
  unidades: [
    { id: 'u-p12', etiqueta: 'P 12' },
    { id: 'u-p13', etiqueta: 'P 13' },
  ],
  unidadesUsadas: new Set(['u-p13']),
  ...cambios,
});

describe('leerCsv', () => {
  it('detecta punto y coma, respeta comillas y quita el BOM', () => {
    expect(leerCsv('\uFEFFcodigo;zona\r\nA-1;"Sótano; norte"\n')).toEqual([
      ['codigo', 'zona'],
      ['A-1', 'Sótano; norte'],
    ]);
  });

  it('admite comillas escapadas con coma como separador', () => {
    expect(leerCsv('a,b\n"x ""y""",z')).toEqual([
      ['a', 'b'],
      ['x "y"', 'z'],
    ]);
  });
});

describe('analizarCsvCeldas', () => {
  it('acepta filas válidas y resuelve la unidad privada por su etiqueta', () => {
    const csv = [
      'codigo,zona,tipo_vehiculo,categoria,unidad_privada',
      'p-12,Sótano 1,carro,privado, p  12 ',
      'C-01,Sótano 1,MOTO,COMUNAL,',
      'M-01,Primer piso,CARRO,movilidad reducida',
    ].join('\n');
    const analisis = analizarCsvCeldas(csv, contexto());
    expect(analisis.valido).toBe(true);
    expect(analisis.filas.map((f) => f.datos)).toEqual([
      {
        codigo: 'P-12',
        zona: 'Sótano 1',
        tipoVehiculo: 'CARRO',
        categoria: 'PRIVADO',
        unidadPrivadaId: 'u-p12',
      },
      {
        codigo: 'C-01',
        zona: 'Sótano 1',
        tipoVehiculo: 'MOTO',
        categoria: 'COMUNAL',
        unidadPrivadaId: null,
      },
      {
        codigo: 'M-01',
        zona: 'Primer piso',
        tipoVehiculo: 'CARRO',
        categoria: 'MOVILIDAD_REDUCIDA',
        unidadPrivadaId: null,
      },
    ]);
  });

  it('reporta los errores de cada fila con su número de línea', () => {
    const csv = [
      'codigo;zona;tipo_vehiculo;categoria;unidad_privada',
      'V-01;Sótano;CARRO;VISITANTE;',
      'A-1;;CAMION;COMUNAL;',
      'A-2;Sótano;CARRO;COMUNAL;P 12',
      'A-3;Sótano;CARRO;PRIVADO;P 13',
      'A-4;Sótano;CARRO;PRIVADO;P 99',
      'a-4;Sótano;CARRO;VISITANTE;',
    ].join('\n');
    const analisis = analizarCsvCeldas(csv, contexto({ modalidad: 'PRIVADO' }));
    expect(analisis.valido).toBe(false);
    const errores = Object.fromEntries(analisis.filas.map((f) => [f.linea, f.errores]));
    expect(errores[2]).toEqual(['El código V-01 ya existe.']);
    expect(errores[3]).toContain('La zona es obligatoria.');
    expect(errores[3]).toContain('El tipo de vehículo debe ser CARRO, MOTO o BICICLETA.');
    expect(errores[3]).toContain('La modalidad PRIVADO no admite celdas COMUNAL.');
    expect(errores[4]).toContain('Solo una celda PRIVADO puede corresponder a una unidad privada.');
    expect(errores[5]).toEqual(['La unidad privada ya corresponde a otra celda.']);
    expect(errores[6]).toEqual(['No hay una unidad PARQUEADERO activa «P 99».']);
    expect(errores[7]).toEqual(['El código A-4 ya existe.']);
  });

  it('exige el encabezado con las columnas obligatorias', () => {
    const analisis = analizarCsvCeldas('codigo,zona\nA-1,Sótano', contexto());
    expect(analisis.valido).toBe(false);
    expect(analisis.erroresGenerales).toEqual([
      'Faltan columnas en el encabezado: tipo_vehiculo, categoria.',
    ]);
  });

  it('rechaza un archivo sin celdas', () => {
    expect(
      analizarCsvCeldas('codigo,zona,tipo_vehiculo,categoria\n\n', contexto()).erroresGenerales,
    ).toEqual(['El archivo no tiene celdas.']);
  });
});

describe('validarCelda', () => {
  it('sin modalidad no se pueden crear celdas', () => {
    const errores = validarCelda(
      {
        codigo: 'V-02',
        zona: 'Sótano',
        tipoVehiculo: 'CARRO',
        categoria: 'VISITANTE',
        unidadPrivadaId: null,
      },
      contexto({ modalidad: 'SIN_PARQUEADERO' }),
    );
    expect(errores).toEqual(['Elige primero la modalidad de parqueaderos del conjunto.']);
  });

  it('valida el formato del código', () => {
    const errores = validarCelda(
      {
        codigo: '-X',
        zona: 'Sótano',
        tipoVehiculo: 'CARRO',
        categoria: 'VISITANTE',
        unidadPrivadaId: null,
      },
      contexto(),
    );
    expect(errores).toHaveLength(1);
  });
});
