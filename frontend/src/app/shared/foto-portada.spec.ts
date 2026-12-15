import { describe, expect, it } from 'vitest';
import { fotoDePortada } from './foto-portada';

const fotos = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];

describe('foto de portada de la página pública', () => {
  it('usa la foto elegida', () => {
    expect(fotoDePortada({ fotos, fotoPortadaId: 'b' })).toBe('b');
  });

  it('sin elegir, usa la primera de la galería', () => {
    expect(fotoDePortada({ fotos, fotoPortadaId: null })).toBe('a');
    expect(fotoDePortada({ fotos })).toBe('a');
  });

  it('si la elegida ya no está, vuelve a la primera', () => {
    expect(fotoDePortada({ fotos, fotoPortadaId: 'z' })).toBe('a');
  });

  it('sin fotos no hay portada', () => {
    expect(fotoDePortada({ fotos: [], fotoPortadaId: 'b' })).toBeNull();
  });
});
