import type { TextoPaso } from './lista-pasos';

/** Primeros pasos de la plataforma: lo que tuCasa registra antes de dar de alta conjuntos. */
export const TEXTOS_PLATAFORMA: Record<string, TextoPaso> = {
  POLITICA_PUBLICADA: {
    titulo: 'Publicar la política de tratamiento de datos',
    descripcion: 'Sin una política vigente nadie puede usar la plataforma.',
    accion: 'Publicar política',
    ruta: ['/plataforma/politicas-datos'],
  },
  POLITICA_ACEPTADA: {
    titulo: 'Aceptar la política vigente',
    descripcion: 'Tú también debes aceptarla antes de administrar la plataforma.',
    accion: 'Revisar y aceptar',
    ruta: ['/habeas-data'],
  },
  TARIFA_BASE: {
    titulo: 'Registrar la tarifa base',
    descripcion: 'Cada conjunto nuevo se suscribe con la tarifa vigente en su fecha de inicio.',
    accion: 'Ir a la tarifa',
    ruta: ['/plataforma/tarifas'],
  },
  DATOS_FACTURACION: {
    titulo: 'Registrar los datos de facturación de tuCasa',
    descripcion:
      'Aparecen en las facturas de suscripción; sin ellos no se puede crear un conjunto.',
    accion: 'Ir a los datos',
    ruta: ['/plataforma/tarifas'],
  },
  TASA_REFERENCIA: {
    titulo: 'Registrar la tasa de referencia del mes',
    descripcion:
      'Se usa para validar la tasa de mora y liquidar intereses. La plataforma intenta leerla de la ' +
      'Superintendencia Financiera cada día.',
    accion: 'Ir a las tasas',
    ruta: ['/plataforma/tasas-referencia'],
  },
  PRIMER_CONJUNTO: {
    titulo: 'Dar de alta el primer conjunto',
    descripcion: 'Con sus datos y la suscripción con la que empieza.',
    accion: 'Ir a conjuntos',
    ruta: ['/plataforma/conjuntos'],
  },
  ADMINISTRADORES: {
    titulo: 'Invitar al administrador de cada conjunto',
    descripcion: 'El administrador completa la configuración inicial de su conjunto.',
    accion: 'Ir a conjuntos',
    ruta: ['/plataforma/conjuntos'],
  },
};

const COMUNES_CONJUNTO: Record<string, TextoPaso> = {
  UNIDADES: {
    titulo: 'Registrar las unidades',
    descripcion: 'Apartamentos, casas, locales y demás unidades privadas del conjunto.',
  },
  COEFICIENTES: {
    titulo: 'Completar los coeficientes al 100 %',
    descripcion: 'Los coeficientes de las unidades activas deben sumar exactamente 100 %.',
  },
  PROPIETARIOS: {
    titulo: 'Registrar el propietario de cada unidad',
    descripcion: 'Los consejeros salen de los propietarios, y la cartera se cobra a cada unidad.',
  },
  ADMINISTRADOR: {
    titulo: 'Invitar al administrador',
    descripcion: 'Quien carga la configuración y la envía al consejo.',
  },
  CONSEJO: {
    titulo: 'Registrar el consejo de administración',
    descripcion:
      'La administración lo registra con el acta de la asamblea y tuCasa lo valida. Debe haber al ' +
      'menos un consejero distinto del administrador para aprobar el paso a operación.',
  },
  REVISOR_FISCAL: {
    titulo: 'Registrar el revisor fiscal',
    descripcion: 'tuCasa lo registra con el acta de la asamblea, si el conjunto lo tiene.',
  },
  RECAUDO: {
    titulo: 'Configurar el recaudo en línea',
    descripcion: 'Wompi o llave Bre-B para que los residentes paguen desde la app.',
  },
  OPERACION: {
    titulo: 'Enviar al consejo para pasar a operación',
    descripcion:
      'El consejo revisa la configuración completa; con la aprobación de todos queda en operación.',
  },
};

/** Primeros pasos del conjunto vistos por su administrador en la configuración. */
export const TEXTOS_CONJUNTO_ADMIN: Record<string, TextoPaso> = {
  ...COMUNES_CONJUNTO,
  UNIDADES: { ...COMUNES_CONJUNTO['UNIDADES'], accion: 'Ir a unidades' },
  COEFICIENTES: { ...COMUNES_CONJUNTO['COEFICIENTES'], accion: 'Ir a coeficientes' },
  PROPIETARIOS: {
    ...COMUNES_CONJUNTO['PROPIETARIOS'],
    accion: 'Ir a unidades',
    ruta: ['/unidades'],
  },
  CONSEJO: {
    ...COMUNES_CONJUNTO['CONSEJO'],
    accion: 'Ir a miembros del consejo',
    ruta: ['/consejo-administracion'],
  },
  RECAUDO: { ...COMUNES_CONJUNTO['RECAUDO'], accion: 'Ir a recaudo' },
  OPERACION: {
    ...COMUNES_CONJUNTO['OPERACION'],
    descripcion:
      'Cuando los pasos obligatorios estén completos, usa «Enviar al consejo para pasar a ' +
      'operación». Con la aprobación de todos los consejeros el conjunto queda en operación.',
  },
};

/** Primeros pasos de un conjunto vistos por tuCasa desde la plataforma. */
export const TEXTOS_CONJUNTO_PLATAFORMA: Record<string, TextoPaso> = {
  ...COMUNES_CONJUNTO,
  ADMINISTRADOR: {
    ...COMUNES_CONJUNTO['ADMINISTRADOR'],
    accion: 'Ir a conjuntos',
    ruta: ['/plataforma/conjuntos'],
  },
  CONSEJO: {
    ...COMUNES_CONJUNTO['CONSEJO'],
    descripcion:
      'La administración lo registra con el acta y tú lo validas en «Cambios de consejo». También puedes ' +
      'registrarlo más abajo. Debe haber al menos un consejero distinto del administrador.',
  },
  REVISOR_FISCAL: {
    ...COMUNES_CONJUNTO['REVISOR_FISCAL'],
    descripcion: 'Regístralo más abajo, con el acta de la asamblea, si el conjunto lo tiene.',
  },
};
