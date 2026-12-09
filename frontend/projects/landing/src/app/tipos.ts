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
export type OfertaExterna = Esquema<'OfertaExternaSalida'>;
export type ZonaExterna = Esquema<'ZonaExternaSalida'>;
export type CeldaExterna = Esquema<'CeldaExternaSalida'>;
export type FranjaOcupadaExterna = Esquema<'FranjaOcupadaExternaSalida'>;
export type SolicitudExterna = Esquema<'SolicitudExternaEntrada'>;
export type SolicitudExternaCreada = Esquema<'SolicitudExternaCreadaSalida'>;
export type RecursoExterno = Esquema<'RecursoExterno'>;
export type TipoDocumentoExterno = SolicitudExterna['tipoDocumento'];
