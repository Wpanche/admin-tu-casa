import type { AbstractControl, ValidationErrors } from '@angular/forms';

/** Lo que admite el campo antes de enviarlo: números con «+», espacios, guiones, puntos o paréntesis. */
const NUMERO_WHATSAPP = /^\+?[0-9][0-9\s().-]*$/;

/**
 * Revisión rápida del WhatsApp mientras se escribe. La regla completa (indicativo, largo) la
 * aplica el API, que además lo guarda en solo dígitos; su mensaje se muestra en el campo.
 */
export function whatsappValido(control: AbstractControl): ValidationErrors | null {
  const valor = String(control.value ?? '').trim();
  if (!valor) return null;
  const digitos = valor.replace(/\D/g, '').length;
  return NUMERO_WHATSAPP.test(valor) && digitos >= 8 && digitos <= 15
    ? null
    : { whatsapp: 'Escribe el celular, por ejemplo 300 123 4567 o +57 300 123 4567.' };
}
