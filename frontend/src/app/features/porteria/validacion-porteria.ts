import type { AbstractControl, ValidationErrors } from '@angular/forms';

/** Largo del nombre de un visitante, domiciliario o proveedor (el mismo de la API). */
export const LARGO_NOMBRE = { min: 2, max: 120 } as const;

/** Documento sin puntos, guiones ni espacios, en mayúsculas: así lo guarda la API. */
export function limpiarDocumento(valor: string): string {
  return valor.replace(/[.\-\s]/g, '').toUpperCase();
}

/** Placa sin guiones ni espacios, en mayúsculas: así la guarda la API. */
export function limpiarPlaca(valor: string): string {
  return valor.replace(/[\s-]/g, '').toUpperCase();
}

function texto(control: AbstractControl): string {
  return String(control.value ?? '').trim();
}

/** Documento de 3 a 20 letras o números, sin contar puntos, guiones ni espacios. */
export function documentoValido(control: AbstractControl): ValidationErrors | null {
  const valor = texto(control);
  if (!valor) return null;
  return /^[A-Z0-9]{3,20}$/.test(limpiarDocumento(valor))
    ? null
    : { documento: 'El documento lleva de 3 a 20 letras o números.' };
}

/** Placa de 3 a 8 letras o números, sin contar guiones ni espacios. */
export function placaValida(control: AbstractControl): ValidationErrors | null {
  const valor = texto(control);
  if (!valor) return null;
  return /^[A-Z0-9]{3,8}$/.test(limpiarPlaca(valor))
    ? null
    : { placa: 'La placa lleva de 3 a 8 letras o números.' };
}

/** Celular de 7 a 15 números, con «+» inicial opcional; admite espacios, guiones y paréntesis. */
export function celularValido(control: AbstractControl): ValidationErrors | null {
  const valor = texto(control);
  if (!valor) return null;
  return /^\+?[0-9]{7,15}$/.test(valor.replace(/[\s\-()]/g, ''))
    ? null
    : { celular: 'El celular lleva de 7 a 15 números.' };
}
