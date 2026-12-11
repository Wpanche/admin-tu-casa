import type {
  CategoriaComunicado,
  EstadoFacturaSuscripcion,
  EstadoSuscripcion,
  MetodoPagoSuscripcion,
  Periodicidad,
  TipoCondicion,
  EstadoPqrs,
  EstadoDevolucion,
  EstadoReserva,
  EstadoSancion,
  OrganoDecisor,
  OrigenSancion,
  TipoActuacion,
  TipoPoliza,
  TipoPqrs,
  CategoriaDocumento,
  CategoriaMinuta,
  EstadoCorrespondencia,
  EstadoLlamada,
  EstadoTrasteo,
  EstadoVisita,
  MetodoValidacion,
  TipoAcceso,
  TipoCorrespondencia,
  TipoTrasteo,
  EstadoSolicitud,
  Rol,
  SeccionConfiguracion,
  Solicitud,
  TipoResidente,
  TipoUnidad,
  TipoVehiculo,
  EstadoCopiaDatos,
  EstadoSolicitudTitular,
  TipoSolicitudTitular,
  MotivoFueraSorteo,
} from '../core/api/tipos';
import { coeficienteLegible } from './coeficientes';
import { porcentaje } from './formato';

export const NOMBRE_ROL: Record<Rol, string> = {
  ADMIN: 'Administración',
  CONSEJO: 'Consejo de administración',
  AUDITOR: 'Auditoría',
  REVISOR_FISCAL: 'Revisoría fiscal',
  GUARD: 'Portería',
  RESIDENT: 'Residente',
};

export const NOMBRE_TIPO_RESIDENTE: Record<TipoResidente, string> = {
  PROPIETARIO: 'Propietario',
  ARRENDATARIO: 'Arrendatario',
  FAMILIAR: 'Familiar',
};

export const NOMBRE_TIPO_UNIDAD: Record<TipoUnidad, string> = {
  APARTAMENTO: 'Apartamento',
  CASA: 'Casa',
  LOCAL: 'Local',
  PARQUEADERO: 'Parqueadero',
};

export const NOMBRE_CATEGORIA: Record<CategoriaDocumento, string> = {
  REGLAMENTO_PH: 'Reglamento de propiedad horizontal',
  MANUAL_CONVIVENCIA: 'Manual de convivencia',
  ACTA_ASAMBLEA: 'Acta de asamblea',
  ESTADOS_FINANCIEROS: 'Estados financieros',
};

export const NOMBRE_ESTADO_SOLICITUD: Record<EstadoSolicitud, string> = {
  PENDIENTE: 'Pendiente',
  APROBADA: 'Aprobada',
  RECHAZADA: 'Rechazada',
  CANCELADA: 'Cancelada',
  VENCIDA: 'Vencida',
};

export const NOMBRE_TIPO_SOLICITUD: Record<Solicitud['tipo'], string> = {
  DIRECTO: 'Aplicado en configuración inicial',
  APROBACION: 'Requiere aprobación del consejo',
  CONFIGURACION_INICIAL: 'Paso a operación',
};

export const NOMBRE_SECCION: Record<SeccionConfiguracion, string> = {
  GENERAL: 'Datos generales',
  COEFICIENTES: 'Unidades y coeficientes',
  ADMINISTRADORES: 'Administradores',
  PORTERIA: 'Portería',
  PARQUEADEROS: 'Parqueaderos',
  RECAUDO: 'Recaudo',
  CARTERA: 'Cartera',
  ZONAS_COMUNES: 'Zonas comunes',
  CONVIVENCIA: 'Convivencia',
  EGRESOS: 'Egresos',
  AUDITORIA: 'Auditoría y control',
  CONTABILIDAD: 'Contabilidad',
  COMERCIO: 'Comercio vecinal',
  DOMICILIOS: 'Domicilios',
  REGLAMENTO: 'Reglamento',
  RETENCION: 'Retención de datos',
};

export const NOMBRE_TIPO_VEHICULO: Record<TipoVehiculo, string> = {
  CARRO: 'Carro',
  MOTO: 'Moto',
  BICICLETA: 'Bicicleta',
};

/** Por qué un vehículo inscrito no entra al sorteo de parqueaderos. */
export const NOMBRE_MOTIVO_FUERA_SORTEO: Record<MotivoFueraSorteo, string> = {
  SUPERA_CUPO: 'Supera el cupo de su tipo',
  POR_REVISAR: 'Documentos por revisar',
  RECHAZADO: 'Vehículo rechazado',
  DOCUMENTOS_INCOMPLETOS: 'Documentos incompletos o vencidos',
  SALDO_VENCIDO: 'La unidad tiene saldo vencido',
};

export const NOMBRE_ESTADO_VISITA: Record<EstadoVisita, string> = {
  ESPERANDO_RESIDENTE: 'Esperando respuesta',
  PENDIENTE: 'Autorizada',
  USADO: 'Ingresó',
  RECHAZADO: 'Rechazada',
  EXPIRADO: 'Vencida',
  CANCELADO: 'Cancelada',
};

export const NOMBRE_METODO: Record<MetodoValidacion, string> = {
  QR: 'Código QR',
  CODIGO_CORTO: 'Código corto',
  DOCUMENTO: 'Documento',
  BUSQUEDA_UNIDAD: 'Búsqueda por unidad',
  APROBACION_RESIDENTE: 'Aprobación del residente',
  PROTOCOLO_CONJUNTO: 'Protocolo del conjunto',
  DOMICILIO_ESPERADO: 'Domicilio esperado',
};

export const NOMBRE_TIPO_ACCESO: Record<TipoAcceso, string> = {
  VISITANTE: 'Visitante',
  DOMICILIO: 'Domicilio',
  PROVEEDOR: 'Proveedor',
};

export const NOMBRE_TIPO_CORRESPONDENCIA: Record<TipoCorrespondencia, string> = {
  PAQUETE: 'Paquete',
  SOBRE: 'Sobre',
  DOMICILIO: 'Domicilio',
  RECIBO_PUBLICO: 'Recibo público',
};

export const ICONO_CORRESPONDENCIA: Record<TipoCorrespondencia, string> = {
  PAQUETE: 'package_2',
  SOBRE: 'mail',
  DOMICILIO: 'delivery_dining',
  RECIBO_PUBLICO: 'receipt_long',
};

export const NOMBRE_ESTADO_CORRESPONDENCIA: Record<EstadoCorrespondencia, string> = {
  EN_PORTERIA: 'En portería',
  ENTREGADO: 'Entregado',
};

export const NOMBRE_CATEGORIA_MINUTA: Record<CategoriaMinuta, string> = {
  NOVEDAD: 'Novedad',
  RONDA: 'Ronda',
  INCIDENTE: 'Incidente',
  ENTREGA_TURNO: 'Entrega de turno',
};

export const NOMBRE_TIPO_TRASTEO: Record<TipoTrasteo, string> = {
  ENTRADA: 'Entrada (llegada)',
  SALIDA: 'Salida (mudanza)',
};

export const NOMBRE_ESTADO_TRASTEO: Record<EstadoTrasteo, string> = {
  SOLICITADO: 'Por aprobar',
  APROBADO: 'Aprobado',
  RECHAZADO: 'Rechazado',
  EN_CURSO: 'En curso',
  TERMINADO: 'Terminado',
  CANCELADO: 'Cancelado',
};

export const NOMBRE_ESTADO_LLAMADA: Record<EstadoLlamada, string> = {
  TIMBRANDO: 'Timbrando',
  CONTESTADA: 'En curso',
  NO_CONTESTADA: 'No contestada',
  RECHAZADA: 'Rechazada',
  TERMINADA: 'Terminada',
};

export const NOMBRE_ESTADO_RESERVA: Record<EstadoReserva, string> = {
  PENDIENTE_PAGO: 'Por aprobar',
  APROBADA: 'Aprobada · por pagar',
  CONFIRMADA: 'Confirmada',
  RECHAZADA: 'Rechazada',
  CANCELADA: 'Cancelada',
};

export const NOMBRE_ESTADO_DEVOLUCION: Record<EstadoDevolucion, string> = {
  SIN_DEVOLUCION: 'Sin devolución',
  PENDIENTE: 'Devolución pendiente',
  PAGADA: 'Devolución pagada',
};

export const NOMBRE_CATEGORIA_COMUNICADO: Record<CategoriaComunicado, string> = {
  GENERAL: 'General',
  MANTENIMIENTO: 'Mantenimiento',
  SEGURIDAD: 'Seguridad',
  ASAMBLEA: 'Asamblea',
};

export const NOMBRE_TIPO_PQRS: Record<TipoPqrs, string> = {
  PETICION: 'Petición',
  QUEJA: 'Queja',
  RECLAMO: 'Reclamo',
  SUGERENCIA: 'Sugerencia',
};

export const NOMBRE_ESTADO_PQRS: Record<EstadoPqrs, string> = {
  ABIERTO: 'Abierta',
  EN_PROCESO: 'En proceso',
  RESUELTO: 'Resuelta',
  CERRADO: 'Cerrada',
};

/** Color de la pastilla de estado de una PQRS (clases de `styles.scss`). */
export const CLASE_ESTADO_PQRS: Record<EstadoPqrs, string> = {
  ABIERTO: 'tc-pastilla tc-espera',
  EN_PROCESO: 'tc-pastilla tc-info',
  RESUELTO: 'tc-pastilla tc-ok',
  CERRADO: 'tc-pastilla',
};

export const NOMBRE_ORGANO: Record<OrganoDecisor, string> = {
  CONSEJO: 'Consejo de administración',
  ASAMBLEA: 'Asamblea de copropietarios',
};

export const NOMBRE_ORIGEN_SANCION: Record<OrigenSancion, string> = {
  PQRS: 'Queja (PQRS)',
  MINUTA: 'Novedad de la minuta',
  ADMIN: 'Administración',
};

export const NOMBRE_ESTADO_SANCION: Record<EstadoSancion, string> = {
  ABIERTO: 'Abierto',
  CITADO_A_DESCARGOS: 'Citado a descargos',
  EN_DECISION: 'En decisión',
  SANCIONADO: 'Sancionado',
  ARCHIVADO: 'Archivado',
  EN_RECURSO: 'En recurso',
  EN_FIRME: 'En firme',
  PENDIENTE_INSTANCIA: 'Pendiente de instancia',
};

export const NOMBRE_ACTUACION: Record<TipoActuacion, string> = {
  APERTURA: 'Apertura',
  CITACION: 'Citación a descargos',
  DESCARGOS: 'Descargos',
  PRUEBA: 'Prueba',
  DECISION: 'Decisión',
  RECURSO: 'Recurso de reposición',
  DECISION_RECURSO: 'Decisión del recurso',
  ARCHIVO: 'Archivo',
  FIRMEZA: 'Firmeza',
  IMPEDIMENTO: 'Consejeros impedidos',
  SIN_INSTANCIA: 'Sin consejo que decida',
  REAPERTURA: 'Reapertura de la votación',
  REMISION_ASAMBLEA: 'Remisión a la asamblea',
};

export const NOMBRE_TIPO_POLIZA: Record<TipoPoliza, string> = {
  AREAS_COMUNES: 'Áreas comunes',
  RESPONSABILIDAD_CIVIL: 'Responsabilidad civil',
  MANEJO: 'Manejo',
  OTRA: 'Otra',
};

/** Parámetros de configuración que guardan un porcentaje (se guardan con todos sus decimales). */
const PARAMETROS_PORCENTAJE = new Set([
  'cartera.porcentaje_fondo_imprevistos',
  'contabilidad.porcentaje_iva',
]);

function esPorcentaje(parametro: string | undefined): boolean {
  return (
    parametro !== undefined &&
    (PARAMETROS_PORCENTAJE.has(parametro) || /^unidad\..+\.coeficiente$/.test(parametro))
  );
}

/** Porcentaje para mostrar: máximo dos decimales y símbolo, `'2.2500'` → `2,25 %`. */
function porcentajeLegible(valor: unknown): string {
  const numero = Number(valor);
  return Number.isFinite(numero) ? porcentaje(numero, 2) : String(valor);
}

/**
 * Texto legible para un valor de configuración (antes o después de un cambio). Con el
 * `parametro`, los porcentajes salen con máximo dos decimales y `%`.
 */
export function valorLegible(valor: unknown, parametro?: string): string {
  if (valor === null || valor === undefined || valor === '') return '—';
  if (typeof valor === 'boolean') return valor ? 'Sí' : 'No';
  if (Array.isArray(valor))
    return valor.length === 0 ? '—' : valor.map((v) => valorLegible(v)).join(', ');
  if (typeof valor === 'object') {
    const v = valor as Record<string, unknown>;
    if ('tipo' in v && 'coeficiente' in v) {
      return `${NOMBRE_TIPO_UNIDAD[v['tipo'] as TipoUnidad] ?? String(v['tipo'])}, coeficiente ${coeficienteLegible(String(v['coeficiente']))}`;
    }
    if ('tasaMensual' in v) {
      const desde =
        typeof v['vigenteDesde'] === 'string' ? ` desde el ${fechaLegible(v['vigenteDesde'])}` : '';
      return `${porcentajeLegible(v['tasaMensual'])} mensual${desde}`;
    }
    return JSON.stringify(valor);
  }
  if (parametro && /^unidad\..+\.coeficiente$/.test(parametro))
    return coeficienteLegible(String(valor));
  if (esPorcentaje(parametro)) return porcentajeLegible(valor);
  return String(valor);
}

/** `2026-01-15` → `15/01/2026`; otro texto queda igual. */
function fechaLegible(valor: string): string {
  const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(valor);
  return partes ? `${partes[3]}/${partes[2]}/${partes[1]}` : valor;
}

// -- Fase 8: suscripción a tuCasa ------------------------------------------------------------

export const NOMBRE_ESTADO_SUSCRIPCION: Record<EstadoSuscripcion, string> = {
  PRUEBA: 'En prueba',
  ACTIVA: 'Activa',
  EN_MORA: 'En mora',
  SUSPENDIDA: 'Suspendida',
  CANCELADA: 'Cancelada',
};

export const NOMBRE_PERIODICIDAD: Record<Periodicidad, string> = {
  MENSUAL: 'Mensual',
  ANUAL: 'Anual',
};

export const NOMBRE_TIPO_CONDICION: Record<TipoCondicion, string> = {
  PRECIO_POR_VIVIENDA: 'Precio por vivienda',
  PRECIO_FIJO_MENSUAL: 'Precio fijo mensual',
  DESCUENTO_PCT: 'Descuento (%)',
  MINIMO_MENSUAL: 'Valor mínimo mensual',
  DESCUENTO_ANUAL_PCT: 'Descuento por pago anual (%)',
  DIAS_PRUEBA: 'Días de prueba',
  DIAS_GRACIA: 'Días de gracia',
};

export const NOMBRE_ESTADO_FACTURA_SUSCRIPCION: Record<EstadoFacturaSuscripcion, string> = {
  PENDIENTE: 'Pendiente',
  PAGADA: 'Pagada',
  VENCIDA: 'Vencida',
  ANULADA: 'Anulada',
};

export const NOMBRE_METODO_PAGO_SUSCRIPCION: Record<MetodoPagoSuscripcion, string> = {
  TRANSFERENCIA: 'Transferencia',
  CONSIGNACION: 'Consignación',
};

// «Mis datos» (Ley 1581 de 2012).
export const NOMBRE_TIPO_SOLICITUD_TITULAR: Record<TipoSolicitudTitular, string> = {
  CONSULTA: 'Consulta',
  RECTIFICACION: 'Rectificación',
  SUPRESION: 'Supresión',
  REVOCACION: 'Revocación de la autorización',
};

export const NOMBRE_ESTADO_SOLICITUD_TITULAR: Record<EstadoSolicitudTitular, string> = {
  RADICADA: 'Radicada',
  EN_TRAMITE: 'En trámite',
  RESUELTA: 'Resuelta',
  RECHAZADA: 'No procede',
};

export const NOMBRE_ESTADO_COPIA_DATOS: Record<EstadoCopiaDatos, string> = {
  PENDIENTE: 'En preparación',
  LISTA: 'Lista para descargar',
  FALLIDA: 'No se pudo preparar',
  EXPIRADA: 'Vencida',
};
