import type { MatSnackBarConfig } from '@angular/material/snack-bar';
import { ErrorApi } from '../core/api/tipos';
import { ErrorIdentidad } from '../core/auth/identidad';

/** Mensaje para mostrar al usuario a partir de cualquier error conocido. */
export function mensajeDeError(error: unknown): string {
  if (error instanceof ErrorApi || error instanceof ErrorIdentidad) return error.message;
  return 'Ocurrió un error inesperado. Intenta de nuevo.';
}

/**
 * Opciones del aviso (snackbar) de error: no desaparece solo, para que se alcance a leer y a
 * cerrar con teclado (WCAG 2.2.1), y se anuncia de inmediato al lector de pantalla.
 */
export const AVISO_ERROR: MatSnackBarConfig = {
  duration: 0,
  panelClass: 'tc-snack-error',
  politeness: 'assertive',
};
