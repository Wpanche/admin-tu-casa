import type { components } from './esquema';

/** Tipos de la API, generados desde el OpenAPI del backend (`npm run api:generate`). */
export type Esquema<K extends keyof components['schemas']> = components['schemas'][K];

export type Rol = Esquema<'Rol'>;
export type Perfil = Esquema<'PerfilSalida'>;
export type Membresia = Esquema<'MembresiaSalida'>;
export type Usuario = Esquema<'UsuarioSalida'>;
export type PerfilEntrada = Esquema<'PerfilEntrada'>;
export type Politica = Esquema<'PoliticaSalida'>;
export type PoliticaEntrada = Esquema<'PoliticaEntrada'>;
export type PoliticaVigente = Esquema<'PoliticaVigenteSalida'>;
export type Conjunto = Esquema<'ConjuntoSalida'>;
export type ConjuntoEntrada = Esquema<'ConjuntoEntrada'>;
export type InvitacionAdministrador = Esquema<'InvitacionAdministradorEntrada'>;
export type MembresiaCreada = Esquema<'MembresiaCreadaSalida'>;
export type Miembro = Esquema<'MiembroSalida'>;
export type Unidad = Esquema<'UnidadSalida'>;

/** Error de negocio con el formato `{codigo, mensaje}` que devuelve el backend. */
export class ErrorApi extends Error {
  constructor(
    readonly estado: number,
    readonly codigo: string,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

// Fase 2: configuración, censo, residentes, registros y documentos.
export type Configuracion = Esquema<'ConfiguracionSalida'>;
export type SeccionConfiguracion = Esquema<'SeccionConfiguracion'>;
export type ParametroConfiguracion = Esquema<'ParametroSalida'>;
export type Solicitud = Esquema<'SolicitudSalida'>;
export type EstadoSolicitud = Esquema<'EstadoSolicitud'>;
export type CambioPropuesto = Esquema<'CambioEntrada'>;
export type Voto = Esquema<'Voto'>;
export type TipoUnidad = Esquema<'TipoUnidad'>;
export type UnidadEdicion = Esquema<'UnidadEdicionEntrada'>;
export type Torre = Esquema<'TorreSalida'>;
export type Importacion = Esquema<'ImportacionSalida'>;
export type ImportacionAplicada = Esquema<'ImportacionAplicadaSalida'>;
export type TipoResidente = Esquema<'TipoResidente'>;
export type Ocupante = Esquema<'OcupanteSalida'>;
export type InvitacionResidente = Esquema<'InvitacionResidenteEntrada'>;
export type InvitacionGuarda = Esquema<'InvitacionGuardaEntrada'>;
export type EstadoCuenta = Esquema<'EstadoCuentaSalida'>;
export type Vehiculo = Esquema<'VehiculoSalida'>;
export type VehiculoEntrada = Esquema<'VehiculoEntrada'>;
export type TipoVehiculo = Esquema<'TipoVehiculo'>;
export type Mascota = Esquema<'MascotaSalida'>;
export type MascotaEntrada = Esquema<'MascotaEntrada'>;
export type Vencimiento = Esquema<'VencimientoSalida'>;
export type Documento = Esquema<'DocumentoSalida'>;
export type CategoriaDocumento = Esquema<'CategoriaDocumento'>;
export type DocumentoEdicion = Esquema<'DocumentoEdicionEntrada'>;
export type Descarga = Esquema<'DescargaSalida'>;
export type ConsejeroEntrada = Esquema<'ConsejeroEntrada'>;
export type RevisorEntrada = Esquema<'RevisorEntrada'>;
export type TipoAdjuntoMascota = 'VACUNAS' | 'POLIZA';
