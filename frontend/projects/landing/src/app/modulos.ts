/**
 * Módulos del portal que se presentan en la página de venta. Describen funciones que existen en
 * el producto; no llevan precios, cifras de clientes ni testimonios.
 */
export interface ModuloPortal {
  readonly icono: string;
  readonly titulo: string;
  readonly descripcion: string;
  /** Grupo visual del sistema (define el tono suave de la pastilla del ícono). */
  readonly grupo: 'operacion' | 'finanzas' | 'comunidad' | 'control' | 'hogar';
}

export const MODULOS: readonly ModuloPortal[] = [
  {
    icono: 'shield_person',
    titulo: 'Portería y visitantes',
    descripcion:
      'Autorización del residente en segundos, minuta, correspondencia, trasteos y llamadas desde la tablet de portería.',
    grupo: 'operacion',
  },
  {
    icono: 'local_parking',
    titulo: 'Parqueaderos',
    descripcion:
      'Ocupación en tiempo real, préstamo de celdas, sorteos verificables y cobro de visitantes con caja.',
    grupo: 'operacion',
  },
  {
    icono: 'account_balance_wallet',
    titulo: 'Cartera y recaudo',
    descripcion:
      'Cuentas de cobro por coeficiente, intereses de mora con tope legal, pagos en línea, Bre-B y conciliación.',
    grupo: 'finanzas',
  },
  {
    icono: 'receipt_long',
    titulo: 'Egresos y facturación electrónica',
    descripcion:
      'Radicación de facturas de proveedores, aprobación del consejo, presupuesto y facturación electrónica.',
    grupo: 'finanzas',
  },
  {
    icono: 'how_to_vote',
    titulo: 'Asambleas',
    descripcion:
      'Convocatoria, poderes, quórum en vivo y votaciones por coeficiente con constancia para el acta.',
    grupo: 'comunidad',
  },
  {
    icono: 'visibility',
    titulo: 'Transparencia y control',
    descripcion:
      'Informes para los propietarios, auditores propietarios por turnos y cambios de configuración aprobados por el consejo.',
    grupo: 'control',
  },
  {
    icono: 'forum',
    titulo: 'Comunidad',
    descripcion:
      'Comunicados, PQRS, reservas de zonas comunes, convivencia con debido proceso y comercio vecinal.',
    grupo: 'comunidad',
  },
  {
    icono: 'verified_user',
    titulo: 'Datos protegidos',
    descripcion:
      'Política de tratamiento de datos, consentimiento de cada usuario, verificación en dos pasos y retención controlada.',
    grupo: 'hogar',
  },
];
