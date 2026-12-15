import { describe, expect, it } from 'vitest';
import type { Route } from '@angular/router';
import { rutasPortal } from '../rutas-portal';
import { rolGuard } from '../core/guards/guards';
import {
  agruparMenu,
  claseGrupo,
  cumpleRegla,
  entradaDeRuta,
  entradasVisibles,
  GRUPOS_MENU,
  MENU_CONJUNTO,
  type PerfilAcceso,
  type ReglaAcceso,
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

  describe('matriz del menú por rol', () => {
    const SIN_COMPLEMENTOS = { vigilancia: false, tiendas: false, emprendimientos: false };
    const TODOS_LOS_COMPLEMENTOS = { vigilancia: true, tiendas: true, emprendimientos: true };

    function perfilDe(roles: Rol[], propietario = false, habita = false): PerfilAcceso {
      return { roles: new Set(roles), propietario, habita };
    }

    function visibles(perfil: PerfilAcceso, complementos = SIN_COMPLEMENTOS): string[] {
      return entradasVisibles(MENU_CONJUNTO, perfil, complementos)
        .map((e) => e.ruta)
        .sort();
    }

    const TODOS = ['/inicio', '/comunicados', '/zonas-comunes', '/unidades'];
    const CONTROL = [
      ...TODOS,
      '/pqrs',
      '/asambleas',
      '/documentos',
      '/admin/parqueaderos',
      '/mantenimientos',
      '/pagina-publica',
      '/admin/cartera',
      '/egresos',
      '/licitaciones',
      '/radicacion',
      '/presupuesto',
      '/control',
      '/transparencia',
      '/suscripcion',
    ];
    const RESIDENTE = [...TODOS, '/pqrs', '/convivencia', '/mis-pagos', '/cartera', '/documentos'];
    const HABITANTE = ['/visitas', '/parqueadero', '/domicilios', '/correspondencia', '/trasteos'];
    const PROPIETARIO = [
      '/asambleas',
      '/mis-anuncios',
      '/presupuesto',
      '/control',
      '/transparencia',
    ];

    const casos: [string, PerfilAcceso, string[]][] = [
      [
        'administración',
        perfilDe(['ADMIN']),
        [
          ...CONTROL,
          '/reservas-externas',
          '/convivencia',
          '/parqueaderos/mapa',
          '/caja',
          '/correspondencia',
          '/trasteos',
          '/porteria/minuta',
          '/vehiculos-mascotas',
          '/admin/usuarios',
          '/admin/seguridad',
          '/contabilidad',
          '/admin/configuracion',
          '/consejo-administracion',
          '/solicitudes-titular',
        ],
      ],
      [
        'guarda',
        perfilDe(['GUARD']),
        [
          ...TODOS,
          '/porteria',
          '/reservas-externas',
          '/parqueaderos/mapa',
          '/caja',
          '/correspondencia',
          '/trasteos',
          '/porteria/minuta',
          '/vehiculos-mascotas',
        ],
      ],
      [
        'consejo',
        perfilDe(['CONSEJO']),
        [...CONTROL, '/convivencia', '/consejo-administracion', '/consejo'],
      ],
      // El auditor y el revisor leen la contabilidad (el API les da ROLES_LECTURA).
      ['auditor', perfilDe(['AUDITOR']), [...CONTROL, '/contabilidad']],
      ['revisor fiscal', perfilDe(['REVISOR_FISCAL']), [...CONTROL, '/contabilidad']],
      [
        'propietario residente',
        perfilDe(['RESIDENT'], true, true),
        [...RESIDENTE, ...HABITANTE, ...PROPIETARIO],
      ],
      [
        'propietario no residente',
        perfilDe(['RESIDENT'], true, false),
        [...RESIDENTE, ...PROPIETARIO],
      ],
      // Arrendatario y familiar: sin asambleas, anuncios ni informes de los propietarios.
      ['arrendatario', perfilDe(['RESIDENT'], false, true), [...RESIDENTE, ...HABITANTE]],
      [
        'consejero propietario residente',
        perfilDe(['RESIDENT', 'CONSEJO'], true, true),
        [
          ...CONTROL,
          ...RESIDENTE,
          ...HABITANTE,
          ...PROPIETARIO,
          '/consejo-administracion',
          '/consejo',
        ],
      ],
    ];

    it.each(casos)('%s', (_nombre, perfil, esperadas) => {
      expect(visibles(perfil)).toEqual([...new Set(esperadas)].sort());
    });

    it('los complementos encendidos suman sus entradas solo a quien corresponde', () => {
      const con = (perfil: PerfilAcceso) => visibles(perfil, TODOS_LOS_COMPLEMENTOS);
      expect(con(perfilDe(['CONSEJO']))).toEqual(
        expect.arrayContaining(['/comercio/emprendimientos', '/control/senales']),
      );
      expect(con(perfilDe(['RESIDENT'], false, true))).toEqual(
        expect.arrayContaining(['/comercio/emprendimientos', '/comercio/tiendas']),
      );
      expect(con(perfilDe(['RESIDENT'], false, true))).not.toContain('/control/senales');
      // El ADMIN que además es consejero no revisa señales: una puede involucrarlo.
      expect(con(perfilDe(['ADMIN', 'CONSEJO']))).not.toContain('/control/senales');
      expect(con(perfilDe(['GUARD']))).not.toContain('/comercio/emprendimientos');
    });
  });

  describe('rutas y menú coinciden', () => {
    /** Ruta con `rolGuard`, por su URL (sin la barra inicial). */
    function rutasConGuarda(lista: readonly Route[], prefijo = ''): Map<string, Route> {
      const mapa = new Map<string, Route>();
      for (const r of lista) {
        const camino = [prefijo, r.path].filter(Boolean).join('/');
        if (r.canActivate?.includes(rolGuard)) mapa.set(camino, r);
        if (r.children) for (const [k, v] of rutasConGuarda(r.children, camino)) mapa.set(k, v);
      }
      return mapa;
    }

    function reglaDeRuta(r: Route): ReglaAcceso {
      const d = r.data ?? {};
      return {
        roles: d['roles'] ?? [],
        propietarios: d['propietarios'] === true,
        soloPropietarios: d['soloPropietarios'] === true,
        soloHabitantes: d['soloHabitantes'] === true,
        excluir: d['excluir'] ?? [],
      };
    }

    const ROLES: Rol[] = ['ADMIN', 'GUARD', 'RESIDENT', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'];
    /** Un rol a la vez, o residente con cada combinación de propietario y habitante. */
    const PERFILES: PerfilAcceso[] = [
      ...ROLES.filter((r) => r !== 'RESIDENT').map((r) => ({
        roles: new Set<Rol>([r]),
        propietario: false,
        habita: false,
      })),
      ...[true, false].flatMap((propietario) =>
        [true, false].map((habita) => ({
          roles: new Set<Rol>(['RESIDENT']),
          propietario,
          habita,
        })),
      ),
      { roles: new Set<Rol>(['ADMIN', 'CONSEJO']), propietario: false, habita: false },
    ];
    /**
     * Diferencias a propósito: las asambleas también las abre el apoderado que no es
     * propietario (el menú no sabe si tiene un poder; el API filtra), y «Arrendar o vender»
     * le explica al arrendatario o familiar que entra por URL que solo el propietario anuncia.
     */
    const EXCEPCIONES = new Set(['asambleas', 'mis-anuncios']);
    const conGuarda = rutasConGuarda(rutasPortal);

    it.each(
      MENU_CONJUNTO.filter((e) => e.roles.length > 0 || e.soloPropietarios).map(
        (e) => [e.ruta, e] as const,
      ),
    )('%s abre por URL para los mismos perfiles que la ven en el menú', (ruta, entrada) => {
      const camino = ruta.slice(1);
      const r = conGuarda.get(camino);
      expect(r, `la ruta ${ruta} necesita rolGuard`).toBeDefined();
      if (EXCEPCIONES.has(camino)) return;
      const regla = reglaDeRuta(r!);
      for (const perfil of PERFILES) {
        expect(
          cumpleRegla(regla, perfil),
          `${ruta} · ${[...perfil.roles]} ${JSON.stringify(perfil)}`,
        ).toBe(cumpleRegla(entrada, perfil));
      }
    });
  });
});
