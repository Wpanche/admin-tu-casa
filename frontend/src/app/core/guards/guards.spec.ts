import { TestBed } from '@angular/core/testing';
import {
  type ActivatedRouteSnapshot,
  convertToParamMap,
  provideRouter,
  type RouterStateSnapshot,
  UrlTree,
} from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';
import { CuentaApi } from '../api/cuenta-api';
import type { Membresia, Rol, TipoResidente } from '../api/tipos';
import { SesionService } from '../sesion/sesion.service';
import { rolGuard, unidadGuard } from './guards';

const UNIDAD = 'unidad-1';

function membresia(
  rol: Rol,
  residente: { tipo: TipoResidente; reside: boolean } | null = null,
): Membresia {
  return {
    id: `m-${rol}`,
    conjuntoId: 'c1',
    conjuntoNombre: 'Conjunto',
    rol,
    unidadId: residente ? UNIDAD : null,
    unidad: residente ? 'Torre 1 101' : null,
    tipoResidente: residente?.tipo ?? null,
    resideEnUnidad: residente?.reside ?? false,
    fechaFin: null,
  };
}

const PROPIETARIO_NO_RESIDENTE = membresia('RESIDENT', { tipo: 'PROPIETARIO', reside: false });
const ARRENDATARIO = membresia('RESIDENT', { tipo: 'ARRENDATARIO', reside: true });

describe('guardas de ruta por rol', () => {
  let sesion: SesionService;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: CuentaApi, useValue: {} }],
    });
    sesion = TestBed.inject(SesionService);
  });

  function con(...membresias: Membresia[]): void {
    sesion.perfil.set({
      usuario: {
        id: 'u1',
        email: 'persona@pruebas.example.com',
        nombreCompleto: 'Persona',
        telefono: null,
        documentoIdentidad: null,
      },
      superAdmin: false,
      membresias,
      politicaDatosAceptada: true,
      politicaDatosPublicada: true,
      mfaRequerido: false,
    });
  }

  async function entra(
    guarda: typeof rolGuard,
    data: Record<string, unknown>,
    parametros: Record<string, string> = {},
  ): Promise<boolean> {
    const ruta = { data, paramMap: convertToParamMap(parametros) } as ActivatedRouteSnapshot;
    const resultado = await TestBed.runInInjectionContext(() =>
      guarda(ruta, {} as RouterStateSnapshot),
    );
    return !(resultado instanceof UrlTree) && resultado === true;
  }

  it('el propietario no residente no abre por URL lo que es de quien vive en la unidad', async () => {
    con(PROPIETARIO_NO_RESIDENTE);
    expect(await entra(rolGuard, { roles: ['RESIDENT'], soloHabitantes: true })).toBe(false);
    expect(await entra(rolGuard, { roles: ['RESIDENT'] })).toBe(true);
    expect(await entra(rolGuard, { roles: ['RESIDENT'], soloPropietarios: true })).toBe(true);
  });

  it('el arrendatario no abre los informes ni los anuncios de los propietarios', async () => {
    con(ARRENDATARIO);
    const informes = {
      roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
      propietarios: true,
    };
    expect(await entra(rolGuard, informes)).toBe(false);
    expect(await entra(rolGuard, { roles: ['RESIDENT'], soloPropietarios: true })).toBe(false);
    expect(await entra(rolGuard, { roles: ['RESIDENT'], soloHabitantes: true })).toBe(true);
  });

  it('el guarda entra a lo de portería aunque no viva en el conjunto', async () => {
    con(membresia('GUARD'));
    const correspondencia = { roles: ['GUARD', 'ADMIN', 'RESIDENT'], soloHabitantes: true };
    expect(await entra(rolGuard, correspondencia)).toBe(true);
  });

  it('respeta los roles excluidos y no deja pasar una ruta sin roles', async () => {
    con(membresia('ADMIN'), membresia('CONSEJO'));
    expect(await entra(rolGuard, { roles: ['CONSEJO'], excluir: ['ADMIN'] })).toBe(false);
    expect(await entra(rolGuard, { roles: [] })).toBe(false);
  });

  it('el detalle de una unidad es de la administración y de sus ocupantes', async () => {
    con(membresia('GUARD'));
    expect(await entra(unidadGuard, {}, { unidadId: UNIDAD })).toBe(false);
    con(ARRENDATARIO);
    expect(await entra(unidadGuard, {}, { unidadId: UNIDAD })).toBe(true);
    expect(await entra(unidadGuard, {}, { unidadId: 'otra' })).toBe(false);
    con(membresia('ADMIN'));
    expect(await entra(unidadGuard, {}, { unidadId: 'otra' })).toBe(true);
  });
});
