import { Component, input, output } from '@angular/core';
import type { Configuracion, Solicitud } from '../../core/api/tipos';
import { type CampoEscalar, SeccionEscalares } from './seccion-escalares';

// El mismo rango que valida el servidor (migración 0036).
const CAMPOS: readonly CampoEscalar[] = [
  { campo: 'dias_emprendimientos_cerrados', tipo: 'entero', min: 1, max: 3650 },
];

/** Plazos de retención de datos que decide el conjunto. */
@Component({
  selector: 'tc-seccion-retencion',
  imports: [SeccionEscalares],
  template: `
    <div class="flex max-w-4xl flex-col gap-2 pt-4">
      <p class="m-0 text-sm">
        Cuando un emprendimiento queda rechazado o retirado, conserva su WhatsApp, su teléfono, su
        sitio web y sus fotos durante estos días, para que el autor o la administración aclaren la
        decisión. Al cumplirse el plazo se borran de forma definitiva; quedan el nombre, la
        categoría, el estado y el motivo como historia de la publicación. El cambio rige desde la
        siguiente revisión diaria y aplica también a los emprendimientos ya cerrados.
      </p>
      <p class="m-0 text-sm tc-secundario">
        Los plazos de los correos, los avisos push y los eventos de las apps de domicilios los fija
        tuCasa para todos los conjuntos.
      </p>
      <tc-seccion-escalares
        seccion="RETENCION"
        prefijo="retencion."
        [campos]="campos"
        [configuracion]="configuracion()"
        [soloLectura]="soloLectura()"
        (propuesta)="propuesta.emit($event)"
      />
    </div>
  `,
})
export class SeccionRetencion {
  readonly configuracion = input.required<Configuracion>();
  readonly soloLectura = input(false);
  readonly propuesta = output<Solicitud>();

  protected readonly campos = CAMPOS;
}
