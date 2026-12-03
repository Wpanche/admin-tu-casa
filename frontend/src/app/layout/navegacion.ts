import type { Rol } from '../core/api/tipos';

export interface EntradaMenu {
  readonly ruta: string;
  readonly texto: string;
  readonly icono: string;
  /** Roles del conjunto activo que ven la entrada; vacío = todos los miembros. */
  readonly roles: readonly Rol[];
  /** Además de los roles, la ven los propietarios (no arrendatarios ni familiares). */
  readonly propietarios?: boolean;
  /** Roles que no la ven aunque tengan otro de ``roles`` (p. ej. el ADMIN que es consejero). */
  readonly excluir?: readonly Rol[];
}

/** Menú del conjunto activo. Cada fase agrega aquí sus pantallas. */
export const MENU_CONJUNTO: readonly EntradaMenu[] = [
  { ruta: '/inicio', texto: 'Inicio', icono: 'home', roles: [] },
  { ruta: '/porteria', texto: 'Portería', icono: 'shield_person', roles: ['GUARD'] },
  { ruta: '/comunicados', texto: 'Comunicados', icono: 'campaign', roles: [] },
  { ruta: '/zonas-comunes', texto: 'Zonas comunes', icono: 'event_available', roles: [] },
  {
    ruta: '/pqrs',
    texto: 'PQRS',
    icono: 'support_agent',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL', 'RESIDENT'],
  },
  {
    ruta: '/convivencia',
    texto: 'Convivencia',
    icono: 'balance',
    roles: ['ADMIN', 'CONSEJO', 'RESIDENT'],
  },
  {
    ruta: '/parqueaderos/mapa',
    texto: 'Parqueaderos',
    icono: 'local_parking',
    roles: ['GUARD', 'ADMIN'],
  },
  { ruta: '/caja', texto: 'Caja', icono: 'point_of_sale', roles: ['GUARD', 'ADMIN'] },
  { ruta: '/visitas', texto: 'Mis visitas', icono: 'qr_code_2', roles: ['RESIDENT'] },
  { ruta: '/parqueadero', texto: 'Mi parqueadero', icono: 'garage', roles: ['RESIDENT'] },
  {
    ruta: '/cartera',
    texto: 'Mi estado de cuenta',
    icono: 'account_balance_wallet',
    roles: ['RESIDENT'],
  },
  {
    ruta: '/correspondencia',
    texto: 'Correspondencia',
    icono: 'inventory_2',
    roles: ['GUARD', 'ADMIN', 'RESIDENT'],
  },
  {
    ruta: '/trasteos',
    texto: 'Trasteos',
    icono: 'local_shipping',
    roles: ['GUARD', 'ADMIN', 'RESIDENT'],
  },
  {
    ruta: '/porteria/minuta',
    texto: 'Minuta y accesos',
    icono: 'menu_book',
    roles: ['GUARD', 'ADMIN'],
  },
  { ruta: '/unidades', texto: 'Unidades', icono: 'apartment', roles: [] },
  {
    ruta: '/documentos',
    texto: 'Documentos',
    icono: 'description',
    roles: ['ADMIN', 'CONSEJO', 'REVISOR_FISCAL', 'AUDITOR', 'RESIDENT'],
  },
  {
    ruta: '/vehiculos-mascotas',
    texto: 'Vehículos y mascotas',
    icono: 'directions_car',
    roles: ['ADMIN', 'GUARD'],
  },
  { ruta: '/admin/usuarios', texto: 'Usuarios', icono: 'group', roles: ['ADMIN'] },
  {
    ruta: '/admin/parqueaderos',
    texto: 'Gestión de parqueaderos',
    icono: 'garage_home',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/mantenimientos',
    texto: 'Mantenimientos y contratos',
    icono: 'handyman',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/admin/cartera',
    texto: 'Cartera',
    icono: 'request_quote',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/egresos',
    texto: 'Egresos',
    icono: 'payments',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
  {
    ruta: '/control',
    texto: 'Control y auditoría',
    icono: 'fact_check',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
  },
  {
    ruta: '/control/senales',
    texto: 'Señales de riesgo',
    icono: 'troubleshoot',
    roles: ['CONSEJO', 'AUDITOR'],
    excluir: ['ADMIN'],
  },
  {
    ruta: '/transparencia',
    texto: 'Informes de transparencia',
    icono: 'query_stats',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
    propietarios: true,
  },
  {
    ruta: '/contabilidad',
    texto: 'Contabilidad',
    icono: 'account_balance',
    roles: ['ADMIN', 'REVISOR_FISCAL'],
  },
  { ruta: '/admin/configuracion', texto: 'Configuración', icono: 'tune', roles: ['ADMIN'] },
  { ruta: '/consejo', texto: 'Consejo', icono: 'gavel', roles: ['CONSEJO'] },
  {
    ruta: '/suscripcion',
    texto: 'Suscripción',
    icono: 'receipt',
    roles: ['ADMIN', 'CONSEJO', 'AUDITOR', 'REVISOR_FISCAL'],
  },
];

export const MENU_PLATAFORMA: readonly EntradaMenu[] = [
  { ruta: '/plataforma/conjuntos', texto: 'Conjuntos', icono: 'domain', roles: [] },
  { ruta: '/plataforma/suscripciones', texto: 'Suscripciones', icono: 'monitoring', roles: [] },
  { ruta: '/plataforma/tarifas', texto: 'Tarifa y facturación', icono: 'request_quote', roles: [] },
  { ruta: '/plataforma/politicas-datos', texto: 'Política de datos', icono: 'policy', roles: [] },
  { ruta: '/plataforma/ia', texto: 'Revisión con IA', icono: 'smart_toy', roles: [] },
  {
    ruta: '/plataforma/tasas-referencia',
    texto: 'Tasas de referencia',
    icono: 'percent',
    roles: [],
  },
];
