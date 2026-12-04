import { Component } from '@angular/core';

/** Aviso de tratamiento de datos que portería comunica al visitante (Ley 1581 de 2012). */
@Component({
  selector: 'tc-aviso-privacidad',
  template: `
    <details class="tc-aviso text-sm">
      <summary class="cursor-pointer font-medium">
        Aviso de tratamiento de datos al visitante
      </summary>
      <p class="mb-0 mt-2">
        Sus datos (nombre, documento, teléfono y placa) se registran solo para controlar el ingreso
        al conjunto, los conoce únicamente la administración y se anonimizan cuando vence el plazo
        de retención definido por el conjunto. Puede consultar la política de tratamiento de datos
        en la administración.
      </p>
    </details>
  `,
})
export class AvisoPrivacidad {}
