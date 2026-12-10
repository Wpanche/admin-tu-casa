import { Directive, ElementRef, inject, OnDestroy, OnInit } from '@angular/core';
import { type AbstractControl, FormGroupDirective, type ValidationErrors } from '@angular/forms';
import { MAT_FORM_FIELD } from '@angular/material/form-field';

/**
 * Texto de error para un control según el validador que falla. Un solo lugar para los mensajes:
 * así cada campo explica qué corregir sin escribir el texto en cada formulario (WCAG 3.3.1).
 */
export function mensajeDeValidacion(errores: ValidationErrors | null): string {
  if (!errores) return '';
  // Antes que `required`: una fecha u hora mal escrita deja el valor vacío, pero el problema
  // es el formato, no que falte.
  if (errores['matDatepickerParse'])
    return 'Escribe la fecha como 31/12/2026 o elígela en el calendario.';
  if (errores['matTimepickerParse'])
    return 'Escribe la hora como 6:30 p. m. o 18:30, o elígela en la lista.';
  if (errores['matDatepickerMin'])
    return `La fecha no puede ser anterior al ${diaLegible(errores['matDatepickerMin'].min)}.`;
  if (errores['matDatepickerMax'])
    return `La fecha no puede ser posterior al ${diaLegible(errores['matDatepickerMax'].max)}.`;
  if (errores['matDatepickerFilter']) return 'Esa fecha no está disponible.';
  if (errores['matTimepickerMin'])
    return `La hora no puede ser anterior a las ${errores['matTimepickerMin'].min}.`;
  if (errores['matTimepickerMax'])
    return `La hora no puede ser posterior a las ${errores['matTimepickerMax'].max}.`;
  if (errores['required']) return 'Este campo es obligatorio.';
  if (errores['email']) return 'Escribe un correo válido, con @ y un dominio.';
  if (errores['minlength']) {
    return `Escribe al menos ${errores['minlength'].requiredLength} caracteres.`;
  }
  if (errores['maxlength']) {
    return `Escribe máximo ${errores['maxlength'].requiredLength} caracteres.`;
  }
  if (errores['min']) return `El valor mínimo es ${errores['min'].min}.`;
  if (errores['max']) return `El valor máximo es ${errores['max'].max}.`;
  if (errores['pattern']) return 'El formato no es válido.';
  // Validadores propios: si traen un mensaje (`{ clave: 'texto' }`), se muestra tal cual.
  const propio = Object.values(errores).find((v) => typeof v === 'string');
  return typeof propio === 'string' ? propio : 'Revisa este campo.';
}

/** `2026-12-31` → `31/12/2026`, para los mensajes de rango de fechas. */
function diaLegible(valor: unknown): string {
  const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(valor));
  return partes ? `${partes[3]}/${partes[2]}/${partes[1]}` : String(valor);
}

const CORREO_CON_DOMINIO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/**
 * Correo con un dominio completo (con punto después de la arroba), la misma regla de la API.
 * `Validators.email` acepta un dominio sin punto, que el servidor rechaza.
 */
export function correoConDominio(control: AbstractControl): ValidationErrors | null {
  const valor = String(control.value ?? '').trim();
  return !valor || esCorreoValido(valor) ? null : { email: true };
}

/** La misma regla de `correoConDominio`, para textos sueltos (celdas de una planilla). */
export function esCorreoValido(valor: string): boolean {
  return CORREO_CON_DOMINIO.test(valor.trim());
}

/**
 * `<mat-error tcErrorCampo />` dentro de un `mat-form-field`: muestra el mensaje del control del
 * campo. Material ya lo asocia con `aria-describedby` y lo muestra solo cuando el campo está en
 * error (tocado o formulario enviado).
 */
@Directive({
  selector: 'mat-error[tcErrorCampo]',
  host: { '[textContent]': 'mensaje()' },
})
export class ErrorCampo {
  private readonly campo = inject(MAT_FORM_FIELD, { optional: true });

  protected mensaje(): string {
    const control = this.campo?._control?.ngControl;
    return mensajeDeValidacion(control?.errors ?? null);
  }
}

/**
 * En todo `form[formGroup]`: si el formulario es inválido al enviarlo, no emite `ngSubmit`,
 * marca los campos como tocados (para que muestren su error) y lleva el foco al primero inválido.
 * Así el botón de enviar queda habilitado y quien lo pulsa sabe qué le falta.
 */
// Se aplica a todo formulario reactivo a propósito, sin atributo propio.
// eslint-disable-next-line @angular-eslint/directive-selector
@Directive({ selector: 'form[formGroup]' })
export class ValidarAlEnviar implements OnInit, OnDestroy {
  private readonly elemento = inject<ElementRef<HTMLFormElement>>(ElementRef).nativeElement;
  private readonly grupo = inject(FormGroupDirective);
  // En fase de captura corre antes del oyente de `FormGroupDirective` en el mismo elemento.
  private readonly alEnviar = (evento: Event): void => {
    const formulario: AbstractControl = this.grupo.form;
    if (formulario.valid || formulario.pending) return;
    evento.preventDefault();
    evento.stopImmediatePropagation();
    formulario.markAllAsTouched();
    enfocarPrimerInvalido(this.elemento);
  };

  ngOnInit(): void {
    this.elemento.addEventListener('submit', this.alEnviar, { capture: true });
  }

  ngOnDestroy(): void {
    this.elemento.removeEventListener('submit', this.alEnviar, { capture: true });
  }
}

const ENFOCABLE = 'input:not([type=hidden]), textarea, select, [tabindex]:not([tabindex="-1"])';

/**
 * Enfoca el primer control inválido del formulario. El estado `ng-invalid` puede estar en el
 * propio campo (`input`, `mat-select`) o en un envoltorio (`mat-checkbox`, `mat-radio-group`).
 */
function enfocarPrimerInvalido(formulario: HTMLElement): void {
  const invalido = formulario.querySelector<HTMLElement>(
    '.ng-invalid[formControlName], .ng-invalid[formControl], .ng-invalid[ngModel]',
  );
  if (!invalido) return;
  // El editor de texto con formato tiene una barra antes del área editable: el foco va al área.
  const destino = invalido.matches(ENFOCABLE)
    ? invalido
    : (invalido.querySelector<HTMLElement>('[contenteditable="true"]') ??
      invalido.querySelector<HTMLElement>(ENFOCABLE));
  destino?.focus();
}

/** Lo que importa cada componente con formularios reactivos. */
export const VALIDACION = [ErrorCampo, ValidarAlEnviar] as const;
