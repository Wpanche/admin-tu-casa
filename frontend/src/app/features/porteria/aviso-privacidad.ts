import { Component } from '@angular/core';

/** Aviso de tratamiento de datos que portería comunica al visitante (Ley 1581 de 2012). */
@Component({
  selector: 'tc-aviso-privacidad',
  template: `
    <p class="tc-aviso m-0 text-sm">
      <strong>Aviso al visitante:</strong> sus datos (nombre, documento, teléfono y placa) se registran solo para
      controlar el ingreso al conjunto, los conoce únicamente la administración y se anonimizan cuando vence el plazo de
      retención definido por el conjunto. Puede consultar la política de tratamiento de datos en la administración.
    </p>
  `,
})
export class AvisoPrivacidad {}
