import { FormControl } from '@angular/forms';
import { describe, expect, it } from 'vitest';
import { telefonoContactoValido } from './vitrina';

function escrito(valor: string): FormControl<string> {
  const control = new FormControl(valor, { nonNullable: true });
  control.markAsDirty();
  return control;
}

describe('teléfono de contacto de la página pública', () => {
  it('acepta números con separadores y extensión', () => {
    expect(telefonoContactoValido(escrito('601 234 5678'))).toBeNull();
    expect(telefonoContactoValido(escrito('+57 (300) 123-4567'))).toBeNull();
    expect(telefonoContactoValido(escrito('6012345678 ext. 12'))).toBeNull();
  });

  it('rechaza texto libre al escribirlo', () => {
    expect(telefonoContactoValido(escrito('llámenos ya'))).not.toBeNull();
    expect(telefonoContactoValido(escrito('12 ext 345678'))).not.toBeNull();
  });

  it('no bloquea un teléfono guardado antes de la regla', () => {
    expect(telefonoContactoValido(new FormControl('llámenos ya'))).toBeNull();
  });
});
