import { describe, expect, it } from 'vitest';
import { FormControl, type ValidatorFn, Validators } from '@angular/forms';
import { mensajeDeValidacion } from './validacion';

const errores = (valor: unknown, validadores: ValidatorFn[]) =>
  new FormControl(valor, validadores).errors;

describe('mensajeDeValidacion', () => {
  it('explica cada validador estándar', () => {
    expect(mensajeDeValidacion(null)).toBe('');
    expect(mensajeDeValidacion(errores('', [Validators.required]))).toBe(
      'Este campo es obligatorio.',
    );
    expect(mensajeDeValidacion(errores('x', [Validators.email]))).toContain('correo válido');
    expect(mensajeDeValidacion(errores('ab', [Validators.minLength(8)]))).toBe(
      'Escribe al menos 8 caracteres.',
    );
    expect(mensajeDeValidacion(errores('abcd', [Validators.maxLength(3)]))).toBe(
      'Escribe máximo 3 caracteres.',
    );
    expect(mensajeDeValidacion(errores(0, [Validators.min(1)]))).toBe('El valor mínimo es 1.');
    expect(mensajeDeValidacion(errores(9, [Validators.max(5)]))).toBe('El valor máximo es 5.');
    expect(mensajeDeValidacion(errores('a', [Validators.pattern(/^\d+$/)]))).toBe(
      'El formato no es válido.',
    );
  });

  it('usa el texto de un validador propio cuando lo trae', () => {
    expect(mensajeDeValidacion({ coinciden: 'Las contraseñas no coinciden.' })).toBe(
      'Las contraseñas no coinciden.',
    );
    expect(mensajeDeValidacion({ otro: true })).toBe('Revisa este campo.');
  });
});
