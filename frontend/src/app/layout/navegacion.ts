import type { Rol } from '../core/api/tipos';

export interface EntradaMenu {
  readonly ruta: string;
  readonly texto: string;
  readonly icono: string;
  /** Roles del conjunto activo que ven la entrada; vacío = todos los miembros. */
  readonly roles: readonly Rol[];
}

/** Menú del conjunto activo. Cada fase agrega aquí sus pantallas. */
export const MENU_CONJUNTO: readonly EntradaMenu[] = [
  { ruta: '/inicio', texto: 'Inicio', icono: 'home', roles: [] },
  { ruta: '/unidades', texto: 'Unidades', icono: 'apartment', roles: [] },
  { ruta: '/admin/usuarios', texto: 'Usuarios', icono: 'group', roles: ['ADMIN'] },
];

export const MENU_PLATAFORMA: readonly EntradaMenu[] = [
  { ruta: '/plataforma/conjuntos', texto: 'Conjuntos', icono: 'domain', roles: [] },
  { ruta: '/plataforma/politicas-datos', texto: 'Política de datos', icono: 'policy', roles: [] },
];
