import type { SeccionConfiguracion } from '../../core/api/tipos';

/** Clave de cada sección de la configuración; va en la URL (`?seccion=`). */
export type ClaveSeccion =
  | 'solicitudes'
  | 'general'
  | 'coeficientes'
  | 'administradores'
  | 'reglamento'
  | 'porteria'
  | 'parqueaderos'
  | 'zonas'
  | 'convivencia'
  | 'comercio'
  | 'domicilios'
  | 'recaudo'
  | 'cartera'
  | 'egresos'
  | 'contabilidad'
  | 'auditoria'
  | 'retencion'
  | 'historial';

export interface SeccionMenu {
  readonly clave: ClaveSeccion;
  readonly etiqueta: string;
  readonly icono: string;
  /** Qué se define en la sección, en una frase. */
  readonly descripcion: string;
  /** Solo para el consejo (`true`) o solo para la administración (`false`). */
  readonly soloConsejo?: boolean;
}

export interface GrupoMenu {
  readonly titulo: string;
  readonly secciones: readonly SeccionMenu[];
}

/**
 * Secciones agrupadas por tema, en el orden en que se suele configurar un conjunto. Son textos
 * de la interfaz; los valores de cada sección vienen del servidor.
 */
export const GRUPOS_CONFIGURACION: readonly GrupoMenu[] = [
  {
    titulo: 'Consejo',
    secciones: [
      {
        clave: 'solicitudes',
        etiqueta: 'Solicitudes',
        icono: 'how_to_vote',
        descripcion: 'Cambios que la administración envió y esperan el voto del consejo.',
        soloConsejo: true,
      },
    ],
  },
  {
    titulo: 'El conjunto',
    secciones: [
      {
        clave: 'general',
        etiqueta: 'Datos generales',
        icono: 'apartment',
        descripcion: 'Nombre, NIT, dirección y datos de contacto de la administración.',
      },
      {
        clave: 'coeficientes',
        etiqueta: 'Unidades y coeficientes',
        icono: 'grid_view',
        descripcion: 'Unidades privadas y su coeficiente de copropiedad; deben sumar 100 %.',
      },
      {
        clave: 'administradores',
        etiqueta: 'Administradores',
        icono: 'badge',
        descripcion: 'Quién administra el conjunto.',
      },
      {
        clave: 'reglamento',
        etiqueta: 'Reglamento',
        icono: 'gavel',
        descripcion: 'Lo que fija el reglamento de propiedad horizontal para las asambleas.',
      },
    ],
  },
  {
    titulo: 'Operación',
    secciones: [
      {
        clave: 'porteria',
        etiqueta: 'Portería',
        icono: 'door_front',
        descripcion:
          'Aprobación de visitas, horario de trasteos y cuánto se guardan los registros.',
      },
      {
        clave: 'parqueaderos',
        etiqueta: 'Parqueaderos',
        icono: 'local_parking',
        descripcion: 'Modalidad, reglas, cobro a visitantes, tarifas y celdas.',
      },
      {
        clave: 'zonas',
        etiqueta: 'Zonas comunes',
        icono: 'event_available',
        descripcion: 'Zonas que se reservan, horarios, tarifas y devoluciones.',
      },
      {
        clave: 'convivencia',
        etiqueta: 'Convivencia',
        icono: 'balance',
        descripcion: 'Plazos del debido proceso y conductas sancionables.',
      },
      {
        clave: 'comercio',
        etiqueta: 'Comercio vecinal',
        icono: 'storefront',
        descripcion: 'Emprendimientos de los vecinos y publicidad de tiendas cercanas.',
      },
      {
        clave: 'domicilios',
        etiqueta: 'Domicilios',
        icono: 'delivery_dining',
        descripcion: 'Apps de domicilios aceptadas y margen de espera de cada pedido.',
      },
    ],
  },
  {
    titulo: 'Dinero',
    secciones: [
      {
        clave: 'recaudo',
        etiqueta: 'Recaudo',
        icono: 'payments',
        descripcion: 'Cómo pagan los residentes: Wompi o llave Bre-B.',
      },
      {
        clave: 'cartera',
        etiqueta: 'Cartera',
        icono: 'account_balance_wallet',
        descripcion: 'Conceptos de cobro, intereses de mora y fondo de imprevistos.',
      },
      {
        clave: 'egresos',
        etiqueta: 'Egresos',
        icono: 'receipt_long',
        descripcion: 'Aprobación del consejo y presupuesto por categoría de gasto.',
      },
      {
        clave: 'contabilidad',
        etiqueta: 'Contabilidad',
        icono: 'calculate',
        descripcion: 'Software del contador, cuentas del PUC y facturación electrónica.',
      },
      {
        clave: 'auditoria',
        etiqueta: 'Auditoría y control',
        icono: 'fact_check',
        descripcion: 'Propietarios auditores, hallazgos y umbrales de las alertas.',
      },
    ],
  },
  {
    titulo: 'Datos y registro',
    secciones: [
      {
        clave: 'retencion',
        etiqueta: 'Retención de datos',
        icono: 'shield',
        descripcion: 'Cuánto tiempo se guardan los datos personales.',
      },
      {
        clave: 'historial',
        etiqueta: 'Historial',
        icono: 'history',
        descripcion: 'Todos los cambios de la configuración, quién los hizo y cuándo.',
        soloConsejo: false,
      },
    ],
  },
];

/** Quién entra a la configuración: la administración, el consejo o el auditor. */
export type VistaConfiguracion = 'administracion' | 'consejo' | 'auditoria';

/**
 * Grupos visibles para quien entra: el consejo ve las solicitudes; la administración, el
 * historial; el auditor, las dos (en solo lectura).
 */
export function gruposPara(vista: VistaConfiguracion): GrupoMenu[] {
  const visible = (s: SeccionMenu): boolean =>
    s.soloConsejo === undefined || vista === 'auditoria' || s.soloConsejo === (vista === 'consejo');
  return GRUPOS_CONFIGURACION.map((g) => ({
    ...g,
    secciones: g.secciones.filter(visible),
  })).filter((g) => g.secciones.length > 0);
}

/** Sección del menú que corresponde a cada sección del servidor. */
export const CLAVE_DE_SECCION: Record<SeccionConfiguracion, ClaveSeccion> = {
  GENERAL: 'general',
  COEFICIENTES: 'coeficientes',
  ADMINISTRADORES: 'administradores',
  REGLAMENTO: 'reglamento',
  PORTERIA: 'porteria',
  PARQUEADEROS: 'parqueaderos',
  ZONAS_COMUNES: 'zonas',
  CONVIVENCIA: 'convivencia',
  COMERCIO: 'comercio',
  DOMICILIOS: 'domicilios',
  RECAUDO: 'recaudo',
  CARTERA: 'cartera',
  EGRESOS: 'egresos',
  CONTABILIDAD: 'contabilidad',
  AUDITORIA: 'auditoria',
  RETENCION: 'retencion',
};
