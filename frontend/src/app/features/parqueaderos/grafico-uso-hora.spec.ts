import { describe, expect, it } from 'vitest';
import { escalaRedonda, horaEnPosicion } from './grafico-uso-hora';

describe('escalaRedonda', () => {
  it('usa pasos enteros y redondos que cubren el máximo', () => {
    expect(escalaRedonda(0, 4)).toEqual({ tope: 1, paso: 1 });
    expect(escalaRedonda(3, 4)).toEqual({ tope: 3, paso: 1 });
    expect(escalaRedonda(7, 4)).toEqual({ tope: 8, paso: 2 });
    expect(escalaRedonda(37, 4)).toEqual({ tope: 40, paso: 10 });
    expect(escalaRedonda(180, 4)).toEqual({ tope: 200, paso: 50 });
    expect(escalaRedonda(90, 4)).toEqual({ tope: 100, paso: 25 });
  });
});

describe('horaEnPosicion', () => {
  it('reparte el ancho en 24 franjas y descarta lo que queda fuera', () => {
    expect(horaEnPosicion(40, 40, 240)).toBe(0);
    expect(horaEnPosicion(49.9, 40, 240)).toBe(0);
    expect(horaEnPosicion(50, 40, 240)).toBe(1);
    expect(horaEnPosicion(279, 40, 240)).toBe(23);
    expect(horaEnPosicion(39, 40, 240)).toBeNull();
    expect(horaEnPosicion(280, 40, 240)).toBeNull();
    expect(horaEnPosicion(50, 40, 0)).toBeNull();
  });
});
