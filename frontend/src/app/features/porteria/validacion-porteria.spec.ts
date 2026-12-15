import { FormControl } from '@angular/forms';
import { describe, expect, it } from 'vitest';
import {
  celularValido,
  documentoValido,
  limpiarDocumento,
  placaValida,
} from './validacion-porteria';

describe('validación de portería', () => {
  it('cuenta el documento sin separadores, como la API', () => {
    expect(documentoValido(new FormControl('1.020.304.050'))).toBeNull();
    expect(documentoValido(new FormControl(''))).toBeNull();
    expect(documentoValido(new FormControl('12'))).not.toBeNull();
    expect(documentoValido(new FormControl('1'.repeat(21)))).not.toBeNull();
    expect(limpiarDocumento('ce-12 34')).toBe('CE1234');
  });

  it('exige placas de 3 a 8 caracteres', () => {
    expect(placaValida(new FormControl('abc-12d'))).toBeNull();
    expect(placaValida(new FormControl('AB'))).not.toBeNull();
    expect(placaValida(new FormControl('ABCDEFGHI'))).not.toBeNull();
  });

  it('valida el celular sin contar separadores', () => {
    expect(celularValido(new FormControl('+57 (300) 123-4567'))).toBeNull();
    expect(celularValido(new FormControl('123'))).not.toBeNull();
  });
});
