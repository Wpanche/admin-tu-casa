import { describe, expect, it } from 'vitest';
import {
  agruparMenu,
  claseGrupo,
  entradaDeRuta,
  GRUPOS_MENU,
  MENU_CONJUNTO,
  requiereRutaExacta,
  tieneRolDeEntrada,
} from './navegacion';
import type { Rol } from '../core/api/tipos';

describe('navegación', () => {
  it('toda entrada del conjunto pertenece a un grupo conocido', () => {
    for (const e of MENU_CONJUNTO) expect(GRUPOS_MENU).toContain(e.grupo);
  });

  it('agrupa en el orden definido y omite grupos vacíos', () => {
    const secciones = agruparMenu(MENU_CONJUNTO.filter((e) => e.roles.includes('RESIDENT')));
    const grupos = secciones.map((s) => s.grupo);
    expect(grupos).toEqual(GRUPOS_MENU.filter((g) => grupos.includes(g)));
    expect(grupos).toContain('Mi hogar');
    expect(grupos).not.toContain('Finanzas');
    expect(secciones.flatMap((s) => s.entradas)).toHaveLength(
      MENU_CONJUNTO.filter((e) => e.roles.includes('RESIDENT')).length,
    );
  });

  it('exige ruta exacta solo cuando otra entrada cuelga de ella', () => {
    expect(requiereRutaExacta('/control', MENU_CONJUNTO)).toBe(true);
    expect(requiereRutaExacta('/porteria', MENU_CONJUNTO)).toBe(true);
    expect(requiereRutaExacta('/pqrs', MENU_CONJUNTO)).toBe(false);
  });

  it('da a cada grupo una clase de color distinta', () => {
    const clases = GRUPOS_MENU.map(claseGrupo);
    expect(new Set(clases).size).toBe(GRUPOS_MENU.length);
    expect(claseGrupo('Finanzas')).toBe('tc-grupo-finanzas');
    expect(claseGrupo(undefined)).toBe('tc-grupo-plataforma');
  });

  it('ubica la URL en la entrada del menú más específica', () => {
    expect(entradaDeRuta('/control/senales?x=1', MENU_CONJUNTO)?.ruta).toBe('/control/senales');
    expect(entradaDeRuta('/control/hallazgos/abc', MENU_CONJUNTO)?.ruta).toBe('/control');
    expect(entradaDeRuta('/pqrsx', MENU_CONJUNTO)).toBeNull();
  });

  it('oculta al propietario no residente lo que es de quien vive en la unidad', () => {
    const visitas = MENU_CONJUNTO.find((e) => e.ruta === '/visitas')!;
    const correspondencia = MENU_CONJUNTO.find((e) => e.ruta === '/correspondencia')!;
    const pagos = MENU_CONJUNTO.find((e) => e.ruta === '/mis-pagos')!;
    const residente = new Set<Rol>(['RESIDENT']);
    expect(tieneRolDeEntrada(visitas, residente, false)).toBe(false);
    expect(tieneRolDeEntrada(visitas, residente, true)).toBe(true);
    expect(tieneRolDeEntrada(pagos, residente, false)).toBe(true);
    // El guarda ve la correspondencia aunque no viva en el conjunto.
    expect(tieneRolDeEntrada(correspondencia, new Set<Rol>(['GUARD']), false)).toBe(true);
  });
});
