import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { CuentaApi } from '../api/cuenta-api';
import type { Membresia, Perfil } from '../api/tipos';
import { SesionService } from './sesion.service';

function membresia(id: string, conjuntoId: string, rol: Membresia['rol']): Membresia {
  return { id, conjuntoId, conjuntoNombre: `Conjunto ${conjuntoId}`, rol, unidadId: null, unidad: null, tipoResidente: null, resideEnUnidad: false, fechaFin: null, veFinanzas: false };
}

const perfil: Perfil = {
  usuario: { id: 'u1', email: 'persona@pruebas.example.com', nombreCompleto: 'Persona', telefono: null, documentoIdentidad: null },
  superAdmin: false,
  membresias: [membresia('m1', 'a', 'ADMIN'), membresia('m2', 'b', 'RESIDENT'), membresia('m3', 'b', 'CONSEJO')],
  politicaDatosAceptada: true,
  politicaDatosPublicada: true,
  mfaRequerido: true,
  conjuntosConPoder: ['b'],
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

  it('dice si ve finanzas y si tiene un poder en el conjunto activo, según el API', () => {
    expect(sesion.veFinanzas()).toBe(false);
    expect(sesion.tienePoderAsamblea()).toBe(false);
    sesion.elegirConjunto('b');
    expect(sesion.tienePoderAsamblea()).toBe(true);
    expect(sesion.veFinanzas()).toBe(false);
    sesion.perfil.set({
      ...perfil,
      membresias: perfil.membresias.map((m) => (m.id === 'm2' ? { ...m, veFinanzas: true } : m)),
    });
    expect(sesion.veFinanzas()).toBe(true);
  });

  it('los órganos de control abren la ficha de cualquier unidad; el guarda, no', () => {
    sesion.elegirConjunto('b');
    expect(sesion.puedeVerUnidad('cualquiera')).toBe(true);
    expect(sesion.soloControl()).toBe(true);
    sesion.perfil.set({ ...perfil, membresias: [membresia('m4', 'a', 'GUARD')] });
    expect(sesion.puedeVerUnidad('cualquiera')).toBe(false);
    expect(sesion.soloControl()).toBe(false);
  });

  it('ignora una preferencia de un conjunto al que ya no pertenece', () => {
    sesion.elegirConjunto('c');
    expect(sesion.conjuntoActivoId()).toBe('a');
  });
});
