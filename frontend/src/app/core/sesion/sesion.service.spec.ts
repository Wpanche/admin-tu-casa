import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { CuentaApi } from '../api/cuenta-api';
import type { Membresia, Perfil } from '../api/tipos';
import { SesionService } from './sesion.service';

function membresia(id: string, conjuntoId: string, rol: Membresia['rol']): Membresia {
  return { id, conjuntoId, conjuntoNombre: `Conjunto ${conjuntoId}`, rol, unidadId: null, unidad: null, tipoResidente: null, resideEnUnidad: false, fechaFin: null };
}

const perfil: Perfil = {
  usuario: { id: 'u1', email: 'persona@pruebas.example.com', nombreCompleto: 'Persona', telefono: null, documentoIdentidad: null },
  superAdmin: false,
  membresias: [membresia('m1', 'a', 'ADMIN'), membresia('m2', 'b', 'RESIDENT'), membresia('m3', 'b', 'CONSEJO')],
  politicaDatosAceptada: true,
  politicaDatosPublicada: true,
  mfaRequerido: true,
};

describe('SesionService', () => {
  let sesion: SesionService;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [{ provide: CuentaApi, useValue: {} }] });
    sesion = TestBed.inject(SesionService);
    sesion.perfil.set(perfil);
  });

  it('agrupa las membresías por conjunto y toma el primero por defecto', () => {
    expect(sesion.conjuntos().map((c) => c.id)).toEqual(['a', 'b']);
    expect(sesion.conjuntoActivoId()).toBe('a');
    expect(sesion.tieneRol('ADMIN')).toBe(true);
  });

  it('cambia los roles al elegir otro conjunto', () => {
    sesion.elegirConjunto('b');
    expect(sesion.tieneRol('ADMIN')).toBe(false);
    expect(sesion.tieneRol('RESIDENT', 'CONSEJO')).toBe(true);
  });

  it('ignora una preferencia de un conjunto al que ya no pertenece', () => {
    sesion.elegirConjunto('c');
    expect(sesion.conjuntoActivoId()).toBe('a');
  });
});
