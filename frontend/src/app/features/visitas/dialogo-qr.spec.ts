import { describe, expect, it } from 'vitest';
import type { Visita } from '../../core/api/tipos';
import { mensajeParaVisitante } from './dialogo-qr';

describe('mensajeParaVisitante', () => {
  it('incluye el conjunto, la unidad, el código corto y la exigencia del documento', () => {
    const visita = {
      nombreVisitante: 'Visitante de prueba',
      unidadEtiqueta: 'T1 101',
      codigoCorto: 'ABC234',
      fechaInicio: '2026-12-03T14:00:00Z',
      fechaFin: '2026-12-03T18:00:00Z',
    } as Visita;

    const mensaje = mensajeParaVisitante(visita, 'Conjunto de prueba');

    expect(mensaje).toContain('Visitante de prueba');
    expect(mensaje).toContain('Conjunto de prueba (T1 101)');
    expect(mensaje).toContain('ABC234');
    expect(mensaje).toContain('documento de identidad');
  });
});
