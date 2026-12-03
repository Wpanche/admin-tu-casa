import { ErrorApi } from '../core/api/tipos';
import { ErrorIdentidad } from '../core/auth/identidad';

/** Mensaje para mostrar al usuario a partir de cualquier error conocido. */
export function mensajeDeError(error: unknown): string {
  if (error instanceof ErrorApi || error instanceof ErrorIdentidad) return error.message;
  return 'Ocurrió un error inesperado. Intenta de nuevo.';
}
