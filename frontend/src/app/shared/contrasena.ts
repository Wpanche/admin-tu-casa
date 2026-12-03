import type { AbstractControl, ValidationErrors, ValidatorFn } from '@angular/forms';

/** Reglas de la política de contraseñas del User Pool (ver infra/identity.yaml). */
export const REGLAS_CONTRASENA: readonly { clave: string; texto: string; cumple: (v: string) => boolean }[] = [
  { clave: 'longitud', texto: 'Mínimo 10 caracteres', cumple: (v) => v.length >= 10 },
  { clave: 'mayuscula', texto: 'Una letra mayúscula', cumple: (v) => /[A-Z]/.test(v) },
  { clave: 'minuscula', texto: 'Una letra minúscula', cumple: (v) => /[a-z]/.test(v) },
  { clave: 'numero', texto: 'Un número', cumple: (v) => /[0-9]/.test(v) },
];

export const contrasenaSegura: ValidatorFn = (control: AbstractControl): ValidationErrors | null => {
  const valor = String(control.value ?? '');
  const fallas = REGLAS_CONTRASENA.filter((r) => !r.cumple(valor)).map((r) => r.clave);
  return fallas.length ? { contrasena: fallas } : null;
};

/** Valida que los campos `contrasena` y `confirmacion` del grupo coincidan. */
export const contrasenasIguales: ValidatorFn = (grupo: AbstractControl): ValidationErrors | null =>
  grupo.get('contrasena')?.value === grupo.get('confirmacion')?.value ? null : { noCoinciden: true };
