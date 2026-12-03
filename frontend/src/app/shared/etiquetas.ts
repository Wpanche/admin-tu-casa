import type {
  CategoriaDocumento,
  EstadoSolicitud,
  Rol,
  SeccionConfiguracion,
  Solicitud,
  TipoResidente,
  TipoUnidad,
  TipoVehiculo,
} from '../core/api/tipos';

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
};

export const NOMBRE_TIPO_VEHICULO: Record<TipoVehiculo, string> = {
  CARRO: 'Carro',
  MOTO: 'Moto',
  BICICLETA: 'Bicicleta',
};

/** Texto legible para un valor de configuración (antes o después de un cambio). */
export function valorLegible(valor: unknown): string {
  if (valor === null || valor === undefined || valor === '') return '—';
  if (typeof valor === 'boolean') return valor ? 'Sí' : 'No';
  if (typeof valor === 'object') {
    const v = valor as Record<string, unknown>;
    if ('tipo' in v && 'coeficiente' in v) {
      return `${NOMBRE_TIPO_UNIDAD[v['tipo'] as TipoUnidad] ?? String(v['tipo'])}, coeficiente ${String(v['coeficiente'])}`;
    }
    return JSON.stringify(valor);
  }
  return String(valor);
}
