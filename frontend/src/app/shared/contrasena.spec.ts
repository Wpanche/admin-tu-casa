import { FormControl, FormGroup } from '@angular/forms';
import { describe, expect, it } from 'vitest';
import { contrasenaSegura, contrasenasIguales } from './contrasena';

describe('contrasenaSegura', () => {
  it('reporta cada regla incumplida', () => {
    expect(contrasenaSegura(new FormControl('corta'))).toEqual({
      contrasena: ['longitud', 'mayuscula', 'numero'],
    });
  });

  it('acepta una contraseña que cumple la política', () => {
    expect(contrasenaSegura(new FormControl('Segura12345'))).toBeNull();
  });
});

describe('contrasenasIguales', () => {
  it('detecta confirmaciones distintas', () => {
    const grupo = new FormGroup({ contrasena: new FormControl('Abc1234567'), confirmacion: new FormControl('x') });
    expect(contrasenasIguales(grupo)).toEqual({ noCoinciden: true });
    grupo.controls.confirmacion.setValue('Abc1234567');
    expect(contrasenasIguales(grupo)).toBeNull();
  });
});
