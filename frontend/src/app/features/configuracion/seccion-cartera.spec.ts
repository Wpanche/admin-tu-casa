import { describe, expect, it } from 'vitest';
import { claveConcepto } from './seccion-cartera';

describe('claveConcepto', () => {
  it('genera una clave válida para el API a partir del nombre', () => {
    expect(claveConcepto('Cuota de administración', new Set())).toBe('cuota-de-administracion');
    expect(claveConcepto('  ¡Multa!  ', new Set())).toBe('multa');
    expect(claveConcepto('***', new Set())).toBe('concepto');
  });

  it('evita repetir claves ya usadas en la misma propuesta', () => {
    expect(claveConcepto('Multa', new Set(['multa']))).toBe('multa-2');
    expect(claveConcepto('Multa', new Set(['multa', 'multa-2']))).toBe('multa-3');
  });
});
