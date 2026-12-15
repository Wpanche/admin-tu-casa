import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { describe, expect, it } from 'vitest';
import type { Perfil } from '../../core/api/tipos';
import { SesionService } from '../../core/sesion/sesion.service';
import { SinAcceso } from './sin-acceso';

function render(perfil: Partial<Perfil> | null): HTMLElement {
  TestBed.configureTestingModule({
    imports: [SinAcceso],
    providers: [
      provideRouter([]),
      { provide: SesionService, useValue: { perfil: signal(perfil) } },
    ],
  });
  const fixture = TestBed.createComponent(SinAcceso);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

function enlaces(el: HTMLElement): Record<string, string | null> {
  return Object.fromEntries(
    [...el.querySelectorAll('a')].map((a) => [a.textContent?.trim() ?? '', a.getAttribute('href')]),
  );
}

describe('SinAcceso', () => {
  it('al ex arrendatario le explica desde cuándo y lo lleva a «Mis datos»', () => {
    const el = render({ membresias: [], arriendoTerminadoEl: '2026-12-01' });
    expect(el.textContent).toContain('Tu arriendo terminó el 01/12/2026');
    expect(enlaces(el)).toEqual({ 'Mis datos': '/sin-acceso/mis-datos', Salir: '/auth/salir' });
  });

  it('sin sesión cargada solo ofrece salir', () => {
    const el = render(null);
    expect(el.textContent).toContain('no tiene acceso activo');
    expect(enlaces(el)).toEqual({ Salir: '/auth/salir' });
  });
});
