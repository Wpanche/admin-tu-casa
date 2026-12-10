import { describe, expect, it } from 'vitest';
import { esPegadoDeVariasCeldas, filasPegadas, leerReside, problemasDeFila } from './planilla';

describe('filasPegadas', () => {
  it('separa filas y celdas como las copia Excel', () => {
    expect(filasPegadas('Ana Gómez\tana@correo.co\tSí\r\nLuis Díaz\tluis@correo.co\tNo\r\n')).toEqual([
      ['Ana Gómez', 'ana@correo.co', 'Sí'],
      ['Luis Díaz', 'luis@correo.co', 'No'],
    ]);
  });

  it('conserva las filas vacías intermedias (unidades que se saltan)', () => {
    expect(filasPegadas('Ana\n\nLuis')).toEqual([['Ana'], [''], ['Luis']]);
  });
});

describe('esPegadoDeVariasCeldas', () => {
  it('un valor suelto se pega normal en la casilla', () => {
    expect(esPegadoDeVariasCeldas('Ana Gómez')).toBe(false);
    expect(esPegadoDeVariasCeldas('Ana Gómez\n')).toBe(false);
  });

  it('varias columnas o filas se reparten en la planilla', () => {
    expect(esPegadoDeVariasCeldas('Ana\tana@correo.co')).toBe(true);
    expect(esPegadoDeVariasCeldas('Ana\nLuis')).toBe(true);
  });
});

describe('leerReside', () => {
  it('entiende sí y no en sus formas comunes', () => {
    for (const v of ['Sí', 'si', 'X', '1', 'VERDADERO']) expect(leerReside(v)).toBe(true);
    for (const v of ['No', 'n', '0', 'falso', '']) expect(leerReside(v)).toBe(false);
  });

  it('devuelve null si no lo entiende (se deja el valor anterior)', () => {
    expect(leerReside('quizás')).toBeNull();
  });
});

describe('problemasDeFila', () => {
  it('una fila vacía no tiene problemas: se ignora', () => {
    expect(problemasDeFila({ nombre: ' ', correo: '', reside: true })).toEqual([]);
  });

  it('pide nombre y un correo con dominio', () => {
    expect(problemasDeFila({ nombre: '', correo: 'ana@correo.co', reside: true })).toEqual(['Falta el nombre']);
    expect(problemasDeFila({ nombre: 'Ana', correo: '', reside: true })).toEqual(['Falta el correo']);
    expect(problemasDeFila({ nombre: 'Ana', correo: 'ana@correo', reside: true })).toEqual(['El correo no es válido']);
    expect(problemasDeFila({ nombre: 'Ana', correo: 'ana@correo.co', reside: false })).toEqual([]);
  });
});
