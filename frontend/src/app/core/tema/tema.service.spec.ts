import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { esPreferenciaTema, TemaService } from './tema.service';

describe('TemaService', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => {
    localStorage.clear();
    delete document.documentElement.dataset['tema'];
  });

  it('por defecto sigue al sistema y no fija data-tema', () => {
    const tema = TestBed.inject(TemaService);
    expect(tema.preferencia()).toBe('sistema');
    expect(document.documentElement.dataset['tema']).toBeUndefined();
  });

  it('fija el tema elegido, lo recuerda y vuelve al sistema', () => {
    const tema = TestBed.inject(TemaService);
    tema.elegir('oscuro');
    TestBed.tick();
    expect(tema.oscuro()).toBe(true);
    expect(document.documentElement.dataset['tema']).toBe('oscuro');
    expect(localStorage.getItem('tc-tema')).toBe('oscuro');

    tema.elegir('claro');
    TestBed.tick();
    expect(tema.oscuro()).toBe(false);
    expect(document.documentElement.dataset['tema']).toBe('claro');

    tema.elegir('sistema');
    TestBed.tick();
    expect(document.documentElement.dataset['tema']).toBeUndefined();
    expect(localStorage.getItem('tc-tema')).toBeNull();
  });

  it('ignora valores guardados que no son una preferencia', () => {
    expect(esPreferenciaTema('oscuro')).toBe(true);
    expect(esPreferenciaTema('azul')).toBe(false);
    localStorage.setItem('tc-tema', 'azul');
    expect(TestBed.inject(TemaService).preferencia()).toBe('sistema');
  });
});
