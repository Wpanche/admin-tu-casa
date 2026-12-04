import { describe, expect, it } from 'vitest';
import {
  agruparMenu,
  claseGrupo,
  entradaDeRuta,
  GRUPOS_MENU,
  MENU_CONJUNTO,
  requiereRutaExacta,
} from './navegacion';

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
});
