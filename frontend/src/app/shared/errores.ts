import type { AbstractControl } from '@angular/forms';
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

/**
 * Si el API rechazó un dato con un código que corresponde a un campo, pone su mensaje en ese
 * campo (lo muestra `tcErrorCampo`) y devuelve `true`. Así la persona ve qué corregir y dónde.
 */
export function errorEnCampo(
  error: unknown,
  campos: Readonly<Record<string, AbstractControl>>,
): boolean {
  const campo = error instanceof ErrorApi ? campos[error.codigo] : undefined;
  if (!campo) return false;
  campo.setErrors({ servidor: (error as ErrorApi).message });
  campo.markAsTouched();
  return true;
}
