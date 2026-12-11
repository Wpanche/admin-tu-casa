import { Directive, ElementRef, effect, forwardRef, inject, input } from '@angular/core';
import {
  type AbstractControl,
  type ControlValueAccessor,
  NG_VALIDATORS,
  NG_VALUE_ACCESSOR,
  type ValidationErrors,
  type Validator,
} from '@angular/forms';

/** Dígitos con punto de miles: `1250000` → `1.250.000`. */
export function conMiles(valor: number): string {
  return String(Math.trunc(Math.abs(valor))).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/** Valor del control como número entero, o `null` si está vacío o no es un número. */
function aNumero(valor: unknown): number | null {
  if (valor === null || valor === undefined || valor === '') return null;
  const numero = typeof valor === 'number' ? valor : Number(String(valor).replace(/[^\d]/g, ''));
  return Number.isFinite(numero) ? numero : null;
}

const MAX_DIGITOS = 15;

/**
 * Campo de dinero en pesos con separador de miles mientras se escribe (`1.250.000`). Reemplaza a
 * `type="number"`: el control guarda el número limpio (o `null` si queda vacío) y respeta `min` y
 * `max` como el validador nativo. Con `tcPesos="texto"` guarda los dígitos como texto, para los
 * formularios que ya validan el monto escrito.
 */
@Directive({
  selector: 'input[tcPesos]',
  providers: [
    { provide: NG_VALUE_ACCESSOR, useExisting: forwardRef(() => CampoPesos), multi: true },
    { provide: NG_VALIDATORS, useExisting: forwardRef(() => CampoPesos), multi: true },
  ],
  host: {
    inputmode: 'numeric',
    autocomplete: 'off',
    '(input)': 'alEscribir()',
    '(blur)': 'alSalir()',
  },
})
export class CampoPesos implements ControlValueAccessor, Validator {
  readonly tcPesos = input<'' | 'texto'>('');
  readonly min = input<number | string | null | undefined>(null);
  readonly max = input<number | string | null | undefined>(null);

  private readonly campo = inject<ElementRef<HTMLInputElement>>(ElementRef).nativeElement;
  private cambio: (valor: number | string | null) => void = () => undefined;
  private tocado: () => void = () => undefined;
  private revalidar: () => void = () => undefined;

  constructor() {
    effect(() => {
      this.min();
      this.max();
      this.revalidar();
    });
  }

  writeValue(valor: unknown): void {
    const numero = aNumero(valor);
    this.campo.value = numero === null ? '' : conMiles(numero);
  }

  registerOnChange(fn: (valor: number | string | null) => void): void {
    this.cambio = fn;
  }

  registerOnTouched(fn: () => void): void {
    this.tocado = fn;
  }

  registerOnValidatorChange(fn: () => void): void {
    this.revalidar = fn;
  }

  setDisabledState(deshabilitado: boolean): void {
    this.campo.disabled = deshabilitado;
  }

  protected alEscribir(): void {
    const escrito = this.campo.value;
    const cursor = this.campo.selectionStart ?? escrito.length;
    const digitosAntes = escrito.slice(0, cursor).replace(/\D/g, '').length;
    const digitos = escrito
      .replace(/\D/g, '')
      .replace(/^0+(?=\d)/, '')
      .slice(0, MAX_DIGITOS);
    const texto = digitos === '' ? '' : conMiles(Number(digitos));
    this.campo.value = texto;
    // El cursor queda después del mismo dígito, aunque se agreguen o quiten puntos.
    let posicion = 0;
    for (let vistos = 0; posicion < texto.length && vistos < digitosAntes; posicion++) {
      if (texto[posicion] !== '.') vistos++;
    }
    if (document.activeElement === this.campo) this.campo.setSelectionRange(posicion, posicion);
    if (this.tcPesos() === 'texto') this.cambio(digitos);
    else this.cambio(digitos === '' ? null : Number(digitos));
  }

  protected alSalir(): void {
    this.tocado();
  }

  validate(control: AbstractControl): ValidationErrors | null {
    const valor = aNumero(control.value);
    if (valor === null) return null;
    const min = aNumero(this.min());
    const max = aNumero(this.max());
    if (min !== null && valor < min) return { min: { min, actual: valor } };
    if (max !== null && valor > max) return { max: { max, actual: valor } };
    return null;
  }
}
