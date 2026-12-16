import type { Rol } from '../core/api/tipos';

/** Grupos del menú, en el orden en que se muestran. */
export const GRUPOS_MENU = [
  'General',
  'Mi hogar',
  'Operación',
  'Comunidad',
  'Administración',
  'Finanzas',
  'Control y transparencia',
] as const;

export type GrupoMenu = (typeof GRUPOS_MENU)[number];

/**
 * Quién puede entrar a una pantalla del conjunto. La usan el menú y el `rolGuard` de las rutas,
 * para que lo que se ve en el menú y lo que se abre por URL coincidan.
 */
export interface ReglaAcceso {
  /** Roles del conjunto activo que entran; vacío = todos los miembros. */
  readonly roles: readonly Rol[];
  /** Además de los roles, entran los propietarios (no arrendatarios ni familiares). */
  readonly propietarios?: boolean;
  /** Solo entran los propietarios, sin importar los demás roles. */
  readonly soloPropietarios?: boolean;
  /** Roles que no entran aunque tengan otro de ``roles`` (p. ej. el ADMIN que es consejero). */
  readonly excluir?: readonly Rol[];
  /**
   * Por el rol RESIDENT, solo entran quienes viven en alguna unidad: el propietario no residente
   * no hace visitas, domicilios ni trasteos, ni recibe correspondencia.
   */
  readonly soloHabitantes?: boolean;
  /**
   * Por el rol RESIDENT, solo entran quienes ven las finanzas de alguna unidad: el familiar a
   * quien el titular no se las habilitó no tiene estado de cuenta.
   */
  readonly soloConFinanzas?: boolean;
  /** Además de los roles, entran quienes tienen un poder vigente para una asamblea. */
  readonly apoderados?: boolean;
}

/** Lo que la regla necesita saber de quien entra, en el conjunto activo. */
export interface PerfilAcceso {
  readonly roles: ReadonlySet<Rol>;
  /** Propietario de alguna unidad (``SesionService.esPropietario``). */
  readonly propietario: boolean;
  /** Vive en alguna unidad (``SesionService.habitaUnidad``). */
  readonly habita: boolean;
  /** Ve las finanzas de alguna unidad (``SesionService.veFinanzas``, del API). */
  readonly veFinanzas: boolean;
  /** Tiene un poder vigente para una asamblea (``SesionService.tienePoderAsamblea``, del API). */
  readonly apoderado: boolean;
}

export interface EntradaMenu extends ReglaAcceso {
  readonly ruta: string;
  /** Sección del menú del conjunto; el menú de plataforma no se agrupa. */
  readonly grupo?: GrupoMenu;
  readonly texto: string;
  readonly icono: string;
  /** Complemento que tuCasa enciende por conjunto: oculta mientras esté apagado. */
  readonly complemento?: Complemento;
}

export type Complemento = 'vigilancia' | 'tiendas' | 'emprendimientos';

/** Menú del conjunto activo. Cada fase agrega aquí sus pantallas. */
export const MENU_CONJUNTO: readonly EntradaMenu[] = [
  { ruta: '/inicio', grupo: 'General', texto: 'Inicio', icono: 'home', roles: [] },
  {
    ruta: '/porteria',
    grupo: 'Operación',
    texto: 'Portería',
    icono: 'shield_person',
    roles: ['GUARD'],
  },
  {
    ruta: '/reservas-externas',
    grupo: 'Operación',
    texto: 'Reservas de externos',
    icono: 'event_seat',
    roles: ['ADMIN', 'GUARD'],
  },
  { ruta: '/comunicados', grupo: 'Comunidad', texto: 'Comunicados', icono: 'campaign', roles: [] },
  {
    ruta: '/zonas-comunes',
    grupo: 'Comunidad',
    texto: 'Zonas comunes',
    icono: 'event_available',
    roles: [],
  },
  {
    ruta: '/pqrs',
    grupo: 'Comunidad',
    texto: 'PQRS',
    icono: 'support_agent',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL', 'RESIDENT'],
  },
  {
    ruta: '/asambleas',
    grupo: 'Comunidad',
    texto: 'Asambleas',
    icono: 'groups',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
    apoderados: true,
  },
  {
    ruta: '/comercio/emprendimientos',
    grupo: 'Comunidad',
    texto: 'Emprendimientos',
    icono: 'handshake',
    roles: ['RESIDENT', 'ADMIN', 'CONSEJO'],
    complemento: 'emprendimientos',
  },
  {
    ruta: '/comercio/tiendas',
    grupo: 'Comunidad',
    texto: 'Tiendas cerca',
    icono: 'storefront',
    roles: ['RESIDENT'],
    complemento: 'tiendas',
  },
  {
    ruta: '/mis-anuncios',
    grupo: 'Mi hogar',
    texto: 'Arrendar o vender',
    icono: 'real_estate_agent',
    roles: [],
    soloPropietarios: true,
  },
  {
    ruta: '/convivencia',
    grupo: 'Comunidad',
    texto: 'Convivencia',
    icono: 'balance',
    roles: ['ADMIN', 'CONSEJO', 'RESIDENT'],
  },
  {
    ruta: '/parqueaderos/mapa',
    grupo: 'Operación',
    texto: 'Parqueaderos',
    icono: 'local_parking',
    roles: ['GUARD', 'ADMIN'],
  },
  {
    ruta: '/caja',
    grupo: 'Operación',
    texto: 'Caja',
    icono: 'point_of_sale',
    roles: ['GUARD', 'ADMIN'],
  },
  {
    ruta: '/visitas',
    grupo: 'Mi hogar',
    texto: 'Mis visitas',
    icono: 'qr_code_2',
    roles: ['RESIDENT'],
    soloHabitantes: true,
  },
  {
    ruta: '/parqueadero',
    grupo: 'Mi hogar',
    texto: 'Mi parqueadero',
    icono: 'garage',
    roles: ['RESIDENT'],
    soloHabitantes: true,
  },
  {
    ruta: '/domicilios',
    grupo: 'Mi hogar',
    texto: 'Mis domicilios',
    icono: 'delivery_dining',
    roles: ['RESIDENT'],
    soloHabitantes: true,
  },
  {
    ruta: '/mis-pagos',
    grupo: 'Mi hogar',
    texto: 'Mis pagos',
    icono: 'receipt_long',
    roles: ['RESIDENT'],
  },
  {
    ruta: '/cartera',
    grupo: 'Mi hogar',
    texto: 'Mi estado de cuenta',
    icono: 'account_balance_wallet',
    roles: ['RESIDENT'],
    soloConFinanzas: true,
  },
  {
    ruta: '/correspondencia',
    grupo: 'Operación',
    texto: 'Correspondencia',
    icono: 'inventory_2',
    roles: ['GUARD', 'ADMIN', 'RESIDENT'],
    soloHabitantes: true,
  },
  {
    ruta: '/trasteos',
    grupo: 'Operación',
    texto: 'Trasteos',
    icono: 'local_shipping',
    roles: ['GUARD', 'ADMIN', 'RESIDENT'],
    soloHabitantes: true,
  },
  {
    ruta: '/porteria/minuta',
    grupo: 'Operación',
    texto: 'Minuta y accesos',
    icono: 'menu_book',
    roles: ['GUARD', 'ADMIN'],
  },
  { ruta: '/unidades', grupo: 'Administración', texto: 'Unidades', icono: 'apartment', roles: [] },
  {
    ruta: '/documentos',
    grupo: 'Comunidad',
    texto: 'Documentos',
    icono: 'description',
    roles: ['ADMIN', 'CONSEJO', 'REVISOR_FISCAL', 'AUDITOR', 'RESIDENT'],
  },
  {
    ruta: '/vehiculos-mascotas',
    grupo: 'Operación',
    texto: 'Vehículos y mascotas',
    icono: 'directions_car',
    roles: ['ADMIN', 'GUARD'],
  },
  {
    ruta: '/admin/usuarios',
    grupo: 'Administración',
    texto: 'Usuarios',
    icono: 'group',
    roles: ['ADMIN'],
  },
  {
    ruta: '/admin/seguridad',
    grupo: 'Administración',
    texto: 'Personal de seguridad',
    icono: 'security',
    roles: ['ADMIN'],
  },
  {
    ruta: '/admin/parqueaderos',
    grupo: 'Administración',
    texto: 'Gestión de parqueaderos',
    icono: 'garage_home',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/mantenimientos',
    grupo: 'Administración',
    texto: 'Mantenimientos y contratos',
    icono: 'handyman',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/pagina-publica',
    grupo: 'Administración',
    texto: 'Página pública',
    icono: 'storefront',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/admin/cartera',
    grupo: 'Finanzas',
    texto: 'Cartera',
    icono: 'request_quote',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/egresos',
    grupo: 'Finanzas',
    texto: 'Egresos',
    icono: 'payments',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/licitaciones',
    grupo: 'Finanzas',
    texto: 'Licitaciones',
    icono: 'gavel',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/radicacion',
    grupo: 'Finanzas',
    texto: 'Facturas de proveedores',
    icono: 'receipt_long',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/presupuesto',
    grupo: 'Finanzas',
    texto: 'Presupuesto',
    icono: 'account_balance_wallet',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
  },
  {
    ruta: '/control',
    grupo: 'Control y transparencia',
    texto: 'Control y auditoría',
    icono: 'fact_check',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
  },
  {
    ruta: '/control/senales',
    grupo: 'Control y transparencia',
    texto: 'Señales de riesgo',
    icono: 'troubleshoot',
    roles: ['CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    excluir: ['ADMIN'],
    complemento: 'vigilancia',
  },
  {
    ruta: '/transparencia',
    grupo: 'Control y transparencia',
    texto: 'Informes de transparencia',
    icono: 'query_stats',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
  },
  {
    ruta: '/contabilidad',
    grupo: 'Finanzas',
    texto: 'Contabilidad',
    icono: 'account_balance',
    roles: ['ADMIN', 'REVISOR_FISCAL', 'AUDITOR'],
  },
  {
    ruta: '/admin/configuracion',
    grupo: 'Administración',
    texto: 'Configuración',
    icono: 'tune',
    roles: ['ADMIN'],
  },
  {
    ruta: '/configuracion',
    grupo: 'Control y transparencia',
    texto: 'Configuración',
    icono: 'tune',
    roles: ['AUDITOR'],
    // La administración la gestiona y el consejo la vota en «Aprobaciones del consejo».
    excluir: ['ADMIN', 'CONSEJO'],
  },
  {
    ruta: '/consejo-administracion',
    grupo: 'Administración',
    texto: 'Miembros del consejo',
    icono: 'groups',
    roles: ['ADMIN', 'CONSEJO'],
  },
  {
    ruta: '/consejo',
    grupo: 'Control y transparencia',
    texto: 'Aprobaciones del consejo',
    icono: 'gavel',
    roles: ['CONSEJO'],
  },
  {
    ruta: '/solicitudes-titular',
    grupo: 'Administración',
    texto: 'Datos personales',
    icono: 'privacy_tip',
    roles: ['ADMIN'],
  },
  {
    ruta: '/suscripcion',
    grupo: 'Administración',
    texto: 'Suscripción',
    icono: 'receipt',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
];

export const MENU_PLATAFORMA: readonly EntradaMenu[] = [
  { ruta: '/plataforma/primeros-pasos', texto: 'Primeros pasos', icono: 'checklist', roles: [] },
  { ruta: '/plataforma/conjuntos', texto: 'Conjuntos', icono: 'domain', roles: [] },
  { ruta: '/plataforma/cambios-consejo', texto: 'Cambios de consejo', icono: 'groups', roles: [] },
  { ruta: '/plataforma/suscripciones', texto: 'Suscripciones', icono: 'monitoring', roles: [] },
  { ruta: '/plataforma/tarifas', texto: 'Tarifa y facturación', icono: 'request_quote', roles: [] },
  { ruta: '/plataforma/pagina-venta', texto: 'Página de venta', icono: 'campaign', roles: [] },
  { ruta: '/plataforma/politicas-datos', texto: 'Política de datos', icono: 'policy', roles: [] },
  {
    ruta: '/plataforma/solicitudes-titular',
    texto: 'Solicitudes de datos',
    icono: 'privacy_tip',
    roles: [],
  },
  { ruta: '/plataforma/ia', texto: 'Vigilancia con IA', icono: 'smart_toy', roles: [] },
  { ruta: '/plataforma/comercio', texto: 'Comercio vecinal', icono: 'storefront', roles: [] },
  {
    ruta: '/plataforma/domicilios',
    texto: 'Apps de domicilios',
    icono: 'delivery_dining',
    roles: [],
  },
  {
    ruta: '/plataforma/tasas-referencia',
    texto: 'Tasas de referencia',
    icono: 'percent',
    roles: [],
  },
  {
    ruta: '/plataforma/retencion',
    texto: 'Retención de datos',
    icono: 'auto_delete',
    roles: [],
  },
];

/**
 * Si alguno de los roles de la entrada le da acceso. El rol RESIDENT cuenta solo si la persona
 * vive en alguna unidad (con ``soloHabitantes``) y ve sus finanzas (con ``soloConFinanzas``).
 */
export function tieneRolDeEntrada(
  entrada: ReglaAcceso,
  perfil: Pick<PerfilAcceso, 'roles' | 'habita' | 'veFinanzas'>,
): boolean {
  const { roles, habita, veFinanzas } = perfil;
  return entrada.roles.some(
    (r) =>
      roles.has(r) &&
      (r !== 'RESIDENT' ||
        ((!entrada.soloHabitantes || habita) && (!entrada.soloConFinanzas || veFinanzas))),
  );
}

/** Si la regla deja entrar a la persona (sin mirar complementos). */
export function cumpleRegla(regla: ReglaAcceso, perfil: PerfilAcceso): boolean {
  const { roles, propietario, apoderado } = perfil;
  return (
    !regla.excluir?.some((r) => roles.has(r)) &&
    (!regla.soloPropietarios || propietario) &&
    (regla.roles.length === 0 ||
      tieneRolDeEntrada(regla, perfil) ||
      (!!regla.propietarios && propietario) ||
      (!!regla.apoderados && apoderado))
  );
}

/** Entradas del menú que la persona ve, con los complementos encendidos en el conjunto. */
export function entradasVisibles(
  menu: readonly EntradaMenu[],
  perfil: PerfilAcceso,
  complementos: Readonly<Record<Complemento, boolean>>,
): EntradaMenu[] {
  return menu.filter(
    (e) => (e.complemento === undefined || complementos[e.complemento]) && cumpleRegla(e, perfil),
  );
}

export interface SeccionMenu {
  readonly grupo: GrupoMenu;
  readonly entradas: readonly EntradaMenu[];
}

/** Agrupa las entradas visibles en el orden de ``GRUPOS_MENU``, sin secciones vacías. */
export function agruparMenu(entradas: readonly EntradaMenu[]): SeccionMenu[] {
  return GRUPOS_MENU.map((grupo) => ({
    grupo,
    entradas: entradas.filter((e) => (e.grupo ?? 'General') === grupo),
  })).filter((s) => s.entradas.length > 0);
}

/**
 * Una entrada se marca activa solo con su ruta exacta cuando otra entrada del menú cuelga de
 * ella (``/control`` y ``/control/senales``); así no quedan dos entradas activas a la vez.
 */
export function requiereRutaExacta(ruta: string, entradas: readonly EntradaMenu[]): boolean {
  return entradas.some((e) => e.ruta.startsWith(`${ruta}/`));
}

const CLAVE_GRUPO: Record<GrupoMenu, string> = {
  General: 'general',
  'Mi hogar': 'hogar',
  Operación: 'operacion',
  Comunidad: 'comunidad',
  Administración: 'administracion',
  Finanzas: 'finanzas',
  'Control y transparencia': 'control',
};

/** Clase CSS con el tono del grupo (`tc-grupo-<clave>`, definida en `styles.scss`). */
export function claseGrupo(grupo: GrupoMenu | undefined): string {
  return `tc-grupo-${grupo ? CLAVE_GRUPO[grupo] : 'plataforma'}`;
}

/** Entrada del menú a la que pertenece una URL: la de ruta más larga que la contiene. */
export function entradaDeRuta(url: string, entradas: readonly EntradaMenu[]): EntradaMenu | null {
  const ruta = url.split(/[?#]/)[0];
  let mejor: EntradaMenu | null = null;
  for (const e of entradas) {
    const contiene = ruta === e.ruta || ruta.startsWith(`${e.ruta}/`);
    if (contiene && (!mejor || e.ruta.length > mejor.ruta.length)) mejor = e;
  }
  return mejor;
}
