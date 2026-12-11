import { describe, expect, it } from 'vitest';
import { puestosSugeridos } from './panel-eleccion-consejo';

describe('puestosSugeridos', () => {
  it('propone un número impar de 3 a 7 sin pasar de los postulantes', () => {
    expect([0, 1, 2, 3, 4, 5, 6, 7, 12].map(puestosSugeridos)).toEqual([1, 1, 2, 3, 3, 5, 5, 7, 7]);
  });
});
