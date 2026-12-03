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
