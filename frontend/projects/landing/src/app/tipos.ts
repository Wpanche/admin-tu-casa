import type { components } from '../../../../src/app/core/api/esquema';

/** Tipos de la API pública, generados desde el OpenAPI del backend (los mismos del portal). */
type Esquema<K extends keyof components['schemas']> = components['schemas'][K];

export type TarifaPublica = Esquema<'TarifaPublicaSalida'>;
export type PlanPublico = Esquema<'PlanPublicoSalida'>;
export type Cotizacion = Esquema<'CotizacionSalida'>;
export type VitrinaPublica = Esquema<'VitrinaPublicaSalida'>;
export type VacantePublica = Esquema<'VacantePublicaSalida'>;
export type TipoContrato = VacantePublica['tipoContrato'];
export type LicitacionPublica = Esquema<'LicitacionPublicaSalida'>;
export type EstadoLicitacionPublica = LicitacionPublica['estado'];
export type RegistroRecibido = Esquema<'RegistroRecibidoSalida'>;
export type AnuncioPublico = Esquema<'AnuncioPublicoSalida'>;
